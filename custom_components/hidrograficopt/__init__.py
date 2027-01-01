"""The hidrograficopt integration."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MAJOR_VERSION, MINOR_VERSION, Platform
from homeassistant.core import HassJob
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import homeassistant.helpers.config_validation as cv
from homeassistant.loader import async_get_loaded_integration

from .api import InstitutoHidrogrficoApiClient
from .const import (
    CONF_PORT_ID,
    CONF_STATION_NAME,
    CONF_UPDATE_INTERVAL_MINUTES,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    LOGGER,
)
from .coordinator import InstitutoHidrogrficoDataUpdateCoordinator
from .data import InstitutoHidrogrficoData
from .service_actions import async_setup_services

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

    from .data import InstitutoHidrogrficoConfigEntry

PLATFORMS: list[Platform] = [Platform.SENSOR]
CURRENT_CONFIG_VERSION = 4

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up integration-wide actions."""
    await async_setup_services(hass)
    return True


def _port_id(value: object) -> int:
    """Accept the numeric station IDs used in current and migrated entries."""
    if not isinstance(value, int | str) or isinstance(value, bool):
        raise TypeError("Invalid tide station ID")
    return int(value)


def _validate_settings(entry: ConfigEntry) -> timedelta:
    """Validate the station and honor polling options stored by older versions."""
    _port_id(entry.data.get(CONF_PORT_ID))
    name = entry.data.get(CONF_STATION_NAME)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing station name")
    saved_minutes = entry.options.get(CONF_UPDATE_INTERVAL_MINUTES, DEFAULT_UPDATE_INTERVAL_MINUTES)
    try:
        minutes = float(saved_minutes)
    except TypeError, ValueError, OverflowError:
        minutes = 0.0
    # Older versions offered 5–360 minutes. A corrupt option is not a lost
    # station and must not require deleting the entry or its history.
    if not 5 <= minutes <= 360 or not minutes.is_integer():
        LOGGER.warning("Ignoring invalid saved polling interval, using %s minutes", DEFAULT_UPDATE_INTERVAL_MINUTES)
        minutes = DEFAULT_UPDATE_INTERVAL_MINUTES
    return timedelta(minutes=minutes)


def _report_invalid_station(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Tell the user when there is no station that can safely be loaded."""
    owner: dict[str, Any] = {}
    if MAJOR_VERSION > 2026 or MINOR_VERSION >= 11:
        owner["config_entry_id"] = entry.entry_id
    ir.async_create_issue(
        hass,
        DOMAIN,
        f"invalid_station_{entry.entry_id}",
        severity=ir.IssueSeverity.ERROR,
        is_fixable=False,
        translation_key="invalid_station",
        translation_placeholders={"entry_title": entry.title.strip() or entry.entry_id},
        **owner,
    )


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove entry-specific repairs on Core versions before 2026.11."""
    ir.async_delete_issue(hass, DOMAIN, f"invalid_station_{entry.entry_id}")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: InstitutoHidrogrficoConfigEntry,
) -> bool:
    """Set up hidrograficopt from a config entry."""
    try:
        interval = _validate_settings(entry)
    except (TypeError, ValueError, OverflowError) as err:
        _report_invalid_station(hass, entry)
        raise ConfigEntryError(translation_domain=DOMAIN, translation_key="poll_invalid_station") from err

    ir.async_delete_issue(hass, DOMAIN, f"invalid_station_{entry.entry_id}")
    client = InstitutoHidrogrficoApiClient(async_get_clientsession(hass))

    coordinator = InstitutoHidrogrficoDataUpdateCoordinator(
        hass=hass,
        logger=LOGGER,
        name=DOMAIN,
        config_entry=entry,
        update_interval=interval,
        always_update=False,
    )

    entry.runtime_data = InstitutoHidrogrficoData(
        client=client,
        integration=async_get_loaded_integration(hass, entry.domain),
        coordinator=coordinator,
    )

    # Home Assistant shutdown does not unload config entries.
    entry.async_on_unload(hass.async_add_shutdown_job(HassJob(coordinator.async_shutdown)))
    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(
    hass: HomeAssistant,
    entry: InstitutoHidrogrficoConfigEntry,
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_reload_entry(
    hass: HomeAssistant,
    entry: InstitutoHidrogrficoConfigEntry,
) -> None:
    """Reload a config entry."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate config entry data to the current schema."""
    if entry.version > CURRENT_CONFIG_VERSION:
        LOGGER.error(
            "Cannot migrate %s entry %s from unsupported future version %s",
            DOMAIN,
            entry.entry_id,
            entry.version,
        )
        return False

    if entry.version == CURRENT_CONFIG_VERSION:
        return True

    data = dict(entry.data)
    port_id_raw = data.get(CONF_PORT_ID, entry.unique_id)

    try:
        port_id = _port_id(port_id_raw)
    except TypeError, ValueError:
        _report_invalid_station(hass, entry)
        LOGGER.error("Cannot migrate %s entry %s: missing valid port_id", DOMAIN, entry.entry_id)
        return False

    name = data.get(CONF_STATION_NAME)
    if not isinstance(name, str) or not name.strip():
        name = entry.title.strip() or f"Port {port_id}"
    data[CONF_PORT_ID] = port_id
    data[CONF_STATION_NAME] = name
    data.pop("station_timezone", None)

    options = dict(entry.options)
    options.pop("timezone_override", None)

    hass.config_entries.async_update_entry(
        entry,
        version=CURRENT_CONFIG_VERSION,
        data=data,
        options=options,
    )
    LOGGER.info("Migrated %s entry %s to version %s", DOMAIN, entry.entry_id, CURRENT_CONFIG_VERSION)
    return True
