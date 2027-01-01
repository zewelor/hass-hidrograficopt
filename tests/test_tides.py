"""Tide states and refresh actions through Home Assistant."""

from datetime import timedelta
from http import HTTPStatus
import logging
from pathlib import Path

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.hidrograficopt.const import (
    CONF_PORT_ID,
    CONF_STATION_NAME,
    CONF_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    HMAPI_BASE_URL,
)
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    EVENT_HOMEASSISTANT_CLOSE,
    EVENT_HOMEASSISTANT_STOP,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfLength,
)
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er, update_coordinator
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from . import AiohttpClientMocker, MockConfigEntry, async_fire_time_changed, async_mock_service  # noqa: TID251

FORECAST_URL = f"{HMAPI_BASE_URL}/tidestation/"
STATUS = "sensor.funchal_tide_status"
HIGH_TIME = "sensor.funchal_next_high_tide_time"
HIGH_HEIGHT = "sensor.funchal_next_high_tide_height"
LOW_TIME = "sensor.funchal_next_low_tide_time"
LOW_HEIGHT = "sensor.funchal_next_low_tide_height"


async def test_tide_entities_and_unload(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Expose the expected station values and stop polling after unload."""
    assert init_integration.state is ConfigEntryState.LOADED
    assert hass.states.get(HIGH_TIME).state == "2026-07-12T11:00:00+00:00"
    assert hass.states.get(LOW_TIME).state == "2026-07-12T17:00:00+00:00"
    assert hass.states.get(HIGH_HEIGHT).state == "2.8"
    assert hass.states.get(LOW_HEIGHT).state == "0.53"
    for entity_id, key in ((HIGH_HEIGHT, "next_high_tide_height"), (LOW_HEIGHT, "next_low_tide_height")):
        state = hass.states.get(entity_id)
        assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfLength.METERS
        assert state.attributes["device_class"] == SensorDeviceClass.DISTANCE
        assert "state_class" not in state.attributes
        assert entity_registry.async_get(entity_id).unique_id == f"{init_integration.entry_id}_{key}"

    status = hass.states.get(STATUS)
    assert status.state == "rising"
    assert status.attributes["events_count"] == 2
    assert status.attributes["source_timezone"] == "UTC"
    assert status.attributes["tides"][0] == {
        "time": "2026-07-12T11:00:00+00:00",
        "height": 2.8,
        "type": "high",
    }

    entity = entity_registry.async_get(STATUS)
    assert entity.unique_id == f"{init_integration.entry_id}_tide_status"
    device = device_registry.async_get(entity.device_id)
    assert device.identifiers == {(DOMAIN, init_integration.entry_id)}
    assert device.serial_number == "112"
    assert device.name == "Funchal"
    assert device.entry_type is dr.DeviceEntryType.SERVICE

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()
    freezer.tick(timedelta(hours=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == STATE_UNAVAILABLE
    assert aioclient_mock.call_count == 1
    assert init_integration.state is ConfigEntryState.NOT_LOADED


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


async def test_delayed_response_skips_tide_that_passed_while_fetching(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Determine the next tide using the time when the response arrives."""
    aioclient_mock.clear_requests()
    response = aioclient_mock.request("get", FORECAST_URL, json=forecast)

    async def delayed_response(*args: object) -> object:
        freezer.move_to("2026-07-12T11:01:00+00:00")
        return response

    response.side_effect = delayed_response
    await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    assert hass.states.get(HIGH_TIME).state == STATE_UNKNOWN
    assert hass.states.get(HIGH_HEIGHT).state == STATE_UNKNOWN
    assert hass.states.get(LOW_TIME).state == "2026-07-12T17:00:00+00:00"
    assert hass.states.get(STATUS).state == "falling"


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


async def test_legacy_polling_interval_still_applies(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Use a saved 30-minute interval alongside a new entry's 60-minute interval."""
    legacy_entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        title="Porto",
        unique_id="113",
        data={CONF_PORT_ID: 113, CONF_STATION_NAME: "Porto"},
        options={CONF_UPDATE_INTERVAL_MINUTES: 30},
    )
    legacy_entry.add_to_hass(hass)
    aioclient_mock.get(FORECAST_URL, json=forecast, params={"portID": 113, "period": 7})
    assert await hass.config_entries.async_setup(legacy_entry.entry_id)
    await hass.async_block_till_done()
    assert init_integration.options == {}
    assert not init_integration.supports_options

    aioclient_mock.mock_calls.clear()
    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [call[1].query["portID"] for call in aioclient_mock.mock_calls] == ["113"]

    aioclient_mock.mock_calls.clear()
    freezer.tick(timedelta(minutes=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert {call[1].query["portID"] for call in aioclient_mock.mock_calls} == {"112", "113"}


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


async def _listen_for_high_tide(hass: HomeAssistant, tmp_path: Path) -> list[ServiceCall]:
    """Run a time automation against the current high tide sensor."""
    hass.config.config_dir = str(tmp_path)
    notifications = async_mock_service(hass, "persistent_notification", "create")
    automation = {
        "triggers": [{"trigger": "time", "at": HIGH_TIME}],
        "actions": [{"action": "persistent_notification.create", "data": {"message": "High tide"}}],
    }
    assert await async_setup_component(hass, "automation", {"automation": [automation]})
    await hass.async_block_till_done()
    assert not notifications
    return notifications


async def test_tide_passes_between_polls(
    hass: HomeAssistant,
    tmp_path: Path,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Advance the local forecast at a tide without delaying the next API poll."""
    freezer.move_to("2026-07-12T10:00:00+00:00")
    aioclient_mock.get(
        FORECAST_URL,
        json=[
            {"date": "2026-07-12 10:37:00", "height": 2.8, "tide": "PM"},
            {"date": "2026-07-12 16:40:00", "height": 0.53, "tide": "BM"},
            {"date": "2026-07-12 22:30:00", "height": 2.65, "tide": "PM"},
        ],
    )
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == "rising"
    assert hass.states.get(HIGH_HEIGHT).state == "2.8"

    notifications = await _listen_for_high_tide(hass, tmp_path)

    freezer.tick(timedelta(minutes=37))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(notifications) == 1
    assert hass.states.get(STATUS).state == "falling"
    assert hass.states.get(HIGH_TIME).state == "2026-07-12T22:30:00+00:00"
    assert hass.states.get(HIGH_HEIGHT).state == "2.65"
    assert hass.states.get(LOW_HEIGHT).state == "0.53"
    assert aioclient_mock.call_count == 1

    freezer.tick(timedelta(minutes=24))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 2
    assert len(notifications) == 1


async def test_refresh_at_high_tide_preserves_time_trigger(
    hass: HomeAssistant,
    tmp_path: Path,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Fire the due automation once and publish the new forecast before returning."""
    notifications = await _listen_for_high_tide(hass, tmp_path)
    freezer.move_to("2026-07-12T10:59:59.900+00:00")
    aioclient_mock.clear_requests()
    forecast.append({"date": "2026-07-12 22:45:00", "height": 2.65, "tide": "PM"})
    response = aioclient_mock.request("get", FORECAST_URL, json=forecast)

    async def delayed_response(*args: object) -> object:
        # The response is ready just before the event loop runs the due timers.
        freezer.tick(timedelta(milliseconds=200))
        hass.loop.call_soon(async_fire_time_changed, hass)
        return response

    response.side_effect = delayed_response
    await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    assert hass.states.get(HIGH_TIME).state == "2026-07-12T22:45:00+00:00"
    await hass.async_block_till_done()
    assert len(notifications) == 1
    assert aioclient_mock.call_count == 1


@pytest.mark.parametrize("event_type", [EVENT_HOMEASSISTANT_STOP, EVENT_HOMEASSISTANT_CLOSE])
async def test_tide_does_not_advance_during_shutdown(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    event_type: str,
) -> None:
    """Do not publish a tide change while Home Assistant is stopping."""
    assert hass.states.get(STATUS).state == "rising"
    freezer.move_to("2026-07-12T10:59:59.900+00:00")

    @callback
    def cross_high_tide(_event: Event) -> None:
        freezer.tick(timedelta(milliseconds=100))
        async_fire_time_changed(hass)

    hass.bus.async_listen_once(event_type, cross_high_tide)
    await hass.async_stop(force=True)
    assert hass.states.get(STATUS).state == "rising"


async def test_local_tide_change_cannot_mask_an_outage(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Only a successful poll may restore availability."""
    freezer.tick(timedelta(minutes=45))
    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, status=HTTPStatus.SERVICE_UNAVAILABLE)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).state == STATE_UNAVAILABLE
    assert hass.states.get(HIGH_HEIGHT).state == STATE_UNAVAILABLE
    assert aioclient_mock.call_count == 1


async def test_height_units_on_us_customary_system(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    freezer: FrozenDateTimeFactory,
    entity_registry: er.EntityRegistry,
) -> None:
    """Keep meters by default and convert signed heights only on request."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    freezer.move_to("2026-07-12T10:00:00+00:00")
    forecast[1]["height"] = -0.53
    aioclient_mock.get(FORECAST_URL, json=forecast)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    for entity_id in (HIGH_HEIGHT, LOW_HEIGHT):
        assert hass.states.get(entity_id).attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfLength.METERS
    assert hass.states.get(LOW_HEIGHT).state == "-0.53"

    entity_registry.async_update_entity_options(LOW_HEIGHT, "sensor", {"unit_of_measurement": UnitOfLength.FEET})
    await hass.async_block_till_done()
    state = hass.states.get(LOW_HEIGHT)
    assert state.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfLength.FEET
    assert float(state.state) == pytest.approx(-1.738845)
