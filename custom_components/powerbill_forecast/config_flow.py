"""Config and options flow for Powerbill Forecast."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback, valid_entity_id
from homeassistant.helpers import selector

from .calendar_days import holiday_dates
from .const import (
    CONF_ADVANCE,
    CONF_ANCHOR_MONTH,
    CONF_APPLIANCES,
    CONF_BUDGET,
    CONF_CO2,
    CONF_CO2_ENTITY,
    CONF_CREDIT,
    CONF_CURRENCY,
    CONF_CYCLE_MONTHS,
    CONF_DAILY_FEE,
    CONF_DEMAND_RATE,
    CONF_EXPORT_ENTITY,
    CONF_FEED_IN,
    CONF_FT_ENTITY,
    CONF_FT_SOURCE,
    CONF_FT_VALUE,
    CONF_HOLIDAYS,
    CONF_LEVY,
    CONF_METER_TYPE,
    CONF_MINIMUM,
    CONF_NET_METERING,
    CONF_OFFERS,
    CONF_PRICE_ENTITY,
    CONF_REBATE,
    CONF_RESET_DAY,
    CONF_RUNTIME,
    CONF_SEASON_MONTHS,
    CONF_SEASON_TIERS,
    CONF_SERVICE_FEE,
    CONF_SOLAR_BATTERY,
    CONF_SOLAR_FEED_IN,
    CONF_SOLAR_KWP,
    CONF_SOLAR_PRICE,
    CONF_SOLAR_YIELD,
    CONF_SOURCE,
    CONF_TARIFF,
    CONF_TEMPERATURE,
    CONF_TIER_BASIS,
    CONF_TIER_MODE,
    CONF_TIERS,
    CONF_VAT,
    CONF_WEATHER,
    CONF_WINDOWS,
    DEFAULT_NAME,
    DEFAULT_RESET_DAY,
    DOMAIN,
    FT_SOURCE_ENTITY,
    FT_SOURCE_FIXED,
    FT_SOURCE_PEA,
    METER_CYCLE,
    METER_LIFETIME,
)
from .insight import parse_runtime
from .tariff import (
    BASIS_CYCLE,
    BASIS_DAY,
    BASIS_MONTH,
    MODE_PROGRESSIVE,
    MODE_SLAB,
    PRESETS,
    format_tiers,
    parse_months,
    parse_offers,
    parse_tiers,
    parse_windows,
)

CONF_NAME = "name"
CUSTOM = "custom"

STEP_METER = "meter"
STEP_PRICES = "prices"
STEP_CHARGES = "charges"
STEP_EXTRAS = "extras"
STEP_COMPARE = "compare"
STEP_SOLAR = "solar"

FIELDS: dict[str, tuple[str, ...]] = {
    STEP_METER: (CONF_SOURCE, CONF_METER_TYPE, CONF_TARIFF, CONF_RESET_DAY, CONF_CYCLE_MONTHS, CONF_ANCHOR_MONTH),
    STEP_PRICES: (
        CONF_TIERS, CONF_TIER_BASIS, CONF_TIER_MODE, CONF_SEASON_TIERS, CONF_SEASON_MONTHS, CONF_WINDOWS, CONF_HOLIDAYS,
        CONF_PRICE_ENTITY,
    ),
    STEP_CHARGES: (
        CONF_SERVICE_FEE, CONF_DAILY_FEE, CONF_VAT, CONF_CURRENCY, CONF_FT_SOURCE, CONF_FT_ENTITY, CONF_FT_VALUE,
        CONF_LEVY, CONF_REBATE, CONF_CREDIT, CONF_MINIMUM, CONF_DEMAND_RATE,
    ),
    STEP_EXTRAS: (
        CONF_BUDGET, CONF_ADVANCE, CONF_TEMPERATURE, CONF_WEATHER, CONF_EXPORT_ENTITY, CONF_FEED_IN, CONF_NET_METERING,
        CONF_CO2, CONF_CO2_ENTITY,
    ),
    STEP_COMPARE: (CONF_APPLIANCES, CONF_RUNTIME, CONF_OFFERS),
    STEP_SOLAR: (CONF_SOLAR_KWP, CONF_SOLAR_YIELD, CONF_SOLAR_PRICE, CONF_SOLAR_BATTERY, CONF_SOLAR_FEED_IN),
}

_CURRENCY = re.compile(r"[A-Z]{3}")  # ISO 4217 code


def _flag(country: str) -> str:
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in country) + " " if country else ""


def _tariff_options(hass: HomeAssistant) -> list[selector.SelectOptionDict]:
    """All tariffs: the ones of the user's country first, then the custom tariff, then the rest."""
    home = hass.config.country
    keys = sorted(PRESETS, key=lambda k: 1 if k == CUSTOM else 0 if PRESETS[k].country == home else 2)
    return [selector.SelectOptionDict(value=k, label=_flag(PRESETS[k].country) + PRESETS[k].name) for k in keys]


