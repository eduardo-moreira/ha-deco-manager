"""
switch.py — Switch de bloqueio por dispositivo.
================================================
Cada cliente tem um switch:
  ON  = acesso LIBERADO (não bloqueado)
  OFF = acesso BLOQUEADO
"""
from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_MAC, DOMAIN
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
    def _async_add_new_switches() -> None:
        new_entities = []
        for client in coordinator.data.clients:
            mac = client.get("mac", "").upper()
            if mac and mac not in known_macs:
                known_macs.add(mac)
                new_entities.append(DecoBlockSwitch(coordinator, mac))
        # Também cria switches para MACs bloqueados que não estão online
        for mac in coordinator.data.blocked_macs:
            if mac not in known_macs:
                known_macs.add(mac)
                new_entities.append(DecoBlockSwitch(coordinator, mac))
        if new_entities:
            async_add_entities(new_entities)

    _async_add_new_switches()
    entry.async_on_unload(
        coordinator.async_add_listener(_async_add_new_switches)
    )


class DecoBlockSwitch(CoordinatorEntity[DecoCoordinator], SwitchEntity):
    """
    Switch de acesso à internet para um dispositivo.
    ON  = acesso liberado
    OFF = acesso bloqueado
    """

    _attr_icon = "mdi:wifi"

    def __init__(self, coordinator: DecoCoordinator, mac: str) -> None:
        super().__init__(coordinator)
        self._mac            = mac
        self._attr_unique_id = f"deco_block_{mac.replace(':', '').lower()}"

    @property
    def _client_data(self) -> dict:
        for client in self.coordinator.data.clients:
            if client.get("mac", "").upper() == self._mac:
                return client
        return {}

    @property
    def name(self) -> str:
        client_name = self._client_data.get("name") or self._mac
        return f"{client_name} — Acesso"

    @property
    def is_on(self) -> bool:
        """True = liberado (não bloqueado)."""
        return self._mac not in self.coordinator.data.blocked_macs

    @property
    def icon(self) -> str:
        return "mdi:wifi" if self.is_on else "mdi:wifi-off"

    @property
    def extra_state_attributes(self) -> dict:
        return {ATTR_MAC: self._mac}

    async def async_turn_on(self, **kwargs) -> None:
        """Libera acesso (desbloqueia)."""
        await self.coordinator.api.async_unblock_mac(self._mac)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:
        """Bloqueia acesso."""
        await self.coordinator.api.async_block_mac(self._mac)
        await self.coordinator.async_request_refresh()
