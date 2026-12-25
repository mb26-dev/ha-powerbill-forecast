"""Diagnostics download for bug reports."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, VERSION
from .coordinator import PowerbillCoordinator


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Configuration, tariff and the current calculation - no names, addresses or keys are involved."""
    coordinator: PowerbillCoordinator = hass.data[DOMAIN][entry.entry_id]
    meter = hass.states.get(coordinator.source)
    return {
        "version": VERSION,
        "options": dict(entry.options or entry.data),
        "meter": None
        if meter is None
        else {
            "state": meter.state,
            "unit": meter.attributes.get("unit_of_measurement"),
            "state_class": meter.attributes.get("state_class"),
            "device_class": meter.attributes.get("device_class"),
        },
        "tariff": {
            "key": coordinator.contract.key,
            "basis": coordinator.contract.basis,
            "mode": coordinator.contract.mode,
            "windows": len(coordinator.contract.windows),
            "cycle_months": coordinator.contract.cycle_months,
        },
        "data": {k: v for k, v in (coordinator.data or {}).items() if k != "name"},
        "archive": coordinator.archive,
    }
