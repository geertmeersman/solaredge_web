"""SolarEdge Web integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import SolarEdgeWebClient
from .const import CONF_PASSWORD, CONF_USERNAME, DOMAIN, PLATFORMS
from .coordinator import SolarEdgeWebDailyCoordinator, SolarEdgeWebLiveCoordinator
from .store import SolarEdgeWebStore

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up SolarEdge Web from a config entry."""
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {}

    store = SolarEdgeWebStore(hass, entry.entry_id)
    await store.async_load()

    session = async_get_clientsession(hass)
    client = SolarEdgeWebClient(
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        session=session,
        store=store,
    )
    await client.async_load_tokens()

    live_coordinator = SolarEdgeWebLiveCoordinator(hass, entry, client)
    daily_coordinator = SolarEdgeWebDailyCoordinator(hass, entry, client, store)

    hass.data[DOMAIN][entry.entry_id] = {
        "live": live_coordinator,
        "daily": daily_coordinator,
        "store": store,
    }

    # Load stored data first so sensors have values immediately on startup
    await daily_coordinator.async_load_stored_data()
    await daily_coordinator.async_backfill_history()
    await live_coordinator.async_fetch_site_info()
    entry.async_create_background_task(
        hass,
        daily_coordinator.async_pvoutput_upload_missing(),
        name=f"{DOMAIN}_pvoutput_upload",
    )

    if daily_coordinator.data:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        hass.async_create_task(live_coordinator.async_config_entry_first_refresh())
        hass.async_create_task(daily_coordinator.async_request_refresh())
    else:
        await live_coordinator.async_config_entry_first_refresh()
        await daily_coordinator.async_config_entry_first_refresh()
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_update_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update by reloading the entry."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove a config entry and clean up stored data."""
    store = SolarEdgeWebStore(hass, entry.entry_id)
    await store.async_remove()
