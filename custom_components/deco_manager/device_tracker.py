"""
device_tracker.py — Device trackers para clientes conectados.
"""
from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.components.device_tracker import SourceType
from homeassistant.components.device_tracker.config_entry import ScannerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_BAND, ATTR_BLOCKED, ATTR_CONN_TYPE, ATTR_DOWN_KBPS,
    ATTR_DECO_NODE, ATTR_IP, ATTR_LAST_SEEN, ATTR_MAC, ATTR_UP_KBPS, DOMAIN,
)
from .coordinator import DecoCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Configura device trackers a partir da config entry."""
    coordinator: DecoCoordinator = hass.data[DOMAIN][entry.entry_id]

    # Rastreia MACs já adicionados para não duplicar
    known_macs: set[str] = set()

    @callback
    def _async_add_new_clients() -> None:
        new_entities = []
        for client in coordinator.data.clients:
            mac = client.get("mac", "").upper()
            if mac and mac not in known_macs:
                known_macs.add(mac)
                new_entities.append(DecoClientTracker(coordinator, mac))
        if new_entities:
            async_add_entities(new_entities)

    # Adiciona entidades existentes e escuta novos
    _async_add_new_clients()
    entry.async_on_unload(
        coordinator.async_add_listener(_async_add_new_clients)
    )


class DecoClientTracker(CoordinatorEntity[DecoCoordinator], ScannerEntity):
    """Device tracker para um cliente conectado ao Deco."""

    _attr_source_type = SourceType.ROUTER

    def __init__(self, coordinator: DecoCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac            = mac
        self._attr_unique_id = f"deco_client_{mac.replace(':', '').lower()}"
        self._last_client_data: dict = {}

    @property
    def _client_data(self) -> dict:
        """Dados atuais deste cliente."""
        for client in self.coordinator.data.clients:
            if client.get("mac", "").upper() == self._mac:
                self._last_client_data = client
                return client
        return self._last_client_data  # mantém último estado conhecido

    @property
    def name(self) -> str:
        return self._client_data.get("name") or self._mac

    @property
    def is_connected(self) -> bool:
        """True se o cliente está na lista de conectados."""
        return any(
            c.get("mac", "").upper() == self._mac
            for c in self.coordinator.data.clients
        )

    @property
    def ip_address(self) -> str | None:
        return self._client_data.get("ip")

    @property
    def mac_address(self) -> str:
        return self._mac

    @property
    def hostname(self) -> str | None:
        return self._client_data.get("name")

    @property
    def extra_state_attributes(self) -> dict:
        data      = self._client_data
        deco_mac  = data.get("deco_mac", "")
        deco_name = self._deco_name_for(deco_mac)
        conn      = data.get("connection_type", "")
        band      = conn if conn in ("band2_4", "band5") else ""

        return {
            ATTR_MAC:       self._mac,
            ATTR_IP:        data.get("ip", ""),
            ATTR_DECO_NODE: deco_name,
            ATTR_CONN_TYPE: data.get("wire_type", ""),
            ATTR_BAND:      "2.4GHz" if band == "band2_4" else ("5GHz" if band == "band5" else ""),
            ATTR_UP_KBPS:   round(float(data.get("up_speed", 0) or 0), 1),
            ATTR_DOWN_KBPS: round(float(data.get("down_speed", 0) or 0), 1),
            ATTR_BLOCKED:   self._mac in self.coordinator.data.blocked_macs,
            ATTR_LAST_SEEN: datetime.now().strftime("%Y-%m-%d %H:%M:%S") if self.is_connected else "",
        }

    def _deco_name_for(self, deco_mac: str) -> str:
        for device in self.coordinator.data.devices:
            if device.get("mac", "").upper() == deco_mac.upper():
                return (
                    device.get("custom_nickname")
                    or device.get("nickname")
                    or deco_mac
                )
        return deco_mac
