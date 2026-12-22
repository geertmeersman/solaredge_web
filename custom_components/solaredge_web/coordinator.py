"""Coordinators for SolarEdge Web."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import SolarEdgeWebClient
from .const import CONF_SITE_ID, DAILY_SCAN_INTERVAL, DOMAIN, LIVE_SCAN_INTERVAL
from .exceptions import SolarEdgeWebException

_LOGGER = logging.getLogger(__name__)


class SolarEdgeWebLiveCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for live data (every minute)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: SolarEdgeWebClient) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_live",
            update_interval=timedelta(minutes=LIVE_SCAN_INTERVAL),
        )
        self.client = client
        self.site_id = str(entry.data[CONF_SITE_ID])

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch live data."""
        try:
            live, flow, comm = (
                await self.client.async_get_live_power(self.site_id),
                await self.client.async_get_power_flow(self.site_id),
                await self.client.async_get_communication(self.site_id),
            )
        except ConfigEntryAuthFailed:
            raise
        except SolarEdgeWebException as err:
            raise UpdateFailed(f"SolarEdge live update failed: {err}") from err

        return {
            "current_power": live.get("currentAcPower", 0.0),
            "max_ac_power": live.get("maxAcPower"),
            "is_producing": flow.get("solarProduction", {}).get("isProducing", False),
            "is_communicating": flow.get("isCommunicating", False),
            "last_update_time": flow.get("lastUpdateTime"),
            "connectivity": comm.get("connectivityStatus"),
        }


class SolarEdgeWebDailyCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for daily/lifetime data (every 15 minutes)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: SolarEdgeWebClient) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_daily",
            update_interval=timedelta(minutes=DAILY_SCAN_INTERVAL),
        )
        self.client = client
        self.site_id = str(entry.data[CONF_SITE_ID])

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch daily and lifetime data."""
        today = dt_util.now().strftime("%Y-%m-%d")
        try:
            energy, benefits, yearly, lifetime = (
                await self.client.async_get_energy_today(self.site_id, today),
                await self.client.async_get_environmental_benefits(self.site_id),
                await self.client.async_get_yearly_energy(self.site_id),
                await self.client.async_get_lifetime_energy(self.site_id, today),
            )
        except ConfigEntryAuthFailed:
            raise
        except SolarEdgeWebException as err:
            raise UpdateFailed(f"SolarEdge daily update failed: {err}") from err

        current_year = dt_util.now().year
        years = yearly.get("energyByYears", [])
        energy_this_year = next(
            (e["value"] for e in years if e["year"] == current_year), None
        )
        lifetime_energy = (lifetime.get("summary") or {}).get("production")

        return {
            "energy_today": (energy.get("summary") or {}).get("production"),
            "lifetime_co2_saved": benefits.get("lifetimeCO2EmissionSaved"),
            "lifetime_trees": benefits.get("lifetimeEquivalentTreesPlanted"),
            "energy_this_year": energy_this_year,
            "lifetime_energy": lifetime_energy,
            "energy_by_years": years,
        }
