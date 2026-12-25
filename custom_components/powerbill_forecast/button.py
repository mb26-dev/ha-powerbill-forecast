"""Button to close the billing cycle when the meter reader has been."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import PowerbillCoordinator
from .entity import device_info


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PowerbillCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MeterReadButton(coordinator, entry)])


class MeterReadButton(ButtonEntity):
    """Press when the utility has read the meter: the bill is closed right now."""

    _attr_has_entity_name = True
    _attr_translation_key = "meter_read"
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator: PowerbillCoordinator, entry: ConfigEntry) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{entry.entry_id}_meter_read"
        self._attr_device_info = device_info(coordinator, entry)

    async def async_press(self) -> None:
        try:
            await self._coordinator.async_meter_reading()
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
