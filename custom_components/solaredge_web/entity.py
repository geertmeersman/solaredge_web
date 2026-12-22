"""Base SolarEdge Web entity."""
from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers.entity import DeviceInfo, EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SITE_ID, DOMAIN, NAME, VERSION

_LOGGER = logging.getLogger(__name__)


class SolarEdgeWebEntity(CoordinatorEntity):
    """Base SolarEdge Web entity."""

    _attr_attribution = "Data provided by SolarEdge monitoring portal"
    _attr_has_entity_name = True

    def __init__(self, coordinator, description: EntityDescription, site_id: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, site_id)},
            name=f"{NAME} {site_id}",
            manufacturer="SolarEdge",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
            configuration_url="https://monitoring.solaredge.com/",
        )
        self._attr_unique_id = f"{site_id}_{description.key}"
        self.last_synced = datetime.now()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self.last_synced = datetime.now()
        self.async_write_ha_state()

    @property
    def item(self) -> dict:
        """Return coordinator data."""
        return self.coordinator.data or {}
