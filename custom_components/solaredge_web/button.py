"""Button platform for SolarEdge Web."""
from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import SolarEdgeWebDailyCoordinator
from .entity import SolarEdgeWebEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up SolarEdge Web buttons."""
    daily_coordinator: SolarEdgeWebDailyCoordinator = hass.data[DOMAIN][entry.entry_id]["daily"]

    async_add_entities([
        SolarEdgeWebPVOutputUploadButton(daily_coordinator, entry.data.get("site_id", "")),
    ])


class SolarEdgeWebPVOutputUploadButton(SolarEdgeWebEntity, ButtonEntity):
    """Button to force upload history to PVOutput."""

    def __init__(self, coordinator: SolarEdgeWebDailyCoordinator, site_id: str) -> None:
        """Initialize the button."""
        description = ButtonEntityDescription(
            key="pvoutput_upload",
            translation_key="pvoutput_upload",
            name="Upload to PVOutput",
            icon="mdi:cloud-upload",
        )
        super().__init__(coordinator, description, site_id)

    async def async_press(self) -> None:
        """Handle button press — upload all missing days + today."""
        coordinator: SolarEdgeWebDailyCoordinator = self.coordinator
        _LOGGER.info("PVOutput: force upload triggered")
        await coordinator.async_pvoutput_upload_missing()
        await coordinator.async_pvoutput_upload_today()

    @property
    def available(self) -> bool:
        """Only available when PVOutput is configured."""
        return self.coordinator.pvoutput_enabled
