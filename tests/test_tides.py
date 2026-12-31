"""Tide states and refresh actions through Home Assistant."""

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.hidrograficopt.const import DOMAIN, HMAPI_BASE_URL
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from . import AiohttpClientMocker, MockConfigEntry  # noqa: TID251

FORECAST_URL = f"{HMAPI_BASE_URL}/tidestation/"
STATUS = "sensor.funchal_tide_status"
HIGH_TIME = "sensor.funchal_next_high_tide_time"
LOW_TIME = "sensor.funchal_next_low_tide_time"
LOW_HEIGHT = "sensor.funchal_next_low_tide_height"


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
