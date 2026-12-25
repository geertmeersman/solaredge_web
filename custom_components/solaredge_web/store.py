"""SolarEdge Web persistent store."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORAGE_KEY, STORAGE_VERSION

_LOGGER = logging.getLogger(__name__)

HISTORY_MAX_DAYS = 365


class SolarEdgeWebStore:
    """Persist tokens and daily history across HA restarts."""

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

    def get_history(self) -> dict[str, Any]:
        """Return stored daily history."""
        return self._data.get("history", {})

    def get_daily_data(self) -> dict[str, Any] | None:
        """Return last stored daily coordinator data."""
        return self._data.get("daily_data")

    def get_pvoutput_uploaded(self) -> dict[str, int]:
        """Return {date: Wh} as last uploaded to PVOutput."""
        raw = self._data.get("pvoutput_uploaded")
        # Older versions stored a plain list of dates; ignore that format.
        return raw if isinstance(raw, dict) else {}

    async def async_mark_pvoutput_uploaded(self, date: str, energy_wh: int) -> None:
        """Remember the value uploaded to PVOutput for a date."""
        uploaded = self.get_pvoutput_uploaded()
        uploaded[date] = energy_wh
        self._data["pvoutput_uploaded"] = uploaded
        await self.async_save()

    async def async_update_history(self, date: str, values: dict[str, Any]) -> None:
        """Update history for a given date and prune old entries."""
        history = self._data.setdefault("history", {})
        history[date] = values
        # Prune to max days, keep most recent
        if len(history) > HISTORY_MAX_DAYS:
            for old_date in sorted(history.keys())[:-HISTORY_MAX_DAYS]:
                del history[old_date]
        await self.async_save()

    async def async_update_daily_data(self, data: dict[str, Any]) -> None:
        """Persist the latest daily coordinator data."""
        self._data["daily_data"] = data
        await self.async_save()

    async def async_remove(self) -> None:
        """Remove stored data."""
        await self._store.async_remove()
