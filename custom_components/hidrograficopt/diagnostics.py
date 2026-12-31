"""Diagnostics support for hidrograficopt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.helpers.redact import async_redact_data

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .api import TideEvent
    from .data import InstitutoHidrogrficoConfigEntry


def _event_summary(event: TideEvent | None) -> dict[str, Any] | None:
    """Serialize a forecast as UTC time, height in meters, and tide type."""
    if event is None:
        return None
    return {"time": event.time.isoformat(), "height": event.height_m, "type": event.tide_type.value}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: InstitutoHidrogrficoConfigEntry,
) -> dict[str, Any]:
    """Return forecast timing and refresh status without the station or raw errors."""
    result: dict[str, Any] = {
        "entry": {
            "version": entry.version,
            "minor_version": entry.minor_version,
            "state": str(entry.state),
            "data": async_redact_data(entry.data, set(entry.data)),
        },
        "coordinator": None,
        "station": None,
    }
    if not hasattr(entry, "runtime_data"):
        return result

    coordinator = entry.runtime_data.coordinator
    result["coordinator"] = {
        "last_update_success": coordinator.last_update_success,
        "last_exception": type(coordinator.last_exception).__name__ if coordinator.last_exception else None,
        "update_interval": str(coordinator.update_interval),
    }
    if data := coordinator.data:
        result["station"] = {
            "source_timezone": data["source_timezone"],
            "events_count": len(data["events"]),
            "next_high": _event_summary(data["next_high"]),
            "next_low": _event_summary(data["next_low"]),
            "tide_status": data["tide_status"].value,
            "events_sample": [_event_summary(event) for event in data["events"][:10]],
        }
    return result
