"""Tide states and refresh actions through Home Assistant."""

from http import HTTPStatus
import logging

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.hidrograficopt.const import CONF_PORT_ID, CONF_STATION_NAME, DOMAIN, HMAPI_BASE_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import update_coordinator
from homeassistant.setup import async_setup_component

from . import AiohttpClientMocker, MockConfigEntry  # noqa: TID251

FORECAST_URL = f"{HMAPI_BASE_URL}/tidestation/"
STATUS = "sensor.funchal_tide_status"
HIGH_TIME = "sensor.funchal_next_high_tide_time"
LOW_TIME = "sensor.funchal_next_low_tide_time"
LOW_HEIGHT = "sensor.funchal_next_low_tide_height"


async def test_reload_without_loaded_entries(hass: HomeAssistant) -> None:
    """Register the action before entries load and translate validation errors."""
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    assert error.value.translation_domain == DOMAIN
    assert error.value.translation_key == "no_loaded_stations"


@pytest.mark.parametrize(("data", "target"), [({}, {"entity_id": HIGH_TIME}), ({"port_id": 112}, None)])
async def test_invalid_reload_cannot_refresh_every_station(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    data: dict[str, object],
    target: dict[str, str] | None,
) -> None:
    """Reject unsupported action fields and targets instead of silently refreshing all ports."""
    aioclient_mock.clear_requests()
    with pytest.raises(ServiceValidationError) as error:
        await hass.services.async_call(DOMAIN, "reload_data", service_data=data, target=target, blocking=True)
    assert error.value.translation_domain == DOMAIN
    assert error.value.translation_key == "unexpected_reload_data"
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    "invalid",
    [
        {"height": "broken"},
        {"tide": None, "event": "Preia-Mar"},
        {"tide": None, "height": None, "event": "Baixa-Mar"},
        {"tide": None, "height": None, "event": "Unknown"},
        {"tide": None, "moon": "LN", "event": "Lua Nova"},
    ],
)
@pytest.mark.freeze_time("2026-07-12 10:00:00+00:00")
async def test_malformed_first_forecast_is_retried(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    invalid: dict[str, str | None],
) -> None:
    """Never start an entry on corrupt forecasts that claim to contain tide events."""
    aioclient_mock.get(FORECAST_URL, json=[{**forecast[0], **invalid}])
    config_entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert hass.states.get(HIGH_TIME) is None

    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, json=[*forecast, {"tide": "BM", "height": "broken"}])
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get(HIGH_TIME).state == "2026-07-12T11:00:00+00:00"
    assert hass.states.get(LOW_TIME).state == "2026-07-12T17:00:00+00:00"


@pytest.mark.parametrize(
    ("response", "error_key"),
    [
        ({"status": HTTPStatus.SERVICE_UNAVAILABLE}, "poll_cannot_connect"),
        ({"text": "<html>gateway error</html>"}, "poll_invalid_response"),
        ({"json": {"error": "temporarily unavailable"}}, "poll_invalid_response"),
        ({"json": [{"tide": "PM", "height": "broken", "date": "2026-07-12 11:00"}]}, "poll_invalid_response"),
        ({"json": [{"error": "temporarily unavailable"}]}, "poll_invalid_response"),
    ],
)
async def test_reload_reports_failure_and_recovers(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    response: dict[str, object],
    error_key: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Real coordinator failures produce one readable error and mark sensors unavailable."""
    caplog.set_level(logging.INFO, logger=f"custom_components.{DOMAIN}")
    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, **response)
    with pytest.raises(HomeAssistantError) as error:
        await hass.services.async_call(DOMAIN, "reload_data", blocking=True, return_response=True)
    assert error.value.translation_domain == DOMAIN
    assert error.value.translation_key == "reload_failed"
    assert error.value.__cause__.translation_key == error_key
    assert hass.states.get(HIGH_TIME).state == STATE_UNAVAILABLE

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    records = [record for record in caplog.records if record.name == f"custom_components.{DOMAIN}"]
    assert len(records) == 1
    if error_key == "poll_cannot_connect" and hasattr(update_coordinator, "UpdateFailedUnreachable"):
        assert records[0].levelno == logging.INFO
        assert records[0].message.startswith(f"{DOMAIN} is unavailable:")
    else:
        assert records[0].levelno == logging.ERROR
        assert records[0].message.startswith(f"Error fetching {DOMAIN} data:")

    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, json=forecast)
    result = await hass.services.async_call(DOMAIN, "reload_data", blocking=True, return_response=True)
    assert result["status"] == "ok"
    station_result = result["results"][init_integration.entry_id]
    assert station_result["status"] == "success"
    assert station_result["entry_id"] == init_integration.entry_id
    assert station_result["last_update_success"] is True
    assert hass.states.get(HIGH_TIME).state == "2026-07-12T11:00:00+00:00"
    assert sum("Fetching hidrograficopt data recovered" in record.message for record in caplog.records) == 1


async def test_malformed_tide_refresh_recovers(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
) -> None:
    """A malformed tide among moon phases makes sensors unavailable until recovery."""
    coordinator = init_integration.runtime_data.coordinator
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        FORECAST_URL,
        json=[
            {"tide": None, "height": None, "moon": "LN", "event": "Lua Nova"},
            {**forecast[0], "tide": None, "event": "Preia-Mar"},
        ],
    )
    await coordinator.async_refresh()
    assert hass.states.get(HIGH_TIME).state == STATE_UNAVAILABLE

    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, json=forecast)
    await coordinator.async_refresh()
    assert hass.states.get(HIGH_TIME).state == "2026-07-12T11:00:00+00:00"


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize("missing", ["empty", "all-in-the-past", "moon-only", "moon-code"])
async def test_missing_upcoming_tides_clear_old_values(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    freezer: FrozenDateTimeFactory,
    missing: str,
) -> None:
    """A reachable API without future predictions leaves the tide unknown."""
    freezer.move_to("2026-07-12T18:00:00+00:00")
    aioclient_mock.clear_requests()
    payload = {
        "empty": [],
        "all-in-the-past": forecast,
        "moon-only": [{"tide": None, "height": None, "event": "New moon"}],
        "moon-code": [{"tide": None, "height": None, "moon": "QM", "event": "Quarto Minguante"}],
    }
    aioclient_mock.get(FORECAST_URL, json=payload[missing])
    await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    assert hass.states.get(HIGH_TIME).state == STATE_UNKNOWN
    assert hass.states.get(LOW_TIME).state == STATE_UNKNOWN
    assert hass.states.get(LOW_HEIGHT).state == STATE_UNKNOWN
    assert hass.states.get(STATUS).state == STATE_UNKNOWN


async def test_reload_refreshes_other_stations_when_one_fails(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
) -> None:
    """One unavailable station does not keep other station forecasts from refreshing."""
    other_entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        title="Porto",
        unique_id="113",
        data={CONF_PORT_ID: 113, CONF_STATION_NAME: "Porto"},
    )
    other_entry.add_to_hass(hass)
    aioclient_mock.get(FORECAST_URL, json=forecast, params={"portID": 113, "period": 7})
    assert await hass.config_entries.async_setup(other_entry.entry_id)
    await hass.async_block_till_done()

    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, status=HTTPStatus.SERVICE_UNAVAILABLE, params={"portID": 112, "period": 7})
    aioclient_mock.get(FORECAST_URL, json=[forecast[1]], params={"portID": 113, "period": 7})
    with pytest.raises(HomeAssistantError) as error:
        await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    assert error.value.translation_placeholders == {"station": "Funchal"}
    assert hass.states.get(STATUS).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.porto_tide_status").state == "falling"
