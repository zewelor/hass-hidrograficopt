from __future__ import annotations

import pytest

from custom_components.hidrograficopt.config_flow_handler.schemas.config import get_user_schema


def test_get_user_schema_requires_non_empty_port_options() -> None:
    with pytest.raises(ValueError):
        get_user_schema(port_options=[])


def test_get_user_schema_uses_first_option_if_default_missing() -> None:
    schema = get_user_schema(
        port_options=[
            {"value": "112", "label": "Leixoes (112)"},
            {"value": "113", "label": "Porto (113)"},
        ],
        default_port_id=99999,
    )

    required_key = next(iter(schema.schema))
    assert required_key.default() == "112"
