"""Binary sensors for Powerbill Forecast: warnings you can use directly in automations."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PowerbillCoordinator
from .entity import device_info


@dataclass(frozen=True, kw_only=True)
class PowerbillBinaryDescription(BinarySensorEntityDescription):
    """Describes one warning."""

    value_fn: Callable[[dict[str, Any]], bool | None]
    enabled_fn: Callable[[PowerbillCoordinator], bool]


BINARY_SENSORS: tuple[PowerbillBinaryDescription, ...] = (
    PowerbillBinaryDescription(
        key="over_budget",
        icon="mdi:cash-alert",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d["budget"]["exceeded"] if d.get("budget") else None,
        enabled_fn=lambda c: bool(c.budget),
    ),
    PowerbillBinaryDescription(
        key="top_tier",
        icon="mdi:stairs-up",
        value_fn=lambda d: d["bill"]["current_tier"] == d["bill"]["tier_count"],
        enabled_fn=lambda c: len(c.contract.tiers) > 1 and not c.contract.dynamic,
    ),
    PowerbillBinaryDescription(
        key="peak_window",
        icon="mdi:clock-alert",
        value_fn=lambda d: None if d.get("window_level") is None else d["window_level"] == 2,
        enabled_fn=lambda c: bool(c.contract.windows),
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: PowerbillCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(PowerbillBinarySensor(coordinator, entry, d) for d in BINARY_SENSORS if d.enabled_fn(coordinator))


class PowerbillBinarySensor(CoordinatorEntity[PowerbillCoordinator], BinarySensorEntity):
    """One warning."""

    _attr_has_entity_name = True
    entity_description: PowerbillBinaryDescription

    def __init__(self, coordinator: PowerbillCoordinator, entry: ConfigEntry, description: PowerbillBinaryDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = device_info(coordinator, entry)

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data) if self.coordinator.data else None
