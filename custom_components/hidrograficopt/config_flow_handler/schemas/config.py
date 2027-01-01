"""Schema for user setup."""

from __future__ import annotations

import voluptuous as vol

from custom_components.hidrograficopt.const import CONF_PORT_ID
from homeassistant.helpers import selector


def _port_selector_options(port_options: list[selector.SelectOptionDict]) -> selector.SelectSelector:
    """Build station selector from options list."""
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=port_options,
            mode=selector.SelectSelectorMode.DROPDOWN,
            custom_value=False,
            sort=False,
        )
    )


def get_user_schema(
    *,
    port_options: list[selector.SelectOptionDict],
) -> vol.Schema:
    """Build schema for user setup."""
    if not port_options:
        msg = "Port options cannot be empty"
        raise ValueError(msg)

    return vol.Schema(
        {
            vol.Required(
                CONF_PORT_ID,
                default=port_options[0]["value"],
            ): _port_selector_options(port_options),
        }
    )
