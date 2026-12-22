"""SolarEdge Web persistent store."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORAGE_KEY, STORAGE_VERSION

_LOGGER = logging.getLogger(__name__)


class SolarEdgeWebStore:
    """Persist tokens across HA restarts."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize store."""
        self._store = Store(hass, STORAGE_VERSION, STORAGE_KEY.format(entry_id=entry_id))
        self._data: dict[str, Any] = {}

    async def async_load(self) -> None:
        """Load data from storage."""
        stored = await self._store.async_load()
        self._data = stored or {}

    async def async_save(self) -> None:
        """Save data to storage."""
        await self._store.async_save(self._data)

    def get_tokens(self) -> dict[str, Any]:
        """Return stored tokens."""
        return self._data.get("tokens", {})

    async def async_update_tokens(self, tokens: dict[str, Any]) -> None:
        """Update stored tokens."""
        self._data["tokens"] = tokens
        await self.async_save()

    async def async_remove(self) -> None:
        """Remove stored data."""
        await self._store.async_remove()
