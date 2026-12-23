"""Coordinators for SolarEdge Web."""
from __future__ import annotations

from asyncio import sleep
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .client import SolarEdgeWebClient
from .const import CONF_PVOUTPUT_API_KEY, CONF_PVOUTPUT_SYSTEM_ID, CONF_SITE_ID, DAILY_SCAN_INTERVAL, DOMAIN, LIVE_SCAN_INTERVAL
from .exceptions import SolarEdgeWebException
from .store import SolarEdgeWebStore

_LOGGER = logging.getLogger(__name__)

HISTORY_BACKFILL_DAYS = 365
PVOUTPUT_MAX_BACKFILL_DAYS = 60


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

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: SolarEdgeWebClient, store: SolarEdgeWebStore) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_daily",
            update_interval=timedelta(minutes=DAILY_SCAN_INTERVAL),
        )
        self.client = client
        self.site_id = str(entry.data[CONF_SITE_ID])
        self._store = store
        self._entry = entry
        self._last_pvoutput_date: str | None = None

    @property
    def pvoutput_enabled(self) -> bool:
        """Return True if PVOutput is configured."""
        api_key = self._entry.data.get(CONF_PVOUTPUT_API_KEY) or self._entry.options.get(CONF_PVOUTPUT_API_KEY, "")
        system_id = self._entry.data.get(CONF_PVOUTPUT_SYSTEM_ID) or self._entry.options.get(CONF_PVOUTPUT_SYSTEM_ID, "")
        return bool(api_key and system_id)

    def _get_pvoutput_credentials(self) -> tuple[str, str]:
        """Return current API key and system ID from data or options."""
        api_key = self._entry.data.get(CONF_PVOUTPUT_API_KEY) or self._entry.options.get(CONF_PVOUTPUT_API_KEY, "")
        system_id = self._entry.data.get(CONF_PVOUTPUT_SYSTEM_ID) or self._entry.options.get(CONF_PVOUTPUT_SYSTEM_ID, "")
        return api_key, system_id

    async def async_load_stored_data(self) -> None:
        """Load persisted daily data from store into self.data on startup."""
        stored = self._store.get_daily_data()
        if stored:
            self.data = stored
            _LOGGER.debug("Loaded daily data from store")

    async def async_backfill_history(self) -> None:
        """Fetch historical data from API if store is empty."""
        if self._store.get_history():
            return
        _LOGGER.debug("No history in store, backfilling %d days", HISTORY_BACKFILL_DAYS)
        today = dt_util.now().date()
        all_entries = []
        chunk_end = today
        for _ in range(HISTORY_BACKFILL_DAYS // 30):
            chunk_start = chunk_end - timedelta(days=29)
            try:
                data = await self.client.async_get_energy_range(
                    self.site_id,
                    chunk_start.strftime("%Y-%m-%d"),
                    chunk_end.strftime("%Y-%m-%d"),
                )
                all_entries.extend(data.get("chart", {}).get("measurements", []))
            except SolarEdgeWebException as err:
                _LOGGER.warning("History backfill chunk failed: %s", err)
                break
            chunk_end = chunk_start - timedelta(days=1)
        for entry in all_entries:
            date = entry.get("measurementTime", "")[:10]
            value = entry.get("production")
            if date and value is not None:
                await self._store.async_update_history(date, {"energy_wh": value})
        _LOGGER.debug("Backfill complete, %d days stored", len(all_entries))

    async def async_pvoutput_upload_missing(self) -> None:
        """Compare local history with PVOutput and upload missing/different days."""
        if not self.pvoutput_enabled:
            return
        api_key, system_id = self._get_pvoutput_credentials()
        history = self._store.get_history()
        cutoff = (dt_util.now().date() - timedelta(days=PVOUTPUT_MAX_BACKFILL_DAYS)).strftime("%Y-%m-%d")
        date_to = dt_util.now().strftime("%Y-%m-%d")

        # Fetch what PVOutput already has
        try:
            pv_history = await self.client.async_get_pvoutput_history(system_id, api_key, cutoff, date_to)
            _LOGGER.debug("PVOutput: fetched %d existing days", len(pv_history))
        except SolarEdgeWebException as err:
            if "timed out" in str(err) or "unreachable" in str(err):
                _LOGGER.debug("PVOutput unavailable, will retry later: %s", err)
            else:
                _LOGGER.warning("PVOutput fetch history failed: %s", err)
            return

        # Find days that are missing or have a different value
        to_upload = []
        for date, values in history.items():
            if values.get("energy_wh") is None or date < cutoff or date >= date_to:
                continue
            local_wh = int(values["energy_wh"])
            pv_wh = pv_history.get(date)
            if pv_wh is None:
                _LOGGER.debug("PVOutput: %s missing (local=%s Wh)", date, local_wh)
                to_upload.append({"date": date, "energy_wh": values["energy_wh"]})
            elif pv_wh != local_wh:
                _LOGGER.debug("PVOutput: %s differs (local=%s Wh, pvoutput=%s Wh)", date, local_wh, pv_wh)
                to_upload.append({"date": date, "energy_wh": values["energy_wh"]})
            else:
                _LOGGER.debug("PVOutput: %s already in sync (%s Wh)", date, local_wh)
        to_upload = sorted(to_upload, key=lambda x: x["date"])

        if not to_upload:
            _LOGGER.debug("PVOutput: all days are in sync")
            return
        _LOGGER.info("PVOutput: uploading %d missing/different days", len(to_upload))
        for entry in to_upload:
            try:
                await self.client.async_post_pvoutput_day(system_id, api_key, entry["date"], entry["energy_wh"])
                await self._store.async_mark_pvoutput_uploaded(entry["date"])
                _LOGGER.info("PVOutput: uploaded %s = %s Wh", entry["date"], entry["energy_wh"])
                await sleep(62)  # stay under 60 requests/hour
            except SolarEdgeWebException as err:
                if "timed out" in str(err) or "unreachable" in str(err):
                    _LOGGER.debug("PVOutput unavailable for %s, will retry later: %s", entry["date"], err)
                else:
                    _LOGGER.warning("PVOutput upload failed for %s: %s", entry["date"], err)
                break

    async def async_pvoutput_upload_today(self) -> None:
        """Upload today's energy to PVOutput."""
        if not self.pvoutput_enabled or not self.data:
            return
        api_key, system_id = self._get_pvoutput_credentials()
        today = dt_util.now().strftime("%Y-%m-%d")
        energy_today = self.data.get("energy_today")
        if energy_today is None:
            return
        try:
            await self.client.async_post_pvoutput_day(system_id, api_key, today, energy_today)
            await self._store.async_mark_pvoutput_uploaded(today)
            _LOGGER.info("PVOutput: uploaded today %s = %s Wh", today, energy_today)
        except SolarEdgeWebException as err:
            if "timed out" in str(err) or "unreachable" in str(err):
                _LOGGER.debug("PVOutput unavailable, will retry later: %s", err)
            else:
                _LOGGER.warning("PVOutput upload today failed: %s", err)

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
        energy_today = (energy.get("summary") or {}).get("production")

        data = {
            "energy_today": energy_today,
            "lifetime_co2_saved": benefits.get("lifetimeCO2EmissionSaved"),
            "lifetime_trees": benefits.get("lifetimeEquivalentTreesPlanted"),
            "energy_this_year": energy_this_year,
            "lifetime_energy": lifetime_energy,
            "energy_by_years": years,
        }

        await self._store.async_update_daily_data(data)
        if energy_today is not None:
            await self._store.async_update_history(today, {
                "energy_wh": energy_today,
                "energy_this_year_wh": energy_this_year,
                "lifetime_energy_wh": lifetime_energy,
                "co2_saved_kg": benefits.get("lifetimeCO2EmissionSaved"),
            })

        # Auto-upload today to PVOutput once per day
        if self.pvoutput_enabled and today != self._last_pvoutput_date:
            await self.async_pvoutput_upload_today()
            self._last_pvoutput_date = today

        return data
