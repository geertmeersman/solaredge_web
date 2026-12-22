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
    daily_coordinator = SolarEdgeWebDailyCoordinator(hass, entry, client)

    await live_coordinator.async_config_entry_first_refresh()
    await daily_coordinator.async_config_entry_first_refresh()

    hass.data[DOMAIN][entry.entry_id] = {
        "live": live_coordinator,
        "daily": daily_coordinator,
        "store": store,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
