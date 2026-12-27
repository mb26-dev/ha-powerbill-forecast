"""Powerbill Forecast - tiered tariff energy costs and bill forecast for Home Assistant."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import (
    CARD_FILE,
    CONF_FT_SOURCE,
    DOMAIN,
    FT_SOURCE_PEA,
    SERVICE_APPLIANCE,
    SERVICE_BUILD_REPORT,
    SERVICE_CALCULATE,
    SERVICE_COMPARE,
    SERVICE_EXPORT,
    SERVICE_METER_READING,
    SERVICE_SOLAR,
    URL_FRONTEND,
    VERSION,
)
from .contract import Contract
from .coordinator import PowerbillCoordinator
from .ft import PeaFtProvider
from .report import build_report
from .tariff import PRESETS

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

REPORT_SCHEMA = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Optional("cycle", default="previous"): vol.In(["previous", "current"]),
        vol.Optional("language"): cv.string,
    }
)

READING_SCHEMA = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Optional("reading_time"): cv.datetime,
        vol.Optional("consumption"): vol.All(vol.Coerce(float), vol.Range(min=0)),
    }
)

CALCULATE_SCHEMA = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("consumption"): vol.All(vol.Coerce(float), vol.Range(min=0, max=10000000)),
        vol.Optional("export"): vol.All(vol.Coerce(float), vol.Range(min=0, max=10000000)),
        vol.Optional("tariff"): vol.In(list(PRESETS)),
    }
)

COMPARE_SCHEMA = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Optional("cycle", default="previous"): vol.In(["previous", "current"]),
        vol.Optional("tariffs"): vol.All(cv.ensure_list, [vol.In([k for k in PRESETS if k != "custom"])]),
        vol.Optional("custom"): vol.All(cv.ensure_list, vol.Length(max=20), [dict]),
    }
)

APPLIANCE_SCHEMA = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("power"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1000000)),
        vol.Required("duration"): vol.All(vol.Coerce(float), vol.Range(min=1, max=1440)),
    }
)

EXPORT_SCHEMA = vol.Schema({vol.Optional("config_entry_id"): cv.string})

SOLAR_SCHEMA = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("kwp"): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=1000)),
        vol.Required("yield_per_kwp"): vol.All(vol.Coerce(float), vol.Range(min=300, max=2500)),
        vol.Optional("battery", default=0): vol.All(vol.Coerce(float), vol.Range(min=0, max=10000)),
        vol.Optional("price", default=0): vol.All(vol.Coerce(float), vol.Range(min=0)),
        vol.Optional("feed_in"): vol.All(vol.Coerce(float), vol.Range(min=-100000, max=100000)),
    }
)

FT_KEY = "pea_ft"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard card and register the report action once."""
    hass.data.setdefault(DOMAIN, {})
    frontend_dir = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths([StaticPathConfig(URL_FRONTEND, str(frontend_dir), False)])
    add_extra_js_url(hass, f"{URL_FRONTEND}/{CARD_FILE}?v={VERSION}")

    def _coordinator(call: ServiceCall) -> PowerbillCoordinator:
        entries = [
            e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED
        ]
        wanted = call.data.get("config_entry_id")
        if wanted:
            entries = [e for e in entries if e.entry_id == wanted]
        if not entries:
            raise ServiceValidationError("No loaded Powerbill Forecast found for this request")
        return hass.data[DOMAIN][entries[0].entry_id]

    async def _meter_reading(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        when = call.data.get("reading_time")
        if when is not None and when.tzinfo is None:
            when = dt_util.as_local(when.replace(tzinfo=dt_util.get_default_time_zone()))
        try:
            snap = await coordinator.async_meter_reading(when, call.data.get("consumption"))
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        return {
            "cycle_start": snap["cycle_start"],
            "cycle_end": snap["cycle_end"],
            "kwh": snap["kwh"],
            "ha_kwh": snap["ha_kwh"],
            "total": snap["bill"]["total"],
        }

    async def _build_report(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        if not coordinator.data:
            raise ServiceValidationError("Powerbill Forecast has no data yet")
        language = call.data.get("language") or hass.config.language
        report = build_report(coordinator.data, call.data["cycle"], VERSION, language)
        if report is None:
            raise ServiceValidationError("There is no finished billing cycle yet - try cycle: current")
        return report

    def _data(coordinator: PowerbillCoordinator) -> dict[str, Any]:
        if not coordinator.data:
            raise ServiceValidationError("Powerbill Forecast has no data yet")
        return coordinator.data

    async def _calculate(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        _data(coordinator)
        contract = coordinator.contract
        if call.data.get("tariff") and call.data["tariff"] != contract.key:
            contract = Contract.from_options({"tariff": call.data["tariff"]}, coordinator.currency)
        bill = await coordinator.simulate(contract, "current", call.data["consumption"], call.data.get("export"))
        return {"tariff": contract.name, "currency": contract.currency, **bill}

    async def _compare(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        _data(coordinator)
        cycle = call.data["cycle"]
        contracts = [coordinator.contract]
        keys = call.data.get("tariffs") or [
            k for k, p in PRESETS.items() if k != "custom" and p.currency == coordinator.currency
        ]
        months = {"cycle_months": coordinator.months}
        contracts += [
            Contract.from_options({**months, "tariff": k}) for k in keys if k != coordinator.contract.key
        ]
        for number, options in enumerate(call.data.get("custom") or [], start=1):
            name = str(options.get("name") or f"Custom {number}")[:80]
            try:
                contracts.append(
                    Contract.from_options({**months, **options, "tariff": "custom", "tariff_name": name, "price_entity": None}, coordinator.currency)
                )
            except (ValueError, TypeError) as err:
                raise ServiceValidationError(f"{name}: the tariff could not be read ({err})") from err
        rows = []
        try:
            for contract in contracts:
                bill = await coordinator.simulate(contract, cycle)
                rows.append(
                    {
                        "tariff": contract.name,
                        "key": contract.key,
                        "current": contract is coordinator.contract,
                        "currency": contract.currency,
                        "total": bill["total"],
                        "average_price": bill["average_price"],
                        "available": contract.available_for(bill["kwh"], coordinator.months),
                    }
                )
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        own = rows[0]
        for row in rows:
            same = row["currency"] == own["currency"]
            row["difference"] = round(row["total"] - own["total"], 2) if same else None
        # tariffs you cannot get for this consumption come last and are never the cheapest
        rows.sort(key=lambda r: (not r["available"], r["currency"] != own["currency"], r["total"]))
        return {"cycle": cycle, "tariffs": rows, "cheapest": rows[0]["tariff"] if rows[0]["available"] else None}

    async def _appliance(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        data = _data(coordinator)
        minutes = call.data["duration"]
        kwh = call.data["power"] / 1000 * minutes / 60
        price = data["bill"]["marginal_price"]
        result: dict[str, Any] = {
            "kwh": round(kwh, 3),
            "cost_now": round(kwh * price, 4),
            "price_per_kwh": price,
            "currency": coordinator.currency,
        }
        contract = coordinator.contract
        if contract.windows:
            now = dt_util.now()
            rate = data["bill"]["tiers"][data["bill"]["current_tier"] - 1]["rate"]
            taxes = contract.tax_factor(coordinator.expected.end, coordinator.expected.kwh)
            ft = 0.0 if contract.relieved(coordinator.expected.kwh) else data["ft"]
            start, best = contract.cheapest_start(now, minutes, rate)
            result["cost_now"] = round(kwh * (contract.run_price(now, minutes, rate) + ft) * taxes, 4)
            result["cheapest_start"] = start.isoformat()
            result["cost_cheapest"] = round(kwh * (best + ft) * taxes, 4)
        return result

    async def _export(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        rows = coordinator.archive
        buffer = io.StringIO()
        columns = ["cycle_start", "cycle_end", "kwh", "total", "currency", "tariff", "ft", "average_price", "export_kwh", "co2_kg", "reading"]
        writer = csv.DictWriter(buffer, columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return {"bills": rows, "csv": buffer.getvalue()}

    async def _solar(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        _data(coordinator)
        plan = {k: call.data[k] for k in ("kwp", "yield_per_kwp", "battery", "price")}
        plan["feed_in"] = call.data.get("feed_in", (coordinator.solar_plan or {}).get("feed_in", coordinator.contract.feed_in))
        result = await coordinator.solar_check(plan)
        if result is None:
            raise ServiceValidationError("The solar check needs at least one finished billing cycle with hourly statistics")
        return {"currency": coordinator.currency, **result}

    for name, handler, schema in (
        (SERVICE_CALCULATE, _calculate, CALCULATE_SCHEMA),
        (SERVICE_COMPARE, _compare, COMPARE_SCHEMA),
        (SERVICE_APPLIANCE, _appliance, APPLIANCE_SCHEMA),
        (SERVICE_EXPORT, _export, EXPORT_SCHEMA),
        (SERVICE_SOLAR, _solar, SOLAR_SCHEMA),
    ):
        hass.services.async_register(DOMAIN, name, handler, schema=schema, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(
        DOMAIN, SERVICE_BUILD_REPORT, _build_report, schema=REPORT_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_METER_READING, _meter_reading, schema=READING_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    return True


async def _ft_provider(hass: HomeAssistant) -> PeaFtProvider:
    provider: PeaFtProvider | None = hass.data[DOMAIN].get(FT_KEY)
    if provider is None:
        provider = PeaFtProvider(hass)
        hass.data[DOMAIN][FT_KEY] = provider
        await provider.async_start()
    provider.users += 1
    return provider


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one bill forecast."""
    opts = dict(entry.options) if entry.options else dict(entry.data)
    provider = await _ft_provider(hass) if opts.get(CONF_FT_SOURCE) == FT_SOURCE_PEA else None
    coordinator = PowerbillCoordinator(hass, entry, provider)
    await coordinator.async_setup()
    await coordinator.async_config_entry_first_refresh()
    hass.data[DOMAIN][entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator: PowerbillCoordinator | None = hass.data[DOMAIN].pop(entry.entry_id, None)
        provider: PeaFtProvider | None = hass.data[DOMAIN].get(FT_KEY)
        if coordinator and coordinator.ft_provider and provider:
            provider.users -= 1
            if provider.users <= 0:
                provider.async_stop()
                hass.data[DOMAIN].pop(FT_KEY, None)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget the stored bills and repair hints of a deleted forecast."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    for kind in ("meter_missing", "tariff_expired"):
        ir.async_delete_issue(hass, DOMAIN, f"{kind}_{entry.entry_id}")
