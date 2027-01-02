"""Coordinators for SolarEdge Web."""
from __future__ import annotations

from asyncio import Lock, sleep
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
from .exceptions import SolarEdgeWebAuthException, SolarEdgeWebException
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
        self.config_entry = entry
        self.site_details: dict = {}
        self.user_info: dict = {}
        self.inverters: list[dict] = []  # [{"serial": ..., "model": ...}]
        self.optimizer_count: int = 0
        self.optimizer_model: str | None = None

    async def async_fetch_site_info(self) -> None:
        """Fetch and cache site details, user info and equipment info."""
        try:
            details, user, equipment = (
                await self.client.async_get_site_details(self.site_id),
                await self.client.async_get_user_info(),
                await self.client.async_get_equipment(self.site_id),
            )
        except (SolarEdgeWebAuthException, SolarEdgeWebException) as err:
            _LOGGER.warning("Could not fetch site info: %s", err)
            return
        self.site_details = details
        self.user_info = user
        inverter_details = (equipment.get("inverters") or {}).get("details") or []
        self.inverters = [
            {"serial": serial, "model": inv.get("modelName")}
            for inv in inverter_details
            for serial in (inv.get("serialNumbers") or [])
            if serial
        ]
        optimizers = equipment.get("optimizers") or {}
        self.optimizer_count = optimizers.get("totalCount", 0)
        self.optimizer_model = (
            optimizers.get("details", [{}])[0].get("modelName")
            if optimizers.get("details")
            else None
        )
        _LOGGER.debug(
            "[site_info] site=*** inverters=%s optimizers=%dx%s",
            self.inverters, self.optimizer_count, self.optimizer_model,
        )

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
        except SolarEdgeWebAuthException as err:
            raise ConfigEntryAuthFailed(f"SolarEdge authentication failed: {err}") from err
        except SolarEdgeWebException as err:
            raise UpdateFailed(f"SolarEdge live update failed: {err}") from err

        return {
            "current_power": live.get("currentAcPower", 0.0),
            "max_ac_power": live.get("maxAcPower"),
            "is_producing": flow.get("solarProduction", {}).get("isProducing", False),
            "is_communicating": flow.get("isCommunicating", False),
            "last_update_time": flow.get("lastUpdateTime"),
            "connectivity": comm.get("connectivityStatus"),
            "site_status": self.site_details.get("status"),
            "site_attributes": {
                "site_id": self.site_id,
                "site_name": self.site_details.get("siteName"),
                "address": self.site_details.get("address"),
                "city": self.site_details.get("city"),
                "country": self.site_details.get("country"),
                "installation_date": self.site_details.get("installationDate"),
                "peak_power_kw": self.site_details.get("peakPower"),
                "account_name": self.site_details.get("accountName"),
                "timezone": self.site_details.get("timezone") if "timezone" in self.site_details else None,
                "latitude": self.site_details.get("latitude"),
                "longitude": self.site_details.get("longitude"),
                "inverter_count": len(self.inverters),
                "optimizer_count": self.optimizer_count,
            },
            "user_name": (
                f"{self.user_info.get('firstName', '')} {self.user_info.get('lastName', '')}".strip()
                or None
            ),
            "user_attributes": {
                "user_id": self.user_info.get("userId"),
                "locale": self.user_info.get("locale"),
                "country": self.user_info.get("country"),
                "city": self.user_info.get("city"),
                "zip_code": self.user_info.get("zipCode"),
                "units": self.user_info.get("internationalSystemUnits"),
            },
            "optimizer_count": self.optimizer_count,
            "optimizer_attributes": {
                "model": self.optimizer_model,
                "count": self.optimizer_count,
                "inverters": [inv["serial"] for inv in self.inverters],
            },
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
        self._pvoutput_lock = Lock()

    def _get_pvoutput_credentials(self) -> tuple[str, str]:
        """Return current API key and system ID, preferring options over data."""
        api_key = (
            self._entry.options[CONF_PVOUTPUT_API_KEY]
            if CONF_PVOUTPUT_API_KEY in self._entry.options
            else self._entry.data.get(CONF_PVOUTPUT_API_KEY, "")
        )
        system_id = (
            self._entry.options[CONF_PVOUTPUT_SYSTEM_ID]
            if CONF_PVOUTPUT_SYSTEM_ID in self._entry.options
            else self._entry.data.get(CONF_PVOUTPUT_SYSTEM_ID, "")
        )
        return api_key, system_id

    @property
    def pvoutput_enabled(self) -> bool:
        """Return True if PVOutput is configured."""
        api_key, system_id = self._get_pvoutput_credentials()
        return bool(api_key and system_id)

    async def async_load_stored_data(self) -> None:
        """Load persisted daily data from store into self.data on startup."""
        stored = self._store.get_daily_data()
        if stored:
            self.data = stored
            _LOGGER.debug("Loaded daily data from store")
        await self._async_sync_pvoutput_uploaded_from_history()

    async def _async_sync_pvoutput_uploaded_from_history(self) -> None:
        """Mark days older than the backfill window as uploaded to avoid re-uploading on every restart."""
        if not self.pvoutput_enabled:
            return
        history = self._store.get_history()
        uploaded = self._store.get_pvoutput_uploaded()
        cutoff = (dt_util.now().date() - timedelta(days=PVOUTPUT_MAX_BACKFILL_DAYS)).strftime("%Y-%m-%d")
        to_mark = {
            date: int(vals["energy_wh"])
            for date, vals in history.items()
            if vals.get("energy_wh") is not None
            and date < cutoff
            and uploaded.get(date) != int(vals["energy_wh"])
        }
        if to_mark:
            _LOGGER.debug("PVOutput: marking %d old days as uploaded (outside backfill window)", len(to_mark))
            for date, wh in to_mark.items():
                await self._store.async_mark_pvoutput_uploaded(date, wh)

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
            except SolarEdgeWebAuthException as err:
                raise ConfigEntryAuthFailed(f"SolarEdge authentication failed during backfill: {err}") from err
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

    async def _async_pvoutput_sync_today(self, day: str, energy_wh: float) -> None:
        """Push today's total whenever it differs from what PVOutput last got."""
        value = int(energy_wh)
        if self._store.get_pvoutput_uploaded().get(day) == value:
            return
        api_key, system_id = self._get_pvoutput_credentials()
        try:
            await self.client.async_post_pvoutput_day(system_id, api_key, day, value)
        except SolarEdgeWebException as err:
            _LOGGER.debug("PVOutput today upload failed, retry next poll: %s", err)
            return
        await self._store.async_mark_pvoutput_uploaded(day, value)
        _LOGGER.info("PVOutput: uploaded today %s = %s Wh", day, value)

    async def async_pvoutput_upload_today(self) -> None:
        """Force upload today's energy production to PVOutput."""
        if not self.pvoutput_enabled:
            return
        today = dt_util.now().strftime("%Y-%m-%d")
        energy_today = (self.data or {}).get("energy_today")
        if energy_today is None:
            energy_today = self._store.get_history().get(today, {}).get("energy_wh")
        if energy_today is None:
            _LOGGER.debug("PVOutput: no energy data available for today (%s)", today)
            return
        value = int(energy_today)
        api_key, system_id = self._get_pvoutput_credentials()
        try:
            await self.client.async_post_pvoutput_day(system_id, api_key, today, value)
        except SolarEdgeWebException as err:
            _LOGGER.warning("PVOutput force upload for today failed: %s", err)
            return
        await self._store.async_mark_pvoutput_uploaded(today, value)
        _LOGGER.info("PVOutput: force uploaded today %s = %s Wh", today, value)

    async def async_pvoutput_upload_missing(self) -> None:
        """Upload past days whose stored value differs from what PVOutput has."""
        if not self.pvoutput_enabled or self._pvoutput_lock.locked():
            return
        async with self._pvoutput_lock:
            api_key, system_id = self._get_pvoutput_credentials()
            uploaded = self._store.get_pvoutput_uploaded()
            history = self._store.get_history()
            cutoff = (dt_util.now().date() - timedelta(days=PVOUTPUT_MAX_BACKFILL_DAYS)).strftime("%Y-%m-%d")
            today = dt_util.now().strftime("%Y-%m-%d")
            missing = sorted([
                {"date": date, "energy_wh": int(values["energy_wh"])}
                for date, values in history.items()
                if values.get("energy_wh") is not None
                and cutoff <= date < today
                and uploaded.get(date) != int(values["energy_wh"])
            ], key=lambda x: x["date"])
            if not missing:
                _LOGGER.debug("PVOutput: no missing days to upload")
                return
            _LOGGER.info("PVOutput: uploading %d days", len(missing))
            for entry in missing:
                try:
                    await self.client.async_post_pvoutput_day(system_id, api_key, entry["date"], entry["energy_wh"])
                except SolarEdgeWebException as err:
                    _LOGGER.debug("PVOutput upload failed for %s, retry later: %s", entry["date"], err)
                    return
                await self._store.async_mark_pvoutput_uploaded(entry["date"], entry["energy_wh"])
                _LOGGER.info("PVOutput: uploaded %s = %s Wh", entry["date"], entry["energy_wh"])
                await sleep(62)  # stay under 60 requests/hour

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
        except SolarEdgeWebAuthException as err:
            raise ConfigEntryAuthFailed(f"SolarEdge authentication failed: {err}") from err
        except SolarEdgeWebException as err:
            raise UpdateFailed(f"SolarEdge daily update failed: {err}") from err

        current_year = dt_util.now().year
        years = yearly.get("energyByYears", [])
        energy_this_year = next(
            (e["value"] for e in years if e["year"] == current_year), None
        )
        lifetime_energy = (lifetime.get("summary") or {}).get("production")
        energy_today = (energy.get("summary") or {}).get("production")

        _LOGGER.debug("[daily] today=%s energy=%s year=%s lifetime=%s", today, energy_today, energy_this_year, lifetime_energy)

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
            if self.pvoutput_enabled:
                await self._async_pvoutput_sync_today(today, energy_today)

        # Upload missing past days in the background on every coordinator update
        if self.pvoutput_enabled:
            self._entry.async_create_background_task(
                self.hass,
                self.async_pvoutput_upload_missing(),
                name=f"{DOMAIN}_pvoutput_upload",
            )

        return data
