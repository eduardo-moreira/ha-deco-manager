"""
coordinator.py — DataUpdateCoordinator central
===============================================
Gerencia o polling e distribui dados para todas as entidades.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DecoApi, DecoApiError, DecoConnectionError

_LOGGER = logging.getLogger(__name__)


@dataclass
class DecoData:
    """Dados retornados a cada poll."""
    devices: list[dict] = field(default_factory=list)   # nós Deco
    clients: list[dict] = field(default_factory=list)   # clientes conectados
    blocked_macs: set[str] = field(default_factory=set) # MACs bloqueados


class DecoCoordinator(DataUpdateCoordinator[DecoData]):
    """Coordinator que faz polling do Deco e distribui para as entidades."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: DecoApi,
        poll_interval: int = 30,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name="TP-Link Deco Manager",
            update_interval=timedelta(seconds=poll_interval),
        )
        self.api = api

    async def _async_update_data(self) -> DecoData:
        """Busca dados do Deco — chamado automaticamente pelo coordinator."""
        try:
            await self.api._ensure_login()

            devices  = await self.api.async_list_devices()
            clients  = await self.api.async_list_clients(devices)
            blocklist = await self.api.async_get_blocklist()
            blocked_macs = {e.get("mac", "").upper() for e in blocklist}

            _LOGGER.debug(
                "Poll OK — %d nós, %d clientes, %d bloqueados",
                len(devices), len(clients), len(blocked_macs),
            )
            return DecoData(
                devices=devices,
                clients=clients,
                blocked_macs=blocked_macs,
            )
        except DecoConnectionError as err:
            raise UpdateFailed(f"Erro de conexão com o Deco: {err}") from err
        except DecoApiError as err:
            self.api.clear_auth()
            raise UpdateFailed(f"Erro na API do Deco: {err}") from err
