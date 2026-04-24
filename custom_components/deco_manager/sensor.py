"""
sensor.py — Sensores para cada nó Deco no mesh.
"""
from __future__ import annotations

import logging

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_CPU, ATTR_FIRMWARE, ATTR_MAC, ATTR_MEM, ATTR_MODEL, ATTR_ROLE, DOMAIN
from .coordinator import DecoCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DecoCoordinator = hass.data[DOMAIN][entry.entry_id]
    known_macs: set[str] = set()

    @callback
    def _async_add_new_nodes() -> None:
        new_entities = []
        for device in coordinator.data.devices:
            mac = device.get("mac", "").upper()
            if mac and mac not in known_macs:
                known_macs.add(mac)
                new_entities.append(DecoNodeSensor(coordinator, mac))
        if new_entities:
            async_add_entities(new_entities)

    _async_add_new_nodes()
    entry.async_on_unload(
        coordinator.async_add_listener(_async_add_new_nodes)
    )


class DecoNodeSensor(CoordinatorEntity[DecoCoordinator], SensorEntity):
    """Sensor para um nó Deco no mesh."""

    _attr_icon = "mdi:router-wireless"

    def __init__(self, coordinator: DecoCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac            = mac
        self._attr_unique_id = f"deco_node_{mac.replace(':', '').lower()}"

    @property
    def _device_data(self) -> dict:
        for device in self.coordinator.data.devices:
            if device.get("mac", "").upper() == self._mac:
                return device
        return {}

    @property
    def name(self) -> str:
        data = self._device_data
        node_name = (
            data.get("custom_nickname")
            or data.get("nickname")
            or f"Deco {self._mac[-5:]}"
        )
        return f"Deco {node_name}"

    @property
    def native_value(self) -> str:
        data = self._device_data
        return "online" if data.get("inet_status") == "online" else "offline"

    @property
    def extra_state_attributes(self) -> dict:
        data = self._device_data
        return {
            ATTR_MAC:      self._mac,
            ATTR_ROLE:     "Master" if data.get("role") == "master" else "Satellite",
            ATTR_MODEL:    data.get("device_model", ""),
            ATTR_FIRMWARE: data.get("software_ver", ""),
            ATTR_CPU:      data.get("cpu_usage", 0),
            ATTR_MEM:      data.get("mem_usage", 0),
            "ip":          data.get("device_ip", ""),
        }
