"""Verify the downloadable diagnostics, including startup and refresh failures."""

import json
import logging

import pytest

from custom_components.hidrograficopt.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed

from . import ClientSessionGenerator, MockConfigEntry, get_diagnostics_for_config_entry  # noqa: TID251


async def test_diagnostics_before_setup(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """An unloaded station must not require runtime data or reveal the user's title."""
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, title="Private harbor", options={"legacy": "private"})
    data = await async_get_config_entry_diagnostics(hass, config_entry)
    assert data["entry"]["version"] == 4
    assert data["coordinator"] is None
    assert data["station"] is None
    assert "private" not in json.dumps(data).lower()


# HA HTTP sets string keys for backwards compatibility. Still report its aiohttp warnings.
@pytest.mark.filterwarnings("default::aiohttp.web_exceptions.NotAppKeyWarning:homeassistant.components.http")
@pytest.mark.freeze_time("2026-07-12 10:00:00+00:00")
async def test_download_tides(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_client: ClientSessionGenerator,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Keep useful UTC times and failure types without exposing location or raw error text."""
    coordinator = init_integration.runtime_data.coordinator
    coordinator.async_set_update_error(UpdateFailed("private URL /?token=hidden-value"))
    # Frozen time does not provide the UTC offset used by the aiohttp access formatter.
    caplog.set_level(logging.WARNING, logger="aiohttp.access")
    data = await get_diagnostics_for_config_entry(hass, hass_client, init_integration)

    assert data["coordinator"] == {
        "last_update_success": False,
        "last_exception": "UpdateFailed",
        "update_interval": "1:00:00",
    }
    assert data["station"]["next_high"] == {"time": "2026-07-12T11:00:00+00:00", "height": 2.8, "type": "high"}
    assert data["station"]["next_low"] == {"time": "2026-07-12T17:00:00+00:00", "height": 0.53, "type": "low"}
    assert data["station"]["events_count"] == 2
    assert data["station"]["source_timezone"] == "UTC"
    assert data["station"]["tide_status"] == "rising"
    assert "port_id" not in data["station"]
    assert data["entry"]["data"]["port_id"] == "**REDACTED**"
    serialized = json.dumps(data)
    for value in ("private URL", "hidden-value", "Funchal", init_integration.entry_id):
        assert value not in serialized


async def test_diagnostics_without_future_tides(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Missing predictions and an empty first response can both be reported."""
    coordinator = init_integration.runtime_data.coordinator
    coordinator.async_set_updated_data({**coordinator.data, "next_high": None, "next_low": None})
    data = await async_get_config_entry_diagnostics(hass, init_integration)
    assert data["station"]["next_low"] is None
    assert data["station"]["next_high"] is None
    assert data["coordinator"]["last_exception"] is None
    coordinator.data = None
    data = await async_get_config_entry_diagnostics(hass, init_integration)
    assert data["station"] is None
