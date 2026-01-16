"""Sensor platform for Zyxel Modem integration."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfDataRate, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import DOMAIN


def _format_uptime(data: dict[str, Any]) -> str | None:
    """Format uptime in a human-readable way."""
    uptime = data.get("uptime_seconds")
    if not uptime:
        return None
    
    days = uptime // 86400
    hours = (uptime % 86400) // 3600
    
    if days > 0 and hours > 0:
        return f"{days} day{'s' if days != 1 else ''} {hours} hour{'s' if hours != 1 else ''}"
    elif days > 0:
        return f"{days} day{'s' if days != 1 else ''}"
    else:
        return f"{hours} hour{'s' if hours != 1 else ''}"


@dataclass
class ZyxelSensorEntityDescription(SensorEntityDescription):
    """Describes Zyxel Modem sensor entity."""

    value_fn: Callable[[dict[str, Any]], Any] | None = None


SENSORS: tuple[ZyxelSensorEntityDescription, ...] = (
    ZyxelSensorEntityDescription(
        key="download_speed",
        name="Download Speed",
        native_unit_of_measurement="Mbit/s",
        device_class=SensorDeviceClass.DATA_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:download",
        suggested_display_precision=2,
        value_fn=lambda data: data.get("rx_mbps"),
    ),
    ZyxelSensorEntityDescription(
        key="upload_speed",
        name="Upload Speed",
        native_unit_of_measurement="Mbit/s",
        device_class=SensorDeviceClass.DATA_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:upload",
        suggested_display_precision=2,
        value_fn=lambda data: data.get("tx_mbps"),
    ),
    ZyxelSensorEntityDescription(
        key="uptime",
        name="Uptime",
        icon="mdi:clock-outline",
        value_fn=_format_uptime,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Zyxel Modem sensors from a config entry."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    entities = [
        ZyxelModemSensor(coordinator, entry, description) for description in SENSORS
    ]

    async_add_entities(entities)


class ZyxelModemSensor(CoordinatorEntity, SensorEntity):
    """Representation of a Zyxel Modem sensor."""

    entity_description: ZyxelSensorEntityDescription

    def __init__(
        self,
        coordinator: DataUpdateCoordinator,
        entry: ConfigEntry,
        description: ZyxelSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_has_entity_name = True
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        
        # Get model and firmware from coordinator data
        model = coordinator.data.get("model", "VMG4005-B50A") if coordinator.data else "VMG4005-B50A"
        firmware = coordinator.data.get("firmware") if coordinator.data else None
        
        device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": f"Zyxel Modem ({entry.data['host']})",
            "manufacturer": "Zyxel",
            "model": model,
        }
        
        if firmware:
            device_info["sw_version"] = firmware
            
        self._attr_device_info = device_info

    @property
    def native_value(self) -> Any:
        """Return the state of the sensor."""
        if self.entity_description.value_fn:
            value = self.entity_description.value_fn(self.coordinator.data)

            if value is None:
                return None

            # Convert to float for numeric values
            if isinstance(value, (int, float)):
                return float(value)

            return value

        return None

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional state attributes."""
        if self.coordinator.data:
            return {
                "interface": self.coordinator.data.get("interface"),
            }
        return None
