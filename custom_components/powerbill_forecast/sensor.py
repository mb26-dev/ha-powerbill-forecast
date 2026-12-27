"""Sensors for Powerbill Forecast."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfMass, UnitOfPower, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import PowerbillCoordinator
from .entity import device_info, remove_unused

MONEY = "money"  # placeholder unit, replaced by the configured currency
PRICE = "price"  # currency per kWh


@dataclass(frozen=True, kw_only=True)
class PowerbillSensorDescription(SensorEntityDescription):
    """Describes one Powerbill sensor."""

    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    enabled_fn: Callable[[PowerbillCoordinator], bool] | None = None  # only with the matching option


def _bill_attrs(key: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def attrs(d: dict[str, Any]) -> dict[str, Any]:
        b = d[key]
        return {
            "kwh": b["kwh"],
            "energy": b["energy"],
            "ft": b["ft"],
            "service_fee": b["service_fee"],
            "vat": b["vat"],
            "tier": b["current_tier"],
            "tariff": d["tariff"],
        }

    return attrs


SENSORS: tuple[PowerbillSensorDescription, ...] = (
    PowerbillSensorDescription(
        key="forecast_bill",
        icon="mdi:crystal-ball",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: d["forecast_bill"]["total"],
        attrs_fn=_bill_attrs("forecast_bill"),
    ),
    PowerbillSensorDescription(
        key="current_bill",
        icon="mdi:receipt-text",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda d: d["bill"]["total"],
        attrs_fn=_bill_attrs("bill"),
    ),
    PowerbillSensorDescription(
        key="previous_bill",
        icon="mdi:receipt-text-clock",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: d["previous_total"],
        attrs_fn=lambda d: {
            "kwh": d["previous_kwh"],
            "cycle_start": (d.get("previous") or {}).get("cycle_start"),
            "cycle_end": (d.get("previous") or {}).get("cycle_end"),
            "ft": (d.get("previous") or {}).get("ft"),
            "closed_at": (d.get("previous") or {}).get("closed_at"),
            "reading": (d.get("previous") or {}).get("reading"),
            "ha_kwh": (d.get("previous") or {}).get("ha_kwh"),
            "utility_kwh": (d.get("previous") or {}).get("utility_kwh"),
            "energy": ((d.get("previous") or {}).get("bill") or {}).get("energy"),
            "vat": ((d.get("previous") or {}).get("bill") or {}).get("vat"),
        },
    ),
    PowerbillSensorDescription(
        key="ft",
        icon="mdi:gas-station",
        native_unit_of_measurement=PRICE,
        suggested_display_precision=4,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["ft"],
        attrs_fn=lambda d: {k: v for k, v in d["ft_info"].items() if k != "value"},
    ),
    PowerbillSensorDescription(
        key="cycle_energy",
        icon="mdi:lightning-bolt",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda d: d["kwh"],
    ),
    PowerbillSensorDescription(
        key="forecast_energy",
        icon="mdi:lightning-bolt-outline",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda d: d["forecast"]["kwh"],
        attrs_fn=lambda d: {"daily_rate": d["forecast"]["daily_rate"], "recent_daily": d["recent_daily"]},
    ),
    PowerbillSensorDescription(
        key="current_tier",
        icon="mdi:stairs-up",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["bill"]["current_tier"],
        attrs_fn=lambda d: {
            "tier_count": d["bill"]["tier_count"],
            "rate": d["tiers"][d["bill"]["current_tier"] - 1]["rate"],
            "forecast_tier": d["forecast_bill"]["current_tier"],
        },
    ),
    PowerbillSensorDescription(
        key="kwh_to_next_tier",
        icon="mdi:stairs-box",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value_fn=lambda d: d["bill"]["kwh_to_next_tier"],
        attrs_fn=lambda d: {"days_to_next_tier": d["days_to_next_tier"], "next_rate": d["bill"]["next_rate"]},
    ),
    PowerbillSensorDescription(
        key="marginal_price",
        icon="mdi:cash-plus",
        native_unit_of_measurement=PRICE,
        suggested_display_precision=4,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["bill"]["marginal_price"],
        attrs_fn=lambda d: {"next_tier_price": d["bill"]["next_marginal_price"], "includes": "rate + Ft + VAT"},
    ),
    PowerbillSensorDescription(
        key="average_price",
        icon="mdi:cash-multiple",
        native_unit_of_measurement=PRICE,
        suggested_display_precision=4,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["bill"]["average_price"],
    ),
    PowerbillSensorDescription(
        key="days_remaining",
        icon="mdi:calendar-clock",
        native_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=1,
        value_fn=lambda d: d["forecast"]["days_remaining"],
        attrs_fn=lambda d: {"cycle_start": d["cycle_start"], "cycle_end": d["cycle_end"]},
    ),
    PowerbillSensorDescription(
        key="last_year_bill",
        icon="mdi:calendar-sync",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: (d.get("last_year") or {}).get("total"),
        attrs_fn=lambda d: d.get("last_year") or {},
    ),
    PowerbillSensorDescription(
        key="budget_used",
        icon="mdi:piggy-bank",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: (d.get("budget") or {}).get("used_percent"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("budget") or {}).items() if k != "used_percent"},
        enabled_fn=lambda c: bool(c.budget),
    ),
    PowerbillSensorDescription(
        key="advance_balance",
        icon="mdi:scale-balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: (d.get("advance") or {}).get("balance"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("advance") or {}).items() if k != "balance"},
        enabled_fn=lambda c: bool(c.advance),
    ),
    PowerbillSensorDescription(
        key="price_window",
        icon="mdi:clock-time-four",
        value_fn=lambda d: d.get("window") or "standard",
        attrs_fn=lambda d: {"level": d.get("window_level"), "today": d.get("plan")},
        enabled_fn=lambda c: bool(c.contract.windows),
    ),
    PowerbillSensorDescription(
        key="peak_demand",
        icon="mdi:chart-bell-curve",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        suggested_display_precision=2,
        value_fn=lambda d: d["bill"]["peak_kw"],
        attrs_fn=lambda d: {"cost": d["bill"]["demand"]},
        enabled_fn=lambda c: bool(c.contract.demand_rate),
    ),
    PowerbillSensorDescription(
        key="solar_credit",
        icon="mdi:solar-power",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: (d.get("solar") or {}).get("credit"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("solar") or {}).items() if k != "credit"},
        enabled_fn=lambda c: bool(c.export_entity),
    ),
    PowerbillSensorDescription(
        key="co2",
        icon="mdi:molecule-co2",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        suggested_display_precision=1,
        value_fn=lambda d: (d.get("co2") or {}).get("kg"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("co2") or {}).items() if k != "kg"},
        enabled_fn=lambda c: c.has_co2,
    ),
    PowerbillSensorDescription(
        key="tariff_saving",
        icon="mdi:swap-horizontal-bold",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: (d.get("tariff_check") or {}).get("saving"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("tariff_check") or {}).items() if k != "saving"},
        enabled_fn=lambda c: bool(c.alternatives),
    ),
    PowerbillSensorDescription(
        key="saving_tip",
        icon="mdi:lightbulb-on-outline",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: (d.get("tip") or {}).get("saving"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("tip") or {}).items() if k != "saving"},
    ),
    PowerbillSensorDescription(
        key="solar_saving",
        icon="mdi:solar-power-variant",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        value_fn=lambda d: (d.get("solar_check") or {}).get("saving"),
        attrs_fn=lambda d: {k: v for k, v in (d.get("solar_check") or {}).items() if k != "saving"},
        enabled_fn=lambda c: c.solar_plan is not None,
    ),
    PowerbillSensorDescription(
        key="base_load",
        icon="mdi:power-sleep",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=0,
        value_fn=lambda d: (d.get("unusual") or {}).get("base_watt"),
        attrs_fn=lambda d: {"usual": ((d.get("unusual") or {}).get("base") or {}).get("usual")},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PowerbillCoordinator = hass.data[DOMAIN][entry.entry_id]
    sensors: list[PowerbillSensor] = [
        PowerbillSensor(coordinator, entry, desc) for desc in SENSORS if desc.enabled_fn is None or desc.enabled_fn(coordinator)
    ]
    sensors += [ApplianceSensor(coordinator, entry, entity_id) for entity_id in coordinator.all_appliances]
    remove_unused(hass, entry, "sensor", {s.unique_id for s in sensors})
    async_add_entities(sensors)


class PowerbillSensor(CoordinatorEntity[PowerbillCoordinator], SensorEntity):
    """One value of the bill forecast."""

    _attr_has_entity_name = True
    # the card payload changes constantly and would bloat the database
    _unrecorded_attributes = frozenset({"card_data", "today", "rows"})

    def __init__(
        self, coordinator: PowerbillCoordinator, entry: ConfigEntry, description: PowerbillSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_translation_key = description.key
        self._attr_device_info = device_info(coordinator, entry)
        unit = description.native_unit_of_measurement
        if unit == MONEY:
            self._attr_native_unit_of_measurement = coordinator.currency or None
            self._attr_suggested_display_precision = coordinator.contract.decimals
        elif unit == PRICE:
            self._attr_native_unit_of_measurement = f"{coordinator.currency}/kWh" if coordinator.currency else "/kWh"

    @property
    def last_reset(self) -> datetime | None:
        """The totals start again with every billing cycle."""
        if self.entity_description.state_class is not SensorStateClass.TOTAL or not self.coordinator.data:
            return None
        return dt_util.parse_datetime(self.coordinator.data["cycle_start"])

    @property
    def native_value(self) -> Any:
        if not self.coordinator.data:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if not data:
            return None
        attrs = self.entity_description.attrs_fn(data) if self.entity_description.attrs_fn else {}
        if self.entity_description.key == "forecast_bill":
            attrs["card_data"] = data
        return attrs


def _appliance(entity_id: str) -> PowerbillSensorDescription:
    def row(d: dict[str, Any]) -> dict[str, Any]:
        return next((r for r in d.get("appliances") or [] if r["entity"] == entity_id), {})

    return PowerbillSensorDescription(
        key=f"appliance_{entity_id}",
        translation_key="appliance_cost",
        icon="mdi:power-plug",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=MONEY,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda d: row(d).get("cost"),
        attrs_fn=lambda d: {k: v for k, v in row(d).items() if k in ("kwh", "percent", "forecast", "estimated")},
    )


class ApplianceSensor(PowerbillSensor):
    """What one appliance has cost in this billing cycle."""

    def __init__(self, coordinator: PowerbillCoordinator, entry: ConfigEntry, entity_id: str) -> None:
        super().__init__(coordinator, entry, _appliance(entity_id))
        self._attr_translation_key = "appliance_cost"
        self._attr_translation_placeholders = {"appliance": coordinator.appliance_name(entity_id)}
