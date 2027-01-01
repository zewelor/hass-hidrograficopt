"""Load legacy entries through Home Assistant's config entry lifecycle."""

from datetime import timedelta

import pytest

from custom_components.hidrograficopt import async_migrate_entry
from custom_components.hidrograficopt.const import (
    CONF_PORT_ID,
    CONF_STATION_NAME,
    CONF_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    HMAPI_BASE_URL,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_translations

from . import AiohttpClientMocker, MockConfigEntry  # noqa: TID251

FORECAST_URL = f"{HMAPI_BASE_URL}/tidestation/"


@pytest.mark.parametrize(
    ("version", "title", "data", "expected_name"),
    [
        (2, "", {}, "Port 112"),
        (3, "Funchal", {CONF_PORT_ID: "112", CONF_STATION_NAME: " "}, "Funchal"),
        (3, " ", {CONF_PORT_ID: "112", CONF_STATION_NAME: " "}, "Port 112"),
        (
            3,
            "My station",
            {CONF_PORT_ID: "112", CONF_STATION_NAME: "Funchal", "station_timezone": "Europe/Lisbon"},
            "Funchal",
        ),
    ],
)
async def test_migrate_and_load_legacy_station(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    *,
    version: int,
    title: str,
    data: dict[str, str],
    expected_name: str,
) -> None:
    """Migrate older entries and preserve their identity and polling option."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=version,
        title=title,
        unique_id="112",
        data=data,
        options={CONF_UPDATE_INTERVAL_MINUTES: 30, "timezone_override": "Atlantic/Madeira"},
    )
    entry.add_to_hass(hass)
    aioclient_mock.get(FORECAST_URL, json=forecast, params={"portID": 112, "period": 7})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 4
    assert entry.unique_id == "112"
    assert entry.data == {CONF_PORT_ID: 112, CONF_STATION_NAME: expected_name}
    assert entry.options == {CONF_UPDATE_INTERVAL_MINUTES: 30}
    assert aioclient_mock.call_count == 1


@pytest.mark.parametrize(("version", "unique_id"), [(2, "demo"), (5, "112")])
async def test_reject_unsupported_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, version: int, unique_id: str
) -> None:
    """Leave invalid template entries and future entries intact after migration failure."""
    entry = MockConfigEntry(domain=DOMAIN, version=version, unique_id=unique_id)
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
    assert entry.version == version
    assert entry.unique_id == unique_id
    assert aioclient_mock.call_count == 0
    issues = ir.async_get(hass)
    issue_id = f"invalid_station_{entry.entry_id}"
    if version == 2:
        issue = issues.async_get_issue(DOMAIN, issue_id)
        assert issue is not None
        assert issue.translation_key == "invalid_station"
        assert not issue.is_fixable
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, issue_id) is None


async def test_setup_retry_recovers(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
) -> None:
    """Delay setup when HMAPI is unreachable, and load once it returns."""
    config_entry.add_to_hass(hass)
    aioclient_mock.get(FORECAST_URL, exc=TimeoutError)

    assert not await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"invalid_station_{config_entry.entry_id}") is None
    assert hass.states.get("sensor.funchal_tide_status") is None

    aioclient_mock.clear_requests()
    aioclient_mock.get(FORECAST_URL, json=forecast)
    assert await hass.config_entries.async_reload(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.funchal_tide_status") is not None


@pytest.mark.parametrize(
    "data",
    [
        {CONF_STATION_NAME: "Funchal"},
        {CONF_PORT_ID: True, CONF_STATION_NAME: "Funchal"},
        {CONF_PORT_ID: 112, CONF_STATION_NAME: " "},
    ],
)
async def test_invalid_current_entry_never_calls_api(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, data: dict[str, object]
) -> None:
    """An incomplete entry cannot request a forecast for the wrong station."""
    entry = MockConfigEntry(domain=DOMAIN, version=4, unique_id="112", data=data)
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert aioclient_mock.call_count == 0
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"invalid_station_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_key == "invalid_station"
    assert issue.severity is ir.IssueSeverity.ERROR


async def test_repairs_identify_each_invalid_station(hass: HomeAssistant) -> None:
    """Users with several broken entries can tell which one each repair concerns."""
    issues = ir.async_get(hass)
    for port_id, title in (("112", "Funchal"), ("150", "Cascais")):
        entry = MockConfigEntry(domain=DOMAIN, version=4, unique_id=port_id, title=title, data={})
        entry.add_to_hass(hass)
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        issue = issues.async_get_issue(DOMAIN, f"invalid_station_{entry.entry_id}")
        assert issue is not None
        translations = await async_get_translations(hass, "en", "issues", {DOMAIN})
        template = translations[f"component.{DOMAIN}.issues.{issue.translation_key}.title"]
        assert title in template.format(**(issue.translation_placeholders or {}))


@pytest.mark.parametrize(("version", "accepted"), [(4, True), (5, False)], ids=["current", "future"])
async def test_migration_guard_keeps_entry_untouched(hass: HomeAssistant, version: int, accepted: bool) -> None:
    """Check the migration hook contract even when Core handles these versions first."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=version,
        title="Funchal",
        unique_id="112",
        data={CONF_PORT_ID: 112, CONF_STATION_NAME: "Funchal"},
        options={CONF_UPDATE_INTERVAL_MINUTES: 30},
    )
    entry.add_to_hass(hass)
    original = entry.as_dict()

    assert await async_migrate_entry(hass, entry) is accepted
    assert hass.config_entries.async_get_entry(entry.entry_id) is entry
    assert entry.as_dict() == original


@pytest.mark.parametrize(
    ("minutes", "expected_minutes"),
    [
        (5, 5),
        ("30", 30),
        (360.0, 360),
        (0, 60),
        (-1, 60),
        (1, 60),
        (30.5, 60),
        (360.5, 60),
        (361, 60),
        (True, 60),
        ("invalid", 60),
        (None, 60),
    ],
)
async def test_legacy_interval_preserves_settings_and_falls_back_to_hourly(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    forecast: list[dict[str, str | float]],
    *,
    minutes: float | str | None,
    expected_minutes: int,
) -> None:
    """Unusable legacy options cannot trigger a fast loop or require deleting a healthy station."""
    aioclient_mock.get(FORECAST_URL, json=forecast)
    config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(config_entry, options={CONF_UPDATE_INTERVAL_MINUTES: minutes})
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.unique_id == "112"
    assert config_entry.options == {CONF_UPDATE_INTERVAL_MINUTES: minutes}
    assert config_entry.runtime_data.coordinator.update_interval == timedelta(minutes=expected_minutes)
    assert aioclient_mock.call_count == 1
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"invalid_station_{config_entry.entry_id}") is None