def _default_tariff(hass: HomeAssistant) -> str:
    home = hass.config.country
    if home == "TH":
        return "pea_1_2"
    return next((k for k, p in PRESETS.items() if home and p.country == home), CUSTOM)


def _is_thai(hass: HomeAssistant, values: dict[str, Any]) -> bool:
    tariff = values.get(CONF_TARIFF)
    return PRESETS[tariff].country == "TH" if tariff in PRESETS and tariff != CUSTOM else hass.config.country == "TH"


def _ft_source(hass: HomeAssistant, values: dict[str, Any]) -> str:
    """Thailand: the official PEA value. Elsewhere a fixed value (usually 0)."""
    thai = _is_thai(hass, values)
    source = values.get(CONF_FT_SOURCE)
    if source and (thai or source != FT_SOURCE_PEA):
        return source
    if values.get(CONF_FT_ENTITY):
        return FT_SOURCE_ENTITY
    return FT_SOURCE_PEA if thai and not values.get(CONF_FT_VALUE) else FT_SOURCE_FIXED


def _number(low: float, high: float, unit: str | None = None, step: float | str = "any") -> selector.NumberSelector:
    config = selector.NumberSelectorConfig(min=low, max=high, step=step, mode=selector.NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return selector.NumberSelector(config)


def _select(options: list[str], key: str, listed: bool = True) -> selector.SelectSelector:
    mode = selector.SelectSelectorMode.LIST if listed else selector.SelectSelectorMode.DROPDOWN
    return selector.SelectSelector(selector.SelectSelectorConfig(options=options, translation_key=key, mode=mode))


def _entity(*domains: str, device_class: str | None = None) -> selector.EntitySelector:
    config = selector.EntitySelectorConfig(domain=list(domains))
    if device_class:
        config["device_class"] = device_class
    return selector.EntitySelector(config)


_TEXT = selector.TextSelector()
_LINES = selector.TextSelector(selector.TextSelectorConfig(multiline=True))


def _schema(hass: HomeAssistant, step: str, values: dict[str, Any], with_name: bool = False) -> vol.Schema:
    def opt(key: str) -> vol.Optional:
        val = values.get(key)
        return vol.Optional(key, description={"suggested_value": val} if val not in (None, "", []) else {})

    fields: dict[Any, Any] = {}
    if step == STEP_METER:
        if with_name:
            fields[vol.Required(CONF_NAME, default=values.get(CONF_NAME, DEFAULT_NAME))] = _TEXT
        fields[vol.Required(CONF_SOURCE, default=values.get(CONF_SOURCE, vol.UNDEFINED))] = _entity("sensor", device_class="energy")
        fields[vol.Required(CONF_METER_TYPE, default=values.get(CONF_METER_TYPE, METER_CYCLE))] = _select(
            [METER_CYCLE, METER_LIFETIME], "meter_type"
        )
        fields[vol.Required(CONF_TARIFF, default=values.get(CONF_TARIFF, _default_tariff(hass)))] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=_tariff_options(hass), mode=selector.SelectSelectorMode.DROPDOWN)
        )
        fields[vol.Required(CONF_RESET_DAY, default=values.get(CONF_RESET_DAY, DEFAULT_RESET_DAY))] = _number(1, 31, step=1)
        fields[opt(CONF_CYCLE_MONTHS)] = _select(["1", "2", "3", "6", "12"], "cycle_months", False)
        fields[opt(CONF_ANCHOR_MONTH)] = _number(1, 12, step=1)
    elif step == STEP_PRICES:
        fields[opt(CONF_TIERS)] = _LINES
        fields[vol.Required(CONF_TIER_BASIS, default=values.get(CONF_TIER_BASIS, BASIS_CYCLE))] = _select(
            [BASIS_CYCLE, BASIS_MONTH, BASIS_DAY], "tier_basis"
        )
        fields[vol.Required(CONF_TIER_MODE, default=values.get(CONF_TIER_MODE, MODE_PROGRESSIVE))] = _select(
            [MODE_PROGRESSIVE, MODE_SLAB], "tier_mode"
        )
        fields[opt(CONF_WINDOWS)] = _LINES
        fields[opt(CONF_HOLIDAYS)] = _TEXT
        fields[opt(CONF_PRICE_ENTITY)] = _entity("sensor", "input_number", "number")
        fields[opt(CONF_SEASON_TIERS)] = _LINES
        fields[opt(CONF_SEASON_MONTHS)] = _TEXT
    elif step == STEP_CHARGES:
        sources = [FT_SOURCE_PEA] if _is_thai(hass, values) else []
        fields[opt(CONF_SERVICE_FEE)] = _number(0, 10000000)
        fields[opt(CONF_DAILY_FEE)] = _number(0, 1000000)
        fields[opt(CONF_VAT)] = _number(0, 100, "%")
        fields[opt(CONF_CURRENCY)] = _TEXT
        fields[vol.Required(CONF_FT_SOURCE, default=_ft_source(hass, values))] = _select(
            [*sources, FT_SOURCE_ENTITY, FT_SOURCE_FIXED], "ft_source"
        )
        fields[opt(CONF_FT_ENTITY)] = _entity("sensor", "input_number", "number")
        fields[opt(CONF_FT_VALUE)] = _number(-100000, 100000)
        fields[opt(CONF_LEVY)] = _number(0, 200, "%")
        fields[opt(CONF_REBATE)] = _number(0, 100, "%")
        fields[opt(CONF_CREDIT)] = _number(0, 10000000)
        fields[opt(CONF_MINIMUM)] = _number(0, 10000000)
        fields[opt(CONF_DEMAND_RATE)] = _number(0, 1000000)
    elif step == STEP_EXTRAS:
        fields[opt(CONF_BUDGET)] = _number(0, 1000000000)
        fields[opt(CONF_ADVANCE)] = _number(0, 1000000000)
        fields[opt(CONF_TEMPERATURE)] = _entity("sensor", device_class="temperature")
        fields[opt(CONF_WEATHER)] = _entity("weather")
        fields[opt(CONF_EXPORT_ENTITY)] = _entity("sensor", device_class="energy")
        fields[opt(CONF_FEED_IN)] = _number(-100000, 100000)
        fields[vol.Required(CONF_NET_METERING, default=bool(values.get(CONF_NET_METERING)))] = selector.BooleanSelector()
        fields[opt(CONF_CO2)] = _number(0, 5000, "g/kWh")
        fields[opt(CONF_CO2_ENTITY)] = _entity("sensor")
    elif step == STEP_COMPARE:
        fields[opt(CONF_APPLIANCES)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="energy", multiple=True)
        )
        fields[opt(CONF_RUNTIME)] = _LINES
        fields[opt(CONF_OFFERS)] = _LINES
    else:
        fields[opt(CONF_SOLAR_KWP)] = _number(0.1, 1000, "kWp")
        fields[opt(CONF_SOLAR_YIELD)] = _number(300, 2500, "kWh/kWp")
        fields[opt(CONF_SOLAR_PRICE)] = _number(0, 10000000000)
        fields[opt(CONF_SOLAR_BATTERY)] = _number(0, 10000, "kWh")
        fields[opt(CONF_SOLAR_FEED_IN)] = _number(-100000, 100000)
    return vol.Schema(fields)


