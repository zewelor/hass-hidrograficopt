"""Set up tide stations through Home Assistant."""

from datetime import timedelta
from functools import partial
from http import HTTPStatus

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.hidrograficopt.const import CONF_PORT_ID, CONF_STATION_NAME, DOMAIN, HMAPI_BASE_URL
from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.history import get_significant_states
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from . import AiohttpClientMocker, MockConfigEntry  # noqa: TID251

STATIONS_URL = f"{HMAPI_BASE_URL}/tides/"
FORECAST_URL = f"{HMAPI_BASE_URL}/tidestation/"


@pytest.fixture(autouse=True)
def enable_custom_integration(recorder_db_url: str, enable_custom_integrations: None) -> None:
    """Prepare the recorder URL before the custom integration fixture starts Home Assistant."""


@pytest.fixture
def stations() -> dict[str, object]:
    """Describe two stations in the upstream GeoJSON format."""
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "properties": {"CODP": 112, "PORTO": "Funchal", "MAREGRAPH": "1"},
                "geometry": {"type": "Point", "coordinates": [-16.9, 32.6]},
            },
            {"properties": {"CODP": 113, "PORTO": "Porto"}},
        ],
    }


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ({"exc": TimeoutError}, "connection"),
        ({"json": {"features": []}}, "no_stations"),
    ],
)
async def test_station_list_failure_retries_in_same_flow(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    stations: dict[str, object],
    response: dict[str, object],
    error: str,
) -> None:
    """Retry a missing station list and select a station without restarting the flow."""
    aioclient_mock.get(STATIONS_URL, **response)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": error}
    assert not result["data_schema"].schema

    aioclient_mock.clear_requests()
    aioclient_mock.get(STATIONS_URL, json=stations)
    aioclient_mock.get(FORECAST_URL, json=forecast, params={"portID": 113, "period": 7})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PORT_ID: "113"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    config_entry = result["result"]
    assert config_entry.unique_id == "113"
    assert config_entry.title == "Porto"
    assert config_entry.data == {CONF_PORT_ID: 113, CONF_STATION_NAME: "Porto"}
    assert config_entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("response", "error"),
    [
        ({"status": HTTPStatus.SERVICE_UNAVAILABLE}, "connection"),
        ({"json": [{"tide": None, "height": None, "event": "New moon"}]}, "invalid_port"),
    ],
)
async def test_user_flow_recovers_from_station_validation_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    stations: dict[str, object],
    response: dict[str, object],
    error: str,
) -> None:
    """Validate the forecasts before creating the entry."""
    aioclient_mock.get(STATIONS_URL, json=stations)
    aioclient_mock.get(FORECAST_URL, **response, params={"portID": 112, "period": 7})
    aioclient_mock.get(FORECAST_URL, json=forecast, params={"portID": 113, "period": 7})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PORT_ID: "112"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PORT_ID: "113"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "113"
    assert result["result"].data == {CONF_PORT_ID: 113, CONF_STATION_NAME: "Porto"}


async def test_user_flow_aborts_duplicate_station(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    stations: dict[str, object],
) -> None:
    """A second setup flow cannot create another entry for a configured station."""
    config_entry.add_to_hass(hass)
    aioclient_mock.get(STATIONS_URL, json=stations)
    aioclient_mock.get(FORECAST_URL, json=forecast)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PORT_ID: "112"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [config_entry]


@pytest.mark.usefixtures("init_integration")
async def test_entry_offers_no_port_reconfiguration(hass: HomeAssistant, config_entry: MockConfigEntry) -> None:
    """The config-entry capability used by the UI excludes Reconfigure."""
    entry = hass.config_entries.async_get_entry(config_entry.entry_id)
    assert entry is not None
    assert not entry.supports_reconfigure


@pytest.mark.freeze_time("2026-07-12T10:00:00+00:00")
async def test_adding_station_keeps_existing_station_identity(
    recorder_mock: Recorder,
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    forecast: list[dict[str, str | float]],
    stations: dict[str, object],
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Give each station separate history identifiers and keep the original device."""
    start = dt_util.utcnow() - timedelta(seconds=1)
    state = hass.states.get("sensor.funchal_tide_status")
    assert state is not None
    funchal = entity_registry.async_get(state.entity_id)
    assert funchal is not None
    funchal_device = device_registry.async_get(funchal.device_id)
    assert funchal_device is not None

    freezer.tick(timedelta(minutes=1))
    aioclient_mock.get(STATIONS_URL, json=stations)
    aioclient_mock.get(FORECAST_URL, json=[forecast[1]], params={"portID": 113, "period": 7})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PORT_ID: "113"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "113"
    await hass.async_block_till_done()

    porto = entity_registry.async_get("sensor.porto_tide_status")
    assert porto is not None
    assert porto.config_entry_id == result["result"].entry_id != funchal.config_entry_id
    assert porto.unique_id != funchal.unique_id
    assert porto.device_id != funchal.device_id
    assert hass.states.get(porto.entity_id).state == "falling"
    assert hass.states.get(funchal.entity_id) == state
    assert entity_registry.async_get(funchal.entity_id) == funchal
    assert device_registry.async_get(funchal.device_id) == funchal_device
    assert init_integration.title == "Funchal"
    assert init_integration.data == {CONF_PORT_ID: 112, CONF_STATION_NAME: "Funchal"}
    assert init_integration.unique_id == "112"

    await hass.async_add_executor_job(recorder_mock.block_till_done)
    history = await recorder_mock.async_add_executor_job(
        partial(
            get_significant_states,
            hass,
            start,
            dt_util.utcnow() + timedelta(seconds=1),
            [funchal.entity_id, porto.entity_id],
        )
    )
    assert [record.state for record in history[funchal.entity_id]] == ["rising"]
    assert [record.state for record in history[porto.entity_id]] == ["falling"]
