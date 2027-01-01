"""HTTP client for Instituto Hidrografico HMAPI."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

import aiohttp

from custom_components.hidrograficopt.const import DEFAULT_PERIOD_DAYS, HMAPI_BASE_URL

from .models import TideEvent, TideStation
from .parsers import parse_stations, parse_tide_events


def _is_moon_phase(row: object) -> bool:
    """Distinguish lunar events from tide predictions missing their tide code."""
    if not isinstance(row, dict) or row.get("tide") is not None or row.get("height") is not None:
        return False

    if row.get("moon") in ("LN", "QC", "LC", "QM"):
        return True

    # Also accept phase labels without a code.
    return row.get("event") in (
        "Lua Nova",
        "Quarto Crescente",
        "Lua Cheia",
        "Quarto Minguante",
        "New moon",
        "First quarter",
        "Full moon",
        "Last quarter",
    )


class InstitutoHidrogrficoApiClientError(Exception):
    """Base exception for HMAPI client errors."""


class InstitutoHidrogrficoApiClientCommunicationError(InstitutoHidrogrficoApiClientError):
    """Communication-level error with HMAPI."""


class InstitutoHidrogrficoApiClientDataError(InstitutoHidrogrficoApiClientError):
    """Unexpected or invalid HMAPI response payload."""


class InstitutoHidrogrficoApiClient:
    """Thin async HTTP client for HMAPI endpoints."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize client with shared Home Assistant session."""
        self._session = session

    async def async_get_stations(self) -> list[TideStation]:
        """Return all stations from HMAPI /tides endpoint."""
        payload = await self._api_get_json("/tides/")
        stations = parse_stations(payload)
        if not stations:
            msg = "Station list is empty or invalid"
            raise InstitutoHidrogrficoApiClientDataError(msg)
        return stations

    async def async_get_tide_events(
        self,
        *,
        port_id: int,
        period_days: int = DEFAULT_PERIOD_DAYS,
    ) -> list[TideEvent]:
        """Return parsed tide events for a station."""
        payload = await self._api_get_json(
            "/tidestation/",
            params={
                "portID": port_id,
                "period": period_days,
            },
        )
        if not isinstance(payload, list):
            msg = "Tide forecast response must be a list"
            raise InstitutoHidrogrficoApiClientDataError(msg)
        events = parse_tide_events(payload)
        if not events and not all(_is_moon_phase(row) for row in payload):
            msg = "Tide forecast contains no valid events"
            raise InstitutoHidrogrficoApiClientDataError(msg)
        return events

    async def _api_get_json(
        self,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """Execute HMAPI GET request and return decoded JSON."""
        url = f"{HMAPI_BASE_URL}{endpoint}"

        try:
            async with asyncio.timeout(15), self._session.get(url, params=params) as response:
                response.raise_for_status()
                try:
                    return await response.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError) as exception:
                    msg = f"Invalid JSON payload from HMAPI endpoint {endpoint}"
                    raise InstitutoHidrogrficoApiClientDataError(msg) from exception

        except TimeoutError as exception:
            msg = f"Timeout while contacting HMAPI endpoint {endpoint}"
            raise InstitutoHidrogrficoApiClientCommunicationError(msg) from exception
        except (aiohttp.ClientError, socket.gaierror) as exception:
            # The raw exception can include a request URL with the station ID.
            detail = type(exception).__name__
            if isinstance(exception, aiohttp.ClientResponseError) and exception.status:
                detail = f"HTTP {exception.status}"
            msg = f"Communication error for HMAPI endpoint {endpoint}: {detail}"
            raise InstitutoHidrogrficoApiClientCommunicationError(msg) from exception