def _clean_prices(data: dict[str, Any], errors: dict[str, str]) -> None:
    """Check the texts of a custom tariff and store them in their normal form."""
    for key in (CONF_TIERS, CONF_SEASON_TIERS):
        if data.get(key):
            try:
                data[key] = format_tiers(parse_tiers(data[key]))
            except ValueError:
                errors[key] = "invalid_tiers"
    if not data.get(CONF_TIERS) and not data.get(CONF_PRICE_ENTITY):
        errors[CONF_TIERS] = "tiers_required"
    if data.get(CONF_WINDOWS):
        try:
            parse_windows(data[CONF_WINDOWS])
        except ValueError:
            errors[CONF_WINDOWS] = "invalid_windows"
    if data.get(CONF_SEASON_MONTHS):
        try:
            parse_months(data[CONF_SEASON_MONTHS])
        except ValueError:
            errors[CONF_SEASON_MONTHS] = "invalid_months"
    elif data.get(CONF_SEASON_TIERS):
        errors[CONF_SEASON_MONTHS] = "invalid_months"


def _merge(step: str, saved: dict[str, Any], user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """New complete configuration: the fields of this step are replaced, so cleared fields really disappear."""
    errors: dict[str, str] = {}
    data = {k: v.strip() if isinstance(v, str) else v for k, v in user_input.items()}
    data = {k: v for k, v in data.items() if v not in (None, "", [])}
    if step == STEP_METER:
        data[CONF_RESET_DAY] = int(data.get(CONF_RESET_DAY, DEFAULT_RESET_DAY))
        if CONF_ANCHOR_MONTH in data:
            data[CONF_ANCHOR_MONTH] = int(data[CONF_ANCHOR_MONTH])
    elif step == STEP_PRICES:
        _clean_prices(data, errors)
    elif step == STEP_CHARGES:
        if data.get(CONF_FT_SOURCE) == FT_SOURCE_ENTITY and not data.get(CONF_FT_ENTITY):
            errors[CONF_FT_ENTITY] = "ft_entity_required"
        if data.get(CONF_FT_SOURCE) != FT_SOURCE_ENTITY:
            data.pop(CONF_FT_ENTITY, None)
        if CONF_CURRENCY in data:
            data[CONF_CURRENCY] = data[CONF_CURRENCY].upper()
            if not _CURRENCY.fullmatch(data[CONF_CURRENCY]):
                errors[CONF_CURRENCY] = "invalid_currency"
    merged = {k: v for k, v in saved.items() if k not in FIELDS[step]} | data
    if step == STEP_METER:
        if data.get(CONF_SOURCE) and data.get(CONF_SOURCE) == saved.get(CONF_EXPORT_ENTITY):
            errors[CONF_SOURCE] = "same_entity"
        if merged.get(CONF_TARIFF) != CUSTOM:
            merged = {k: v for k, v in merged.items() if k not in FIELDS[STEP_PRICES]}
        if saved.get(CONF_TARIFF) and saved[CONF_TARIFF] != merged.get(CONF_TARIFF):
            # another tariff brings its own fees, tax and currency; the surcharge source must fit the country
            keep = (CONF_FT_SOURCE, CONF_FT_ENTITY, CONF_FT_VALUE)
            country = {k: PRESETS[k].country if k in PRESETS else "" for k in (saved[CONF_TARIFF], merged[CONF_TARIFF])}
            same = country[saved[CONF_TARIFF]] == country[merged[CONF_TARIFF]]
            merged = {k: v for k, v in merged.items() if k not in FIELDS[STEP_CHARGES] or (same and k in keep)}
    elif step == STEP_EXTRAS and data.get(CONF_EXPORT_ENTITY) and data.get(CONF_EXPORT_ENTITY) == saved.get(CONF_SOURCE):
        errors[CONF_EXPORT_ENTITY] = "same_entity"
    elif step == STEP_COMPARE:
        if saved.get(CONF_SOURCE) in data.get(CONF_APPLIANCES, []):
            errors[CONF_APPLIANCES] = "main_meter"
        if data.get(CONF_RUNTIME):
            try:
                parse_runtime(data[CONF_RUNTIME], valid_entity_id)
            except ValueError:
                errors[CONF_RUNTIME] = "invalid_runtime"
        if data.get(CONF_OFFERS):
            try:
                parse_offers(data[CONF_OFFERS])
            except ValueError:
                errors[CONF_OFFERS] = "invalid_offers"
    elif step == STEP_SOLAR and data.get(CONF_SOLAR_KWP) and not data.get(CONF_SOLAR_YIELD):
        errors[CONF_SOLAR_YIELD] = "yield_required"
    return merged, errors


async def _check(hass: HomeAssistant, merged: dict[str, Any], user_input: dict[str, Any], errors: dict[str, str]) -> None:
    """Checks that have to read files."""
    code = str(user_input.get(CONF_HOLIDAYS) or "").strip().upper()
    if code:
        merged[CONF_HOLIDAYS] = code
        try:
            await hass.async_add_executor_job(holiday_dates, code, range(2026, 2027))
        except ValueError:
            errors[CONF_HOLIDAYS] = "invalid_holidays"


class PowerbillConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a bill forecast for one energy meter: meter, prices (custom tariff only), charges, extras, comparison."""

    VERSION = 1

    def __init__(self) -> None:
        self._config: dict[str, Any] = {}

    async def _step(self, step: str, form: str, user_input: dict[str, Any] | None) -> tuple[bool, ConfigFlowResult | None]:
        errors: dict[str, str] = {}
        values = {**self._config, **(user_input or {})}
        if user_input is not None:
            merged, errors = _merge(step, self._config, user_input)
            await _check(self.hass, merged, user_input, errors)
            if not errors:
                self._config = merged
                return True, None
        schema = _schema(self.hass, step, values, with_name=form == "user")
        return False, self.async_show_form(step_id=form, data_schema=schema, errors=errors, last_step=step == STEP_SOLAR)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        done, form = await self._step(STEP_METER, "user", user_input)
        if not done:
            return form
        await self.async_set_unique_id(self._config[CONF_SOURCE])
        self._abort_if_unique_id_configured()
        return await (self.async_step_prices() if self._config[CONF_TARIFF] == CUSTOM else self.async_step_charges())

    async def async_step_prices(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        done, form = await self._step(STEP_PRICES, STEP_PRICES, user_input)
        return await self.async_step_charges() if done else form

    async def async_step_charges(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        done, form = await self._step(STEP_CHARGES, STEP_CHARGES, user_input)
        return await self.async_step_extras() if done else form

    async def async_step_extras(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        done, form = await self._step(STEP_EXTRAS, STEP_EXTRAS, user_input)
        return await self.async_step_compare() if done else form

    async def async_step_compare(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        done, form = await self._step(STEP_COMPARE, STEP_COMPARE, user_input)
        return await self.async_step_solar() if done else form

    async def async_step_solar(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        done, form = await self._step(STEP_SOLAR, STEP_SOLAR, user_input)
        if not done:
            return form
        title = self._config.pop(CONF_NAME, DEFAULT_NAME)
        return self.async_create_entry(title=title, data=self._config)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PowerbillOptionsFlow()


class PowerbillOptionsFlow(OptionsFlow):
    """Change every part of the setup later, one topic at a time."""

    def __init__(self) -> None:
        self._changed: dict[str, Any] | None = None

    @property
    def _current(self) -> dict[str, Any]:
        entry = self.config_entry
        return self._changed or dict(entry.options or entry.data)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        steps = [STEP_METER, STEP_CHARGES, STEP_EXTRAS, STEP_COMPARE, STEP_SOLAR]
        if self._current.get(CONF_TARIFF) == CUSTOM:
            steps.insert(1, STEP_PRICES)
        return self.async_show_menu(step_id="init", menu_options=steps)

    async def _step(self, step: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        values = self._current
        if user_input is not None:
            merged, errors = _merge(step, values, user_input)
            await _check(self.hass, merged, user_input, errors)
            if not errors:
                if step == STEP_METER and merged[CONF_TARIFF] == CUSTOM and not (
                    merged.get(CONF_TIERS) or merged.get(CONF_PRICE_ENTITY)
                ):
                    self._changed = merged
                    return await self.async_step_prices()
                return self.async_create_entry(title="", data=merged)
            values = {**{k: v for k, v in values.items() if k not in FIELDS[step]}, **user_input}
        return self.async_show_form(step_id=step, data_schema=_schema(self.hass, step, values), errors=errors)

    async def async_step_meter(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._step(STEP_METER, user_input)

    async def async_step_prices(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._step(STEP_PRICES, user_input)

    async def async_step_charges(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._step(STEP_CHARGES, user_input)

    async def async_step_extras(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._step(STEP_EXTRAS, user_input)

    async def async_step_compare(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._step(STEP_COMPARE, user_input)

    async def async_step_solar(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._step(STEP_SOLAR, user_input)
