"""Tide sensors for hidrograficopt."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from custom_components.hidrograficopt.api import TideDirection
from custom_components.hidrograficopt.entity import InstitutoHidrogrficoEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import UnitOfLength

if TYPE_CHECKING:
    from custom_components.hidrograficopt.coordinator import InstitutoHidrogrficoDataUpdateCoordinator

ENTITY_DESCRIPTIONS = (
    SensorEntityDescription(
        key="next_high_tide_time",
        translation_key="next_high_tide_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        has_entity_name=True,
    ),
    SensorEntityDescription(
        key="next_high_tide_height",
        translation_key="next_high_tide_height",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=2,
        has_entity_name=True,
    ),
    SensorEntityDescription(
        key="next_low_tide_time",
        translation_key="next_low_tide_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        has_entity_name=True,
    ),
    SensorEntityDescription(
        key="next_low_tide_height",
        translation_key="next_low_tide_height",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=2,
        has_entity_name=True,
    ),
    SensorEntityDescription(
        key="tide_status",
        translation_key="tide_status",
        device_class=SensorDeviceClass.ENUM,
        options=[direction.value for direction in TideDirection],
        has_entity_name=True,
    ),
)


class InstitutoHidrogrficoTideSensor(SensorEntity, InstitutoHidrogrficoEntity):
    """Represents one derived tide sensor value."""

    def __init__(
        self,
        coordinator: InstitutoHidrogrficoDataUpdateCoordinator,
        entity_description: SensorEntityDescription,
    ) -> None:
        """Initialize tide sensor."""
        super().__init__(coordinator, entity_description)

    @property
    def native_value(self) -> datetime | float | str | None:
        """Return the current value for this sensor key."""
        data = self.coordinator.data
        match self.entity_description.key:
            case "next_high_tide_time":
                next_high = data["next_high"]
                return next_high.time if next_high else None
            case "next_high_tide_height":
                next_high = data["next_high"]
                return next_high.height_m if next_high else None
            case "next_low_tide_time":
                next_low = data["next_low"]
                return next_low.time if next_low else None
            case "next_low_tide_height":
                next_low = data["next_low"]
                return next_low.height_m if next_low else None
            case _:
                return data["tide_status"].value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional attributes for status sensor."""
        if self.entity_description.key != "tide_status":
            return None

        data = self.coordinator.data
        serialized_events = [
            {
                "time": event.time.isoformat(),
                "height": event.height_m,
                "type": event.tide_type.value,
            }
            for event in data["events"]
        ]

        return {
            "port_id": data["port_id"],
            "station_name": data["station_name"],
            "source_timezone": data["source_timezone"],
            "tides": serialized_events,
            "events_count": len(serialized_events),
        }
