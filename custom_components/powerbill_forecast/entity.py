"""Common base of the Powerbill Forecast entities."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN, VERSION
from .coordinator import PowerbillCoordinator


def device_info(coordinator: PowerbillCoordinator, entry: ConfigEntry) -> DeviceInfo:
    """All entities of one forecast belong to one service device."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="mb26-dev",
        model=coordinator.tariff_name,
        sw_version=VERSION,
        entry_type=DeviceEntryType.SERVICE,
    )


def remove_unused(hass: HomeAssistant, entry: ConfigEntry, domain: str, wanted: set[str]) -> None:
    """Functions and appliances that were removed from the options leave no dead entities behind."""
    registry = er.async_get(hass)
    for old in er.async_entries_for_config_entry(registry, entry.entry_id):
        if old.domain == domain and old.unique_id not in wanted:
            registry.async_remove(old.entity_id)
