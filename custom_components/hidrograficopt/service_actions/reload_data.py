"""Service handlers for reloading coordinator data."""

from __future__ import annotations

from typing import TYPE_CHECKING

from custom_components.hidrograficopt.const import DOMAIN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from custom_components.hidrograficopt.data import InstitutoHidrogrficoConfigEntry
    from homeassistant.core import ServiceResponse


async def async_handle_reload_data(
    entry: InstitutoHidrogrficoConfigEntry,
) -> ServiceResponse:
    """Force coordinator refresh and return diagnostic response."""
    coordinator = entry.runtime_data.coordinator
    started = dt_util.now()

    await coordinator.async_refresh()
    if not coordinator.last_update_success:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="reload_failed",
            translation_placeholders={"station": entry.title},
        ) from coordinator.last_exception

    duration_ms = (dt_util.now() - started).total_seconds() * 1000
    return {
        "status": "success",
        "entry_id": entry.entry_id,
        "timestamp": dt_util.now().isoformat(),
        "duration_ms": round(duration_ms, 2),
        "last_update_success": coordinator.last_update_success,
    }
