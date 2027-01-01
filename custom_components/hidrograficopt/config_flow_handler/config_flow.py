"""Config flow for hidrograficopt."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from custom_components.hidrograficopt.api import (
    InstitutoHidrogrficoApiClient,
    InstitutoHidrogrficoApiClientCommunicationError,
    InstitutoHidrogrficoApiClientDataError,
    TideStation,
)
from custom_components.hidrograficopt.config_flow_handler.schemas import get_user_schema
from custom_components.hidrograficopt.config_flow_handler.validators import validate_port_id
from custom_components.hidrograficopt.const import CONF_PORT_ID, CONF_STATION_NAME, DOMAIN
from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession


class InstitutoHidrogrficoConfigFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for hidrograficopt."""

    VERSION = 4

    def __init__(self) -> None:
        """Initialize config flow handler."""
        self._stations: dict[int, TideStation] = {}

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """List stations and validate the selected port."""
        if not self._stations:
            client = InstitutoHidrogrficoApiClient(async_get_clientsession(self.hass))
            try:
                stations = await client.async_get_stations()
            except InstitutoHidrogrficoApiClientCommunicationError:
                return self.async_show_form(step_id="user", data_schema=vol.Schema({}), errors={"base": "connection"})
            except InstitutoHidrogrficoApiClientDataError:
                return self.async_show_form(step_id="user", data_schema=vol.Schema({}), errors={"base": "no_stations"})
            self._stations = {station.port_id: station for station in stations}

        errors: dict[str, str] = {}
        if user_input:
            port_id = int(user_input[CONF_PORT_ID])
            try:
                await validate_port_id(self.hass, port_id)
            except InstitutoHidrogrficoApiClientCommunicationError:
                errors["base"] = "connection"
            except InstitutoHidrogrficoApiClientDataError:
                errors["base"] = "invalid_port"
            else:
                station_name = self._stations[port_id].name
                data = {CONF_PORT_ID: port_id, CONF_STATION_NAME: station_name}
                await self.async_set_unique_id(str(port_id))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=station_name, data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=get_user_schema(
                port_options=[
                    selector.SelectOptionDict(value=str(port_id), label=f"{station.name} ({port_id})")
                    for port_id, station in self._stations.items()
                ],
            ),
            errors=errors,
        )
