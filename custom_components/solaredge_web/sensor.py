"""Sensors for SolarEdge Web."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfMass, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_SITE_ID, DOMAIN
from .coordinator import SolarEdgeWebDailyCoordinator, SolarEdgeWebLiveCoordinator
from .entity import SolarEdgeWebEntity
from .store import SolarEdgeWebStore

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class SolarEdgeWebSensorDescription(SensorEntityDescription):
    """SolarEdge Web sensor description."""

    value_fn: Callable[[dict[str, Any]], Any]
    attributes_fn: Callable[[dict[str, Any]], dict] | None = None
    coordinator_key: str = "live"


LIVE_SENSORS: tuple[SolarEdgeWebSensorDescription, ...] = (
    SolarEdgeWebSensorDescription(
        key="current_power",
        translation_key="current_power",
        name="Current Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-power",
        value_fn=lambda d: d.get("current_power"),
        attributes_fn=lambda d: {
            "last_update_time": d.get("last_update_time"),
            "is_producing": d.get("is_producing"),
        },
        coordinator_key="live",
    ),
    SolarEdgeWebSensorDescription(
        key="max_ac_power",
        translation_key="max_ac_power",
        name="Max AC Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-power-variant",
        value_fn=lambda d: d.get("max_ac_power"),
        coordinator_key="live",
    ),
    SolarEdgeWebSensorDescription(
        key="connectivity",
        translation_key="connectivity",
        name="Connectivity",
        icon="mdi:lan-connect",
        value_fn=lambda d: d.get("connectivity"),
        coordinator_key="live",
    ),
)

DAILY_SENSORS: tuple[SolarEdgeWebSensorDescription, ...] = (
    SolarEdgeWebSensorDescription(
        key="energy_today",
        translation_key="energy_today",
        name="Energy Today",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power-variant",
        value_fn=lambda d: d.get("energy_today"),
        coordinator_key="daily",
    ),
    SolarEdgeWebSensorDescription(
        key="energy_this_year",
        translation_key="energy_this_year",
        name="Energy This Year",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:chart-line",
        value_fn=lambda d: d.get("energy_this_year"),
        attributes_fn=lambda d: {"energy_by_years": d.get("energy_by_years", [])},
        coordinator_key="daily",
    ),
    SolarEdgeWebSensorDescription(
        key="lifetime_energy",
        translation_key="lifetime_energy",
        name="Lifetime Energy",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power",
        value_fn=lambda d: d.get("lifetime_energy"),
        coordinator_key="daily",
    ),
    SolarEdgeWebSensorDescription(
        key="lifetime_co2_saved",
        translation_key="lifetime_co2_saved",
        name="Lifetime CO2 Saved",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:molecule-co2",
        value_fn=lambda d: d.get("lifetime_co2_saved"),
        coordinator_key="daily",
    ),
    SolarEdgeWebSensorDescription(
        key="lifetime_trees",
        translation_key="lifetime_trees",
        name="Lifetime Trees Planted",
        icon="mdi:tree",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda d: d.get("lifetime_trees"),
        coordinator_key="daily",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up SolarEdge Web sensors."""
    site_id = str(entry.data[CONF_SITE_ID])
    live_coordinator: SolarEdgeWebLiveCoordinator = hass.data[DOMAIN][entry.entry_id]["live"]
    daily_coordinator: SolarEdgeWebDailyCoordinator = hass.data[DOMAIN][entry.entry_id]["daily"]
    store: SolarEdgeWebStore = hass.data[DOMAIN][entry.entry_id]["store"]

    entities: list[SensorEntity] = [
        SolarEdgeWebSensor(live_coordinator, desc, site_id)
        for desc in LIVE_SENSORS
    ] + [
        SolarEdgeWebSensor(daily_coordinator, desc, site_id)
        for desc in DAILY_SENSORS
    ] + [
        SolarEdgeWebHistorySensor(daily_coordinator, store, site_id),
    ]
    async_add_entities(entities)


class SolarEdgeWebSensor(SolarEdgeWebEntity, SensorEntity):
    """SolarEdge Web sensor entity."""

    entity_description: SolarEdgeWebSensorDescription

    def __init__(self, coordinator, description: SolarEdgeWebSensorDescription, site_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description, site_id)

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.item)

    @property
    def extra_state_attributes(self) -> dict:
        """Return extra state attributes."""
        if self.entity_description.attributes_fn:
            return self.entity_description.attributes_fn(self.item) or {}
        return {}


class SolarEdgeWebHistorySensor(SolarEdgeWebEntity, SensorEntity):
    """Sensor exposing daily energy history from the store."""

    _unrecorded_attributes = frozenset({"history"})

    def __init__(self, coordinator: SolarEdgeWebDailyCoordinator, store: SolarEdgeWebStore, site_id: str) -> None:
        """Initialize the history sensor."""
        description = SolarEdgeWebSensorDescription(
            key="energy_history",
            translation_key="energy_history",
            name="Energy History",
            icon="mdi:history",
            native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            value_fn=lambda d: d.get("energy_today"),
            coordinator_key="daily",
        )
        super().__init__(coordinator, description, site_id)
        self._store = store

    @property
    def native_value(self) -> Any:
        """Return today's energy as state."""
        return self.item.get("energy_today")

    @property
    def extra_state_attributes(self) -> dict:
        """Return full daily history as attributes."""
        history = self._store.get_history()
        return {
            "history": dict(sorted(history.items(), reverse=True)),
            "days_recorded": len(history),
            "last_synced": self.last_synced,
        }
