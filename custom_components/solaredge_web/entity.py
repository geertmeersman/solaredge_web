"""Base SolarEdge Web entity."""
from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, async_get as async_get_device_registry
from homeassistant.helpers.entity import DeviceInfo, EntityDescription
from homeassistant.helpers.typing import Undefined as UNDEFINED
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, NAME, VERSION

_LOGGER = logging.getLogger(__name__)


def site_device_info(coordinator) -> DeviceInfo:
    """Return DeviceInfo for the site device."""
    details = coordinator.site_details
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.site_id)},
        name=details.get("siteName") or f"{NAME} {coordinator.site_id}",
        manufacturer="SolarEdge",
        model=details.get("accountName"),
        entry_type=DeviceEntryType.SERVICE,
        sw_version=VERSION,
        configuration_url="https://monitoring.solaredge.com/",
    )


def _lookup_device_id(hass: HomeAssistant, identifier: tuple[str, str], config_entry_id: str) -> str | None:
    """Return the HA device registry id for a given identifier."""
    registry = async_get_device_registry(hass)
    devices = registry.async_get_devices(identifiers={identifier}, config_entry_id=config_entry_id)
    return devices[0].id if devices else None


def inverter_device_info(hass: HomeAssistant, coordinator, inverter: dict) -> DeviceInfo:
    """Return DeviceInfo for a single inverter device (child of site)."""
    serial = inverter["serial"]
    site_device_id = _lookup_device_id(hass, (DOMAIN, coordinator.site_id), coordinator.config_entry.entry_id)
    return DeviceInfo(
        identifiers={(DOMAIN, f"{coordinator.site_id}_inverter_{serial}")},
        name=f"Inverter {serial}",
        manufacturer="SolarEdge",
        model=inverter["model"],
        serial_number=serial,
        via_device_id=site_device_id if site_device_id else UNDEFINED,
        via_device=(DOMAIN, coordinator.site_id) if not site_device_id else UNDEFINED,
        configuration_url="https://monitoring.solaredge.com/",
    )


def optimizer_device_info(hass: HomeAssistant, coordinator) -> DeviceInfo:
    """Return DeviceInfo for the optimizers device (child of first inverter)."""
    # Link to first inverter as parent; all optimizers are grouped under one device
    first_serial = coordinator.inverters[0]["serial"] if coordinator.inverters else coordinator.site_id
    inverter_device_id = _lookup_device_id(
        hass,
        (DOMAIN, f"{coordinator.site_id}_inverter_{first_serial}"),
        coordinator.config_entry.entry_id,
    )
    return DeviceInfo(
        identifiers={(DOMAIN, f"{coordinator.site_id}_optimizers")},
        name=f"Optimizers ({coordinator.optimizer_count}x {coordinator.optimizer_model or 'unknown'})",
        manufacturer="SolarEdge",
        model=coordinator.optimizer_model,
        via_device_id=inverter_device_id if inverter_device_id else UNDEFINED,
        via_device=(DOMAIN, f"{coordinator.site_id}_inverter_{first_serial}") if not inverter_device_id else UNDEFINED,
        configuration_url="https://monitoring.solaredge.com/",
    )


class SolarEdgeWebEntity(CoordinatorEntity):
    """Base SolarEdge Web entity."""

    _attr_attribution = "Data provided by SolarEdge monitoring portal"
    _attr_has_entity_name = True

    def __init__(self, coordinator, description: EntityDescription, device_info: DeviceInfo, unique_id_suffix: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_device_info = device_info
        self._attr_unique_id = f"{coordinator.site_id}_{unique_id_suffix}"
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
