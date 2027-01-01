"""Service registration for hidrograficopt."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from custom_components.hidrograficopt.const import DOMAIN, LOGGER
from custom_components.hidrograficopt.data import InstitutoHidrogrficoConfigEntry
from custom_components.hidrograficopt.service_actions.reload_data import async_handle_reload_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

SERVICE_RELOAD_DATA = "reload_data"


async def async_setup_services(hass: HomeAssistant) -> None:
    """Register integration services."""

    async def handle_reload_data(call: ServiceCall) -> ServiceResponse:
        if call.data:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unexpected_reload_data")
        entries = [
            cast(InstitutoHidrogrficoConfigEntry, entry)
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
        ]
        if not entries:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_loaded_stations")

        results: dict[str, ServiceResponse] = {}
        first_error: HomeAssistantError | None = None
        for entry in entries:
            try:
                results[entry.entry_id] = await async_handle_reload_data(entry)
            except HomeAssistantError as error:
                if first_error is None:
                    first_error = error

        if first_error is not None:
            raise first_error
        return cast(ServiceResponse, {"status": "ok", "results": results})

    if not hass.services.has_service(DOMAIN, SERVICE_RELOAD_DATA):
        hass.services.async_register(
            DOMAIN,
            SERVICE_RELOAD_DATA,
            handle_reload_data,
            supports_response=SupportsResponse.OPTIONAL,
        )

    LOGGER.debug("Registered services for %s", DOMAIN)
