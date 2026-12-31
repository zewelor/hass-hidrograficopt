"""Shared fixtures for Hidrográfico tests."""

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.hidrograficopt.const import CONF_PORT_ID, CONF_STATION_NAME, DOMAIN, HMAPI_BASE_URL
from homeassistant.core import HomeAssistant

from . import AiohttpClientMocker, MockConfigEntry  # noqa: TID251

FORECAST_URL = f"{HMAPI_BASE_URL}/tidestation/"


@pytest.fixture(autouse=True)
def enable_custom_integration(enable_custom_integrations: None) -> None:
    """Load the integration from the checked-out source."""


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Describe a Funchal station entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Funchal",
        unique_id="112",
        version=4,
        data={CONF_PORT_ID: 112, CONF_STATION_NAME: "Funchal"},
    )


@pytest.fixture
def forecast() -> list[dict[str, str | float]]:
    """Include the high and low tides for the frozen test date."""
    return [
        {"date": "2026-07-12 11:00:00", "height": 2.8, "tide": "PM"},
        {"date": "2026-07-12 17:00:00", "height": 0.53, "tide": "BM"},
    ]


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    freezer: FrozenDateTimeFactory,
) -> MockConfigEntry:
    """Set up the config entry through Home Assistant."""
    freezer.move_to("2026-07-12T10:00:00+00:00")
    aioclient_mock.get(FORECAST_URL, json=forecast, params={"portID": 112, "period": 7})
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
