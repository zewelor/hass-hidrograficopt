"""Verify UTC tide predictions across a local clock change."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory

from custom_components.hidrograficopt.const import DOMAIN, HMAPI_BASE_URL
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from . import AiohttpClientMocker, MockConfigEntry  # noqa: TID251


async def test_predictions_at_repeated_local_hour(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Distinguish two tides displayed at the same clock time when DST ends."""
    freezer.move_to("2026-10-25T00:00:00+00:00")
    aioclient_mock.get(
        f"{HMAPI_BASE_URL}/tidestation/",
        json=[
            {"date": "2026-10-25 01:30:00", "height": 0.53, "tide": "BM"},
            {"date": "2026-10-25 00:30:00", "height": 2.8, "tide": "PM"},
        ],
    )
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    high = hass.states.get("sensor.funchal_next_high_tide_time").state
    low = hass.states.get("sensor.funchal_next_low_tide_time").state
    assert high == "2026-10-25T00:30:00+00:00"
    assert low == "2026-10-25T01:30:00+00:00"
    madeira = ZoneInfo("Atlantic/Madeira")
    high_local = datetime.fromisoformat(high).astimezone(madeira)
    low_local = datetime.fromisoformat(low).astimezone(madeira)
    assert high_local.hour == low_local.hour == 1
    assert high_local.utcoffset() == timedelta(hours=1)
    assert low_local.utcoffset() == timedelta(0)

    freezer.move_to("2026-10-25T01:15:00+00:00")
    await hass.services.async_call(DOMAIN, "reload_data", blocking=True)
    assert hass.states.get("sensor.funchal_next_high_tide_time").state == STATE_UNKNOWN
    assert hass.states.get("sensor.funchal_next_low_tide_time").state == low
    assert hass.states.get("sensor.funchal_tide_status").state == "falling"
