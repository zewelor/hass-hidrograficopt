"""DataUpdateCoordinator for HMAPI tides."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import TYPE_CHECKING, TypedDict

from custom_components.hidrograficopt.api import (
    InstitutoHidrogrficoApiClientCommunicationError,
    InstitutoHidrogrficoApiClientDataError,
    TideDirection,
    TideEvent,
    TideType,
)
from custom_components.hidrograficopt.const import CONF_PORT_ID, CONF_STATION_NAME, DEFAULT_PERIOD_DAYS, DOMAIN
from homeassistant.core import callback
from homeassistant.helpers import update_coordinator
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from collections.abc import Callable

    from custom_components.hidrograficopt.data import InstitutoHidrogrficoConfigEntry


class InstitutoHidrogrficoTideData(TypedDict):
    """Tide predictions and current values derived from the last successful fetch."""

    port_id: int
    station_name: str
    events: list[TideEvent]
    upcoming_events: list[TideEvent]
    next_high: TideEvent | None
    next_low: TideEvent | None
    tide_status: TideDirection
    last_update: datetime
    source_timezone: str


class InstitutoHidrogrficoDataUpdateCoordinator(DataUpdateCoordinator[InstitutoHidrogrficoTideData]):
    """Coordinator that fetches and derives tide data for one station."""

    config_entry: InstitutoHidrogrficoConfigEntry
    _cancel_tide: Callable[[], None] | None = None

    async def _async_update_data(self) -> InstitutoHidrogrficoTideData:
        """Fetch station data and compute derived fields."""
        port_id = int(self.config_entry.data[CONF_PORT_ID])
        station_name = self.config_entry.data[CONF_STATION_NAME]
        try:
            events = await self.config_entry.runtime_data.client.async_get_tide_events(
                port_id=port_id,
                period_days=DEFAULT_PERIOD_DAYS,
            )
        except InstitutoHidrogrficoApiClientCommunicationError as exception:
            # The minimum HA version only has the generic update error.
            unreachable = getattr(update_coordinator, "UpdateFailedUnreachable", UpdateFailed)
            raise unreachable(
                str(exception),
                translation_domain=DOMAIN,
                translation_key="poll_cannot_connect",
            ) from exception
        except InstitutoHidrogrficoApiClientDataError as exception:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="poll_invalid_response") from exception

        now = dt_util.utcnow()
        if self.data and (upcoming := self.data["upcoming_events"]) and upcoming[0].time <= now:
            # Yield a full loop iteration so due time triggers run before their timestamp changes.
            timers_ready = asyncio.Event()
            self.hass.loop.call_soon(timers_ready.set)
            await timers_ready.wait()
            now = dt_util.utcnow()
        return _forecast(port_id, station_name, events, now)

    @callback
    def _async_refresh_finished(self) -> None:
        """Replace the local timer after fetching a new forecast or losing the API."""
        super()._async_refresh_finished()
        if self._cancel_tide:
            self._cancel_tide()
            self._cancel_tide = None
        if self.last_update_success and not self._shutdown_requested:
            self._schedule_tide()

    def _schedule_tide(self) -> None:
        """Recalculate at the next high or low without polling the API."""
        if upcoming := self.data["upcoming_events"]:
            self._cancel_tide = async_track_point_in_utc_time(self.hass, self._tide_due, upcoming[0].time)

    @callback
    def _tide_due(self, _now: datetime) -> None:
        """Let time triggers consume the current timestamp before replacing it."""
        self._cancel_tide = self.hass.loop.call_soon(self._advance_tide).cancel

    @callback
    def _advance_tide(self) -> None:
        """Publish the new predictions without resetting the polling interval."""
        self._cancel_tide = None
        data = self.data
        self.data = _forecast(data["port_id"], data["station_name"], data["events"], dt_util.utcnow())
        self.data["last_update"] = data["last_update"]
        self._schedule_tide()
        self.async_update_listeners()

    async def async_shutdown(self) -> None:
        """Cancel the tide callback on entry unload or Home Assistant shutdown."""
        if self._cancel_tide:
            self._cancel_tide()
            self._cancel_tide = None
        await super().async_shutdown()


def _forecast(
    port_id: int,
    station_name: str,
    events: list[TideEvent],
    now: datetime,
) -> InstitutoHidrogrficoTideData:
    """Derive the next tides from the ordered UTC predictions."""
    upcoming_events = [event for event in events if event.time > now]
    return {
        "port_id": port_id,
        "station_name": station_name,
        "events": events,
        "upcoming_events": upcoming_events,
        "next_high": _find_next_tide(upcoming_events, TideType.HIGH),
        "next_low": _find_next_tide(upcoming_events, TideType.LOW),
        "tide_status": _resolve_tide_direction(upcoming_events),
        "last_update": now,
        "source_timezone": "UTC",
    }


def _find_next_tide(events: list[TideEvent], tide_type: TideType) -> TideEvent | None:
    """Return nearest upcoming tide for a given tide type."""
    return next((event for event in events if event.tide_type is tide_type), None)


def _resolve_tide_direction(events: list[TideEvent]) -> TideDirection:
    """Resolve tide direction from nearest upcoming event."""
    if not events:
        return TideDirection.UNKNOWN
    return TideDirection.RISING if events[0].tide_type is TideType.HIGH else TideDirection.FALLING
