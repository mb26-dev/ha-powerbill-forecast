"""Common base of the Powerbill Forecast entities."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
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
