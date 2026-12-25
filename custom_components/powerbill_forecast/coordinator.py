"""Data engine: reads the meter, the recorder statistics and the tariff, builds the forecast."""

from __future__ import annotations

import logging
import math
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    statistic_during_period,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .calendar_days import holiday_dates
from .const import (
    APPLIANCE_MINUTES,
    ARCHIVE_LIMIT,
    CLOSE_DELAY_HOURS,
    CONF_ADVANCE,
    CONF_ANCHOR_MONTH,
    CONF_APPLIANCES,
    CONF_BUDGET,
    CONF_CO2,
    CONF_CO2_ENTITY,
    CONF_EXPORT_ENTITY,
    CONF_FT_ENTITY,
    CONF_FT_SOURCE,
    CONF_FT_VALUE,
    CONF_METER_TYPE,
    CONF_OFFERS,
    CONF_PRICE_ENTITY,
    CONF_RESET_DAY,
    CONF_SOURCE,
    DEFAULT_RESET_DAY,
    DOMAIN,
    EVENT_BUDGET_EXCEEDED,
    EVENT_CYCLE_CLOSED,
    EVENT_TIER_REACHED,
    FT_SOURCE_ENTITY,
    FT_SOURCE_FIXED,
    FT_SOURCE_PEA,
    METER_CYCLE,
    METER_LIFETIME,
    PROFILE_DAYS,
    READING_WINDOW_DAYS,
    RECENT_DAYS,
    REVIEW_BILLS,
    UPDATE_MINUTES,
)
from .contract import Contract, Usage, number as _num, saving_tip
from .tariff import (
    CURRENCY_SYMBOLS,
    INF,
    PRESETS,
    cycle_bounds,
    days_until,
    forecast_kwh,
    parse_offers,
    previous_cycle,
    split_windows,
    year_before,
)

if TYPE_CHECKING:
    from .ft import PeaFtProvider

_LOGGER = logging.getLogger(__name__)

_UNIT_FACTOR = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0}


def price_factor(unit: str | None) -> float:
    """Factor to currency per kWh for price sensors in cents or per MWh."""
    text = (unit or "").strip().lower()
    factor = 0.001 if text.endswith("mwh") else 1.0
    head = text.split("/")[0].strip()
    return factor * (0.01 if head in ("ct", "cent", "cents", "c", "¢", "p", "pence", "öre", "øre", "ore", "gr") else 1.0)


class PowerbillCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Recalculate on every meter change (debounced) and every few minutes."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, ft_provider: PeaFtProvider | None) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(minutes=UPDATE_MINUTES),
        )
        # the options form stores the complete set, so cleared fields really disappear
        opts = dict(entry.options) if entry.options else dict(entry.data)
        self.title = entry.title
        self.source: str = opts[CONF_SOURCE]
        self.meter_type: str = opts.get(CONF_METER_TYPE, METER_CYCLE)
        self.reset_day: int = int(opts.get(CONF_RESET_DAY, DEFAULT_RESET_DAY))
        self.contract = Contract.from_options(opts, hass.config.currency or "")
        self.tariff_key = self.contract.key
        self.tariff_name = self.contract.name
        self.months: int = self.contract.cycle_months
        self.anchor: int = int(_num(opts.get(CONF_ANCHOR_MONTH)) or 1)
        self.currency = self.contract.currency
        self.symbol = CURRENCY_SYMBOLS.get(self.currency, self.currency)
        self.budget = _num(opts.get(CONF_BUDGET))
        self.advance = _num(opts.get(CONF_ADVANCE))
        self.export_entity: str | None = opts.get(CONF_EXPORT_ENTITY) or None
        self.price_entity: str | None = (opts.get(CONF_PRICE_ENTITY) or None) if self.contract.dynamic else None
        self.co2_entity: str | None = opts.get(CONF_CO2_ENTITY) or None
        self.co2_value = _num(opts.get(CONF_CO2))
        self.has_co2 = bool(self.co2_entity) or self.co2_value is not None
        self.ft_entity: str | None = opts.get(CONF_FT_ENTITY) or None
        fixed = _num(opts.get(CONF_FT_VALUE))
        self.ft_value = self.contract.surcharge if fixed is None else fixed
        # configurations from 0.1.0b1 have no source yet: an entity wins, else the fixed value
        self.ft_source: str = opts.get(CONF_FT_SOURCE) or (FT_SOURCE_ENTITY if self.ft_entity else FT_SOURCE_FIXED)
        self.appliances: list[str] = [e for e in opts.get(CONF_APPLIANCES) or [] if e != self.source]
        self.alternatives = self._alternatives(str(opts.get(CONF_OFFERS) or ""))
        self.ft_provider = ft_provider if self.ft_source == FT_SOURCE_PEA else None

        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._saved: dict[str, Any] = {}
        self._prev_cache: tuple[str, float | None] | None = None
        self._hist_cache: tuple[str, list[dict[str, Any]]] | None = None
        self._rows_cache: dict[tuple[str, str], tuple[str, list[tuple[datetime, float]]]] = {}
        self._year_cache: tuple[str, dict[str, Any] | None] | None = None
        self._holidays: dict[tuple[str, int], frozenset[date]] = {}
        self._review_cache: tuple[str, tuple[list[dict[str, Any]], dict[str, Any] | None]] | None = None
        self._appliance_cache: tuple[str, datetime, dict[str, float | None]] | None = None

    async def async_setup(self) -> None:
        """Load the saved state and follow the meter, the Ft entity and the PEA Ft."""
        self._saved = await self._store.async_load() or {}
        if self._saved.get("closed") and not self._saved.get("archive"):  # first start after an update from 0.1
            self._archive(self._saved["closed"])
        watched = [self.source] + ([self.ft_entity] if self.ft_source == FT_SOURCE_ENTITY and self.ft_entity else [])
        watched += [e for e in (self.price_entity, self.export_entity) if e]

        @callback
        def _changed(_event: Event[EventStateChangedData] | None = None) -> None:
            self.hass.async_create_task(self.async_request_refresh())

        self.config_entry.async_on_unload(async_track_state_change_event(self.hass, watched, _changed))
        if self.ft_provider:
            self.config_entry.async_on_unload(self.ft_provider.async_add_listener(_changed))

    async def _save(self) -> None:
        await self._store.async_save(self._saved)

    # ------------------------------------------------------------------ helpers

    def _alternatives(self, offers: str) -> list[Contract]:
        """Contracts for the tariff check: other tariffs of the same provider and the offers entered by the user."""
        own = self.contract
        found = [
            Contract.from_options({"tariff": key, "cycle_months": self.months}, self.currency)
            for key, preset in PRESETS.items()
            if own.preset.provider and preset.provider == own.preset.provider and key != own.key and preset.currency == own.currency
        ]
        try:
            found += [own.offer(*offer) for offer in parse_offers(offers)]
        except ValueError as err:  # checked by the options form; only a hand-made configuration gets here
            _LOGGER.warning("The offers of %s could not be read: %s", self.title, err)
        return found

    async def with_holidays(self, contract: Contract) -> Contract:
        """The contract with the public holidays of its country (last, this and next year)."""
        code, year = contract.holiday_code, dt_util.now().year
        if not code or not contract.windows:
            return contract
        if (code, year) not in self._holidays:
            try:
                days = await self.hass.async_add_executor_job(holiday_dates, code, range(year - 1, year + 2))
            except (ValueError, ImportError) as err:
                _LOGGER.warning("No public holidays for %s: %s", code, err)
                days = frozenset()
            self._holidays[(code, year)] = days
        return replace(contract, holidays=self._holidays[(code, year)])

    def _check_meter(self) -> None:
        """Show a repair hint when the energy meter entity does not exist any more."""
        issue = f"meter_missing_{self.config_entry.entry_id}"
        if self.hass.is_running and self.hass.states.get(self.source) is None:
            ir.async_create_issue(
                self.hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                translation_key="meter_missing", translation_placeholders={"name": self.title, "entity": self.source},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        until = self.contract.preset.valid_until
        issue = f"tariff_expired_{self.config_entry.entry_id}"
        if until and dt_util.now().date().isoformat() > until:
            ir.async_create_issue(
                self.hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                translation_key="tariff_expired", translation_placeholders={"name": self.title, "tariff": self.tariff_name, "date": until},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue)

    def _meter_kwh(self) -> float | None:
        state = self.hass.states.get(self.source)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        value = _num(state.state)
        if value is None:
            return None
        unit = str(state.attributes.get("unit_of_measurement", "kWh")).lower()
        return value * _UNIT_FACTOR.get(unit, 1.0)

    def _unit_factor(self, entity: str | None = None) -> float:
        state = self.hass.states.get(entity or self.source)
        unit = str(state.attributes.get("unit_of_measurement", "kWh")).lower() if state else "kwh"
        return _UNIT_FACTOR.get(unit, 1.0)

    def _ft(self) -> dict[str, Any]:
        """Current Ft per kWh with where it came from."""
        if self.ft_source == FT_SOURCE_PEA and self.ft_provider and self.ft_provider.value is not None:
            return {**self.ft_provider.as_dict(), "source": "pea"}
        if self.ft_source == FT_SOURCE_ENTITY and self.ft_entity:
            state = self.hass.states.get(self.ft_entity)
            value = _num(state.state) if state else None
            if value is not None:
                return {"value": value, "period": None, "source": "entity", "entity": self.ft_entity}
        info: dict[str, Any] = {"value": self.ft_value, "period": None, "source": "fixed"}
        if self.ft_source != FT_SOURCE_FIXED:
            info["error"] = "configured Ft source has no value yet - using the fixed value"
        return info

    async def _change(self, start: datetime, end: datetime, entity: str | None = None) -> float | None:
        """Energy counted between start and end according to the long-term statistics."""
        entity = entity or self.source
        try:
            result = await get_instance(self.hass).async_add_executor_job(
                statistic_during_period, self.hass, start, end, entity, {"change"}, None
            )
        except Exception as err:  # noqa: BLE001 - statistics are optional
            _LOGGER.debug("No statistics change for %s: %s", entity, err)
            return None
        value = _num((result or {}).get("change"))
        return None if value is None else value * self._unit_factor(entity)

    async def _hourly(self, entity: str, kind: str, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
        """Hourly statistics (local start of the hour, value); read again once per hour only."""
        hour = end.replace(minute=0, second=0, microsecond=0)
        slot = f"{start.isoformat()}|{hour.isoformat()}|{end.minute >= 12}"
        cached = self._rows_cache.get((entity, f"{kind}{start.isoformat()}"))
        if cached and cached[0] == slot:
            return cached[1]
        try:
            result = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, start, end, {entity}, "hour", None, {kind}
            )
        except Exception as err:  # noqa: BLE001 - statistics are optional
            _LOGGER.debug("No hourly statistics for %s: %s", entity, err)
            return []
        rows = []
        for row in result.get(entity, []):
            value = _num(row.get(kind))
            ts = row.get("start")
            if value is None or not isinstance(ts, (int, float)):
                continue
            when = dt_util.as_local(dt_util.utc_from_timestamp(ts))
            if start <= when < end:
                rows.append((when, value))
        if len(self._rows_cache) > 12:
            self._rows_cache.clear()
        self._rows_cache[(entity, f"{kind}{start.isoformat()}")] = (slot, rows)
        return rows

    def _entity_price(self) -> float | None:
        """Current value of the dynamic price sensor in currency per kWh."""
        state = self.hass.states.get(self.price_entity) if self.price_entity else None
        value = _num(state.state) if state else None
        return None if value is None else value * price_factor(state.attributes.get("unit_of_measurement"))

    async def _weighted(self, entity: str, hours: list[tuple[datetime, float]], start: datetime, end: datetime) -> float | None:
        """Mean of an hourly value weighted with the consumption of each hour."""
        values = dict(await self._hourly(entity, "mean", start, end))
        pairs = [(max(0.0, kwh), values[when]) for when, kwh in hours if when in values]
        total = sum(k for k, _ in pairs)
        return sum(k * v for k, v in pairs) / total if total > 0 else None

    async def _profile(self, start: datetime, end: datetime) -> dict[str, Any]:
        """What the bill needs beyond the kWh: time windows, peak hour, dynamic price, CO2 intensity and export."""
        out: dict[str, Any] = {"window_kwh": {}, "peak_kw": 0.0, "price": None, "co2": self.co2_value, "export": 0.0}
        contract = self.contract
        if contract.windows or contract.demand_rate or self.price_entity or self.co2_entity:
            factor = self._unit_factor()
            hours = [(w, max(0.0, v * factor)) for w, v in await self._hourly(self.source, "change", start, end)]
            if contract.windows:
                out["window_kwh"] = split_windows(hours, contract.windows, contract.holidays)
            out["peak_kw"] = max((v for _, v in hours), default=0.0)
            if self.price_entity:
                state = self.hass.states.get(self.price_entity)
                mean = await self._weighted(self.price_entity, hours, start, end)
                if mean is not None:
                    out["price"] = mean * price_factor(state.attributes.get("unit_of_measurement") if state else None)
                else:
                    out["price"] = self._entity_price()
            if self.co2_entity:
                mean = await self._weighted(self.co2_entity, hours, start, end)
                state = self.hass.states.get(self.co2_entity)
                live = _num(state.state) if state else None
                out["co2"] = next((v for v in (mean, live, self.co2_value) if v is not None), None)
        if self.export_entity:
            out["export"] = max(0.0, await self._change(start, end, self.export_entity) or 0.0)
        return out

    async def _bill(self, kwh: float, start: datetime, end: datetime, ft: float) -> tuple[dict[str, Any], dict[str, Any]]:
        """Bill and profile of a finished period."""
        usage, profile = await self._finished(kwh, start, end, ft)
        return self.contract.bill(usage), profile

    async def _finished(self, kwh: float, start: datetime, end: datetime, ft: float) -> tuple[Usage, dict[str, Any]]:
        profile = await self._profile(start, end)
        usage = Usage(
            kwh, start, end, round((end - start).total_seconds() / 86400), ft, profile["export"],
            profile["window_kwh"], profile["peak_kw"], profile["price"],
        )
        return usage, profile

    async def _hours(self, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
        """Consumption per hour, never negative."""
        return [(w, max(0.0, v)) for w, v in await self._hourly(self.source, "change", start, end)]

    def _surcharge(self, contract: Contract, ft: float) -> float:
        """All Thai utilities share the Ft and an offer keeps the own surcharge; other tariffs bring their own."""
        shared = contract.key == "offer" or contract.preset.country == "TH" == self.contract.preset.country
        return ft if shared else contract.surcharge

    async def _review(self, start: datetime, ft: float) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """The last finished bills, and what they would have cost with the other tariffs."""
        archive = self.archive
        last = archive[-1] if archive else {}
        key = f"{start.isoformat()}|{len(archive)}|{last.get('cycle_end')}|{last.get('total')}|{ft}"
        if self._review_cache and self._review_cache[0] == key:
            return self._review_cache[1]
        rows_cache, self._rows_cache = self._rows_cache, {}  # a year of hours would push out the values of today
        try:
            result = await self._read_review(start, ft, archive)
        finally:
            self._rows_cache = rows_cache
        self._review_cache = (key, result)
        return result

    async def _read_review(
        self, start: datetime, ft: float, archive: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        contracts = [self.contract, *[await self.with_holidays(c) for c in self.alternatives]]
        sums = [0.0] * len(contracts)
        possible = [True] * len(contracts)
        bills: list[dict[str, Any]] = []
        checked = 0
        cursor = start
        for _ in range(REVIEW_BILLS):
            begin, end = previous_cycle(cursor, self.reset_day, self.months, self.anchor)
            cursor = begin
            stored = next((r for r in archive if self._near(r.get("cycle_end"), end)), None)
            if stored and stored.get("currency") == self.currency:
                begin, end, kwh = self._when(stored["cycle_start"]), self._when(stored["cycle_end"]), stored["kwh"]
            else:
                stored = None
                kwh = 0.0
            measured = await self._change(begin, end)
            if measured and not await self._change(begin, begin + timedelta(days=3)):
                break  # the statistics start in the middle of this cycle
            kwh = kwh or measured or 0.0
            if kwh <= 0:
                break
            usage, _profile = await self._finished(kwh, begin, end, ft)
            own = self.contract.bill(usage)
            bills.append(
                {
                    "date": end.date().isoformat(),
                    "kwh": round(kwh, 1),
                    "total": stored["total"] if stored else own["total"],
                    "tier": own["current_tier"],
                    "estimated": stored is None,
                }
            )
            hours = await self._hours(begin, end) if any(c.windows for c in contracts[1:]) else []
            if any(c.windows for c in contracts[1:]) and not hours:
                continue
            checked += 1
            for i, contract in enumerate(contracts):
                if i:
                    shares = split_windows(hours, contract.windows, contract.holidays) if contract.windows else {}
                    bill = contract.bill(replace(usage, ft=self._surcharge(contract, ft), window_kwh=shares))
                else:
                    bill = own
                sums[i] += bill["total"]
                possible[i] = possible[i] and contract.available_for(kwh, self.months)
        bills.reverse()
        rows = [
            {
                "tariff": contract.name,
                "current": i == 0,
                "total": round(sums[i] / checked, 2),
                "difference": round((sums[i] - sums[0]) / checked, 2),
            }
            for i, contract in enumerate(contracts)
            if checked and (i == 0 or possible[i])
        ]
        if len(rows) < 2:
            return bills, None
        rows.sort(key=lambda r: (r["total"], not r["current"]))
        saving = round(max(0.0, -rows[0]["difference"]), 2)
        return bills, {"bills": checked, "best": rows[0]["tariff"], "saving": saving, "rows": rows}

    def appliance_name(self, entity_id: str) -> str:
        """The device name when only one meter of the device is used, otherwise the name of the entity."""
        registry = er.async_get(self.hass)
        entry = registry.async_get(entity_id)
        if entry and entry.device_id:
            same = [e for e in self.appliances if (o := registry.async_get(e)) and o.device_id == entry.device_id]
            device = dr.async_get(self.hass).async_get(entry.device_id)
            if device and len(same) == 1 and (device.name_by_user or device.name):
                return str(device.name_by_user or device.name)
        state = self.hass.states.get(entity_id)
        return str((state and state.attributes.get("friendly_name")) or entity_id)

    async def _appliance_costs(
        self, start: datetime, now: datetime, kwh: float, bill: dict[str, Any], fbill: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Share of every appliance in the bill, the largest first and the rest last."""
        if not self.appliances:
            return []
        cached = self._appliance_cache
        if not cached or cached[0] != start.isoformat() or now - cached[1] >= timedelta(minutes=APPLIANCE_MINUTES):
            values = {e: await self._change(start, now, e) for e in self.appliances}
            cached = self._appliance_cache = (start.isoformat(), now, values)
        used = {e: max(0.0, v or 0.0) for e, v in cached[2].items()}
        base = max(kwh, sum(used.values()))
        digits = self.contract.decimals

        def row(name: str, value: float, entity: str | None) -> dict[str, Any]:
            share = value / base if base > 0 else 0.0
            return {
                "name": name,
                "entity": entity,
                "kwh": round(value, 2),
                "percent": round(share * 100, 1),
                "cost": round(bill["total"] * share, digits),
                "forecast": round(fbill["total"] * share, digits),
            }

        rows = [row(self.appliance_name(e), v, e) for e, v in used.items()]
        rows.sort(key=lambda r: -r["kwh"])
        return [*rows, row("", base - sum(used.values()), None)]

    @staticmethod
    def _co2_kg(kwh: float, factor: float | None) -> float | None:
        return None if factor is None else round(kwh * factor / 1000, 2)

    def _full_cycle(self, length: timedelta) -> bool:
        """True when the time between two meter readings is about one billing cycle."""
        days = length.total_seconds() / 86400
        return 30.4 * self.months - 10.4 < days < 30.4 * self.months + 14.6

    def _details(self, start: datetime, end: datetime, profile: dict[str, Any]) -> dict[str, Any]:
        """Tariff facts stored with a bill, so that it stays right when the tariff changes later."""
        return {
            "vat": self.contract.vat_for(end),
            "co2_kg": None,
            "tier_steps": self._steps(start, end, profile.get("price")),
        }

    def _steps(self, start: datetime, end: datetime, price: float | None) -> list[dict[str, Any]]:
        return [
            {"index": i, "to": None if t.limit == INF else t.limit, "rate": round(t.rate, 6)}
            for i, t in enumerate(self.contract.tiers_for(start, end, price), start=1)
        ]

    def _archive(self, snapshot: dict[str, Any]) -> None:
        """Keep the finished bill in the history (replaces the same cycle, newest last)."""
        rows: list[dict[str, Any]] = self._saved.setdefault("archive", [])
        end = self._when(snapshot["cycle_end"])
        rows[:] = [r for r in rows if not self._near(r.get("cycle_end"), end)]
        rows.append(
            {
                "cycle_start": snapshot["cycle_start"],
                "cycle_end": snapshot["cycle_end"],
                "kwh": snapshot["kwh"],
                "total": snapshot["bill"]["total"],
                "currency": self.currency,
                "tariff": snapshot.get("tariff"),
                "ft": snapshot.get("ft"),
                "average_price": snapshot["bill"].get("average_price"),
                "export_kwh": snapshot["bill"].get("export_kwh", 0.0),
                "co2_kg": snapshot.get("co2_kg"),
                "reading": snapshot.get("reading"),
            }
        )
        rows.sort(key=lambda r: r["cycle_end"])
        del rows[:-ARCHIVE_LIMIT]

    @property
    def archive(self) -> list[dict[str, Any]]:
        """Finished bills, oldest first."""
        return list(self._saved.get("archive") or [])

    async def _last_year(self, start: datetime, ft: float) -> dict[str, Any] | None:
        """The same cycle one year ago: the stored bill, or the old consumption at today's tariff."""
        key = start.isoformat()
        if self._year_cache and self._year_cache[0] == key:
            return self._year_cache[1]
        y_start, y_end = year_before(start, self.reset_day, self.months, self.anchor)
        found = next((r for r in self.archive if self._near(r.get("cycle_end"), y_end)), None)
        result = None
        if found and found.get("currency") == self.currency:
            result = {k: found[k] for k in ("cycle_start", "cycle_end", "kwh", "total")} | {"estimated": False}
        else:
            kwh = await self._change(y_start, y_end)
            begin = await self._change(y_start, y_start + timedelta(days=3))  # no comparison with half a cycle
            if kwh and begin:
                bill, _ = await self._bill(kwh, y_start, y_end, ft)
                result = {
                    "cycle_start": y_start.isoformat(),
                    "cycle_end": y_end.isoformat(),
                    "kwh": round(kwh, 1),
                    "total": bill["total"],
                    "estimated": True,
                }
        self._year_cache = (key, result)
        return result

    async def _daily(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Daily consumption inside a cycle from the long-term statistics."""
        try:
            result = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, start, end, {self.source}, "day", None, {"change"}
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("No daily statistics for %s: %s", self.source, err)
            return []
        factor = self._unit_factor()
        start_l, end_l = dt_util.as_local(start), dt_util.as_local(end)
        first, last = start_l.date(), end_l.date()
        start_midnight = start_l == dt_util.start_of_local_day(start_l)
        end_midnight = end_l == dt_util.start_of_local_day(end_l)
        days = []
        for row in result.get(self.source, []):
            ts = row.get("start")
            when = dt_util.utc_from_timestamp(ts) if isinstance(ts, (int, float)) else ts
            if when is None:
                continue
            day = dt_util.as_local(when).date()
            if not first <= day < last:  # the recorder also returns the day that starts at `end`
                continue
            if day == first and not start_midnight:
                continue  # replaced below by the part after the meter reading
            days.append(
                {
                    "date": day.isoformat(),
                    "kwh": round(max(0.0, (_num(row.get("change")) or 0.0) * factor), 3),
                }
            )
        # a cycle that starts or ends at a meter reading during the day: count only its part of that day
        if not start_midnight:
            next_midnight = dt_util.start_of_local_day(start_l + timedelta(days=1))
            part = await self._change(start, min(next_midnight, end))
            if part is not None:
                days.insert(0, {"date": first.isoformat(), "kwh": round(max(0.0, part), 3)})
        if not end_midnight and last != first:
            part = await self._change(dt_util.start_of_local_day(end_l), end)
            if part is not None:
                days.append({"date": last.isoformat(), "kwh": round(max(0.0, part), 3)})
        return days

    async def _previous_kwh(self, start: datetime) -> float | None:
        prev_start, prev_end = previous_cycle(start, self.reset_day, self.months, self.anchor)
        key = prev_start.isoformat()
        if self._prev_cache and self._prev_cache[0] == key and self._prev_cache[1] is not None:
            return self._prev_cache[1]
        value = await self._change(prev_start, prev_end)
        if (value is None or value <= 0) and self.meter_type == METER_CYCLE:
            state = self.hass.states.get(self.source)
            value = _num(state.attributes.get("last_period")) if state else None
            if value is not None:
                value *= self._unit_factor()
        self._prev_cache = (key, value)
        return value

    async def _history(self, upto: datetime, count: int = 6) -> list[dict[str, Any]]:
        """kWh of the finished cycles that end at `upto` and before, newest first (like the usage history on a bill)."""
        rows: list[dict[str, Any]] = []
        cursor = upto
        for _ in range(count):
            prev_start, prev_end = previous_cycle(cursor, self.reset_day, self.months, self.anchor)
            kwh = await self._change(prev_start, prev_end)
            if kwh is None or kwh <= 0:
                break
            rows.append({"date": dt_util.as_local(prev_end).date().isoformat(), "kwh": round(kwh, 1)})
            cursor = prev_start
        return rows

    @staticmethod
    def _when(value: Any) -> datetime | None:
        if not value:
            return None
        parsed = dt_util.parse_datetime(str(value))
        return dt_util.as_local(parsed) if parsed else None

    def _near(self, value: Any, moment: datetime) -> bool:
        """True when `value` (an ISO time) lies within a few days of `moment`."""
        when = self._when(value)
        return when is not None and abs((when - moment).total_seconds()) < READING_WINDOW_DAYS * 86400

    def _covers(self, closed: dict[str, Any] | None, cycle_end: datetime) -> bool:
        """True when the stored bill ends at this cycle change or later (e.g. a meter reading a day early)."""
        when = self._when((closed or {}).get("cycle_end"))
        return when is not None and when >= cycle_end - timedelta(days=READING_WINDOW_DAYS)

    async def _cycle_kwh(self, meter: float, start: datetime, now: datetime) -> float:
        if self.meter_type != METER_LIFETIME:
            return max(0.0, meter)
        key = start.isoformat()
        baseline = _num(self._saved.get("baseline"))
        if self._saved.get("cycle_start") != key or baseline is None:
            # count back to the cycle start with the statistics (first start mid-cycle,
            # or Home Assistant was down at the cycle change); without statistics start at zero
            used = await self._change(start, now)
            baseline = meter - max(0.0, used) if used is not None else meter
            self._saved.update({"cycle_start": key, "baseline": baseline, "last_kwh": 0.0})
            await self._save()
        if meter < baseline:  # the meter itself was reset or replaced
            last = _num(self._saved.get("last_kwh")) or 0.0
            baseline = meter - last
            self._saved["baseline"] = baseline
            await self._save()
        kwh = max(0.0, meter - baseline)
        self._saved["last_kwh"] = kwh
        return kwh

    async def _closed_cycle(self, start: datetime, now: datetime, ft: dict[str, Any]) -> dict[str, Any] | None:
        """Freeze the finished cycle once (the 'paper bill'), then announce it."""
        prev_start, prev_end = previous_cycle(start, self.reset_day, self.months, self.anchor)
        key = prev_start.isoformat()
        closed = self._saved.get("closed")
        if closed and (closed.get("cycle_start") == key or self._covers(closed, prev_end)):
            return closed  # already closed - automatically or by a meter reading
        if now < start + timedelta(hours=CLOSE_DELAY_HOURS):
            return closed
        last_reading = self._saved.get("last_reading")
        if self._near(last_reading, prev_start) and self._when(last_reading) != prev_start:
            # continue exactly at the previous meter reading
            prev_start = self._when(last_reading)
            kwh = await self._change(prev_start, prev_end)
        else:
            kwh = await self._previous_kwh(start)
        if kwh is None:
            return closed
        history = await self._history(start)
        end_day = dt_util.as_local(prev_end).date().isoformat()
        if history and history[0]["date"] == end_day:
            history[0]["kwh"] = round(kwh, 1)
        else:
            history.insert(0, {"date": end_day, "kwh": round(kwh, 1)})
        ft_value = ft.get("value") or 0.0
        bill, profile = await self._bill(kwh, prev_start, prev_end, ft_value)
        snapshot = {
            **self._details(prev_start, prev_end, profile),
            "co2_kg": self._co2_kg(kwh, profile["co2"]),
            "cycle_start": prev_start.isoformat(),
            "cycle_end": prev_end.isoformat(),
            "reading": "automatic",
            "kwh": round(kwh, 3),
            "ft": ft.get("value") or 0.0,
            "ft_period": ft.get("period"),
            "tariff": self.tariff_name,
            "bill": bill,
            "daily": await self._daily(prev_start, prev_end),
            "history": history[:6],
            "closed_at": now.isoformat(),
            "before_kwh": closed.get("kwh") if closed else None,
            "before_total": closed["bill"]["total"] if closed else None,
        }
        first_run = "closed" not in self._saved
        self._saved["closed"] = snapshot
        self._saved["last_reading"] = prev_end.isoformat()
        self._archive(snapshot)
        await self._save()
        if not first_run:  # no report for a cycle that ended before the integration was set up
            self.hass.bus.async_fire(
                EVENT_CYCLE_CLOSED,
                {
                    "entry_id": self.config_entry.entry_id,
                    "name": self.title,
                    "cycle_start": snapshot["cycle_start"],
                    "cycle_end": snapshot["cycle_end"],
                    "kwh": snapshot["kwh"],
                    "total": snapshot["bill"]["total"],
                    "currency": self.currency,
                },
            )
            _LOGGER.info("Billing cycle %s closed: %s kWh, %s %s", key, snapshot["kwh"], snapshot["bill"]["total"], self.currency)
        return snapshot

    async def async_meter_reading(self, when: datetime | None = None, utility_kwh: float | None = None) -> dict[str, Any]:
        """Close the billing cycle at the utility's meter reading (date and time printed on the bill).

        The cycle runs from the previous reading to `when`; the energy comes from the long-term statistics
        (5-minute precision for recent days). `utility_kwh` - the consumption printed on the bill - makes the
        bill match the paper bill exactly and is compared with the Home Assistant meter.
        """
        when = dt_util.as_local(when or dt_util.now())
        if when > dt_util.now() + timedelta(minutes=5):
            raise ValueError("the meter reading lies in the future")
        last = self._when(self._saved.get("last_reading"))
        if last and self._full_cycle(when - last):
            start = last
        else:
            start = cycle_bounds(when - timedelta(days=3), self.reset_day, self.months, self.anchor)[0]
        ha_kwh = await self._change(start, when)
        if ha_kwh is None and utility_kwh is None:
            raise ValueError("no statistics for the energy meter in this period - enter the consumption from the bill")
        kwh = float(utility_kwh) if utility_kwh is not None else ha_kwh
        ft = self._ft()
        closed = self._saved.get("closed")
        if closed and self._near(closed.get("cycle_end"), when):
            # replaces the automatic close of the same cycle - keep its comparison values
            before_kwh, before_total = closed.get("before_kwh"), closed.get("before_total")
        else:
            before_kwh = closed.get("kwh") if closed else None
            before_total = closed["bill"]["total"] if closed else None
        history = await self._history(start)
        history.insert(0, {"date": when.date().isoformat(), "kwh": round(kwh, 1)})
        bill, profile = await self._bill(kwh, start, when, ft.get("value") or 0.0)
        snapshot = {
            **self._details(start, when, profile),
            "co2_kg": self._co2_kg(kwh, profile["co2"]),
            "cycle_start": start.isoformat(),
            "cycle_end": when.isoformat(),
            "reading": "meter",
            "kwh": round(kwh, 3),
            "ha_kwh": None if ha_kwh is None else round(ha_kwh, 3),
            "utility_kwh": None if utility_kwh is None else round(float(utility_kwh), 3),
            "ft": ft.get("value") or 0.0,
            "ft_period": ft.get("period"),
            "tariff": self.tariff_name,
            "bill": bill,
            "daily": await self._daily(start, when),
            "history": history[:6],
            "closed_at": dt_util.now().isoformat(),
            "before_kwh": before_kwh,
            "before_total": before_total,
        }
        self._saved["closed"] = snapshot
        self._saved["last_reading"] = when.isoformat()
        self._archive(snapshot)
        await self._save()
        self.hass.bus.async_fire(
            EVENT_CYCLE_CLOSED,
            {
                "entry_id": self.config_entry.entry_id,
                "name": self.title,
                "cycle_start": snapshot["cycle_start"],
                "cycle_end": snapshot["cycle_end"],
                "kwh": snapshot["kwh"],
                "total": snapshot["bill"]["total"],
                "currency": self.currency,
                "reading": "meter",
            },
        )
        _LOGGER.info("Meter reading %s: %s kWh, %s %s", snapshot["cycle_end"], snapshot["kwh"], snapshot["bill"]["total"], self.currency)
        await self.async_request_refresh()
        return snapshot

    async def _usages(
        self, kwh: float, fc: dict[str, Any], start: datetime, end: datetime, now: datetime, ft: float, profile: dict[str, Any]
    ) -> tuple[Usage, Usage]:
        """Usage so far and usage expected at the end of the cycle."""
        windows = self.contract.windows
        so_far = dict(profile["window_kwh"])
        total = dict(so_far)
        if windows:
            known = sum(so_far.values())
            if known > 0:
                so_far = {i: v * kwh / known for i, v in so_far.items()}
            else:
                so_far = {self.contract.window_index(now): kwh}
            # the remaining days follow the habits of the last weeks
            recent = await self._hourly(self.source, "change", dt_util.start_of_local_day(now) - timedelta(days=PROFILE_DAYS), now)
            shares = split_windows([(w, max(0.0, v)) for w, v in recent], windows, self.contract.holidays)
            base = sum(shares.values())
            rest = max(0.0, fc["kwh"] - kwh)
            if base <= 0:
                shares, base = so_far, sum(so_far.values()) or 1.0
            total = {i: so_far.get(i, 0.0) + rest * shares.get(i, 0.0) / base for i in {*so_far, *shares}}
        elapsed, remaining = fc["days_elapsed"], fc["days_remaining"]
        export = profile["export"]
        more = export / elapsed * remaining if elapsed >= 1 else 0.0
        begun = min(math.floor(elapsed) + 1, round(fc["days_total"]))
        usage = Usage(kwh, start, end, begun, ft, export, so_far, profile["peak_kw"], profile["price"], now)
        expected = Usage(
            fc["kwh"], start, end, round(fc["days_total"]), ft, export + more, total, profile["peak_kw"], profile["price"], now
        )
        return usage, expected

    def _budget(self, bill: dict[str, Any], fbill: dict[str, Any]) -> dict[str, Any] | None:
        if not self.budget:
            return None
        return {
            "amount": self.budget,
            "used_percent": round(bill["total"] / self.budget * 100, 1),
            "forecast_percent": round(fbill["total"] / self.budget * 100, 1),
            "remaining": round(self.budget - bill["total"], 2),
            "exceeded": fbill["total"] > self.budget,
        }

    def _advance(self, fbill: dict[str, Any]) -> dict[str, Any] | None:
        if not self.advance:
            return None
        paid = round(self.advance * self.months, 2)
        return {"monthly": self.advance, "paid": paid, "balance": round(paid - fbill["total"], 2)}

    def _solar(self, bill: dict[str, Any], fbill: dict[str, Any]) -> dict[str, Any] | None:
        if not self.export_entity:
            return None
        return {
            "export_kwh": round(bill["export_kwh"], 2),
            "credit": round(bill["solar"] + bill["solar_saving"], 2),
            "forecast_kwh": round(fbill["export_kwh"], 2),
            "forecast_credit": round(fbill["solar"] + fbill["solar_saving"], 2),
            "net_metering": self.contract.net_metering,
        }

    def _co2(self, kwh: float, expected: float, factor: float | None) -> dict[str, Any] | None:
        if factor is None or not self.has_co2:
            return None
        return {"kg": self._co2_kg(kwh, factor), "forecast_kg": self._co2_kg(expected, factor), "factor": round(factor, 1)}

    async def _announce(self, start: datetime, bill: dict[str, Any], fbill: dict[str, Any]) -> None:
        """Fire the events for a new tier and an exceeded budget once per cycle."""
        key = start.isoformat()
        marks = self._saved.get("marks") or {}
        fresh = marks.get("cycle") != key
        tier = bill["current_tier"]
        new = {"cycle": key, "tier": tier if fresh else max(tier, marks.get("tier", 1)), "budget": not fresh and bool(marks.get("budget"))}
        base = {"entry_id": self.config_entry.entry_id, "name": self.title, "currency": self.currency}
        if not fresh and tier > marks.get("tier", 1):
            self.hass.bus.async_fire(
                EVENT_TIER_REACHED,
                {**base, "tier": tier, "tier_count": bill["tier_count"], "marginal_price": bill["marginal_price"], "kwh": bill["kwh"]},
            )
        # the first days of a cycle are too uncertain for an alarm
        if self.budget and fbill["total"] > self.budget and not new["budget"] and (
            bill["total"] > self.budget or dt_util.now() - start > timedelta(days=3)
        ):
            new["budget"] = True
            self.hass.bus.async_fire(
                EVENT_BUDGET_EXCEEDED,
                {**base, "budget": self.budget, "forecast": fbill["total"], "total": bill["total"]},
            )
        if new != marks:
            self._saved["marks"] = new
            await self._save()

    # ------------------------------------------------------------------ simulations for the actions

    async def simulate(
        self, contract: Contract, which: str, kwh: float | None = None, export: float | None = None
    ) -> dict[str, Any]:
        """Bill of the running cycle ('current', at its end) or the finished one for another contract or consumption."""
        usage = self._expected
        now = dt_util.now()
        habits = (dt_util.start_of_local_day(now) - timedelta(days=PROFILE_DAYS), now)
        period = habits
        if which == "previous":
            closed = (self.data or {}).get("previous")
            if not closed:
                raise ValueError("there is no finished billing cycle yet")
            start, end = self._when(closed["cycle_start"]), self._when(closed["cycle_end"])
            period = (start, end)
            usage = (await self._finished(closed["kwh"], start, end, closed.get("ft") or 0.0))[0]
        if kwh is not None:
            usage = replace(usage, kwh=kwh)
        if export is not None:
            usage = replace(usage, export_kwh=export)
        if contract is not self.contract:
            shares: dict[int | None, float] = {}
            if contract.windows:
                contract = await self.with_holidays(contract)
                # the real hours of the finished cycle; the running one follows the habits of the last weeks
                hours = await self._hours(*period) or await self._hours(*habits)
                shares = split_windows(hours, contract.windows, contract.holidays)
            usage = replace(usage, window_kwh=shares, ft=self._surcharge(contract, usage.ft))
        return contract.bill(usage)

    @property
    def expected(self) -> Usage:
        """Usage expected at the end of the running cycle."""
        return self._expected

    # ------------------------------------------------------------------ update

    async def _async_update_data(self) -> dict[str, Any]:
        meter = self._meter_kwh()
        self._check_meter()
        if meter is None:
            if self.data:
                return self.data
            raise UpdateFailed(f"{self.source} has no numeric value yet")

        self.contract = await self.with_holidays(self.contract)
        now = dt_util.now()
        start, end = cycle_bounds(now, self.reset_day, self.months, self.anchor)
        kwh = await self._cycle_kwh(meter, start, now)
        ft_info = self._ft()
        ft = ft_info["value"] or 0.0

        daily = await self._daily(start, end)
        today = now.date().isoformat()
        full_days = [d for d in daily if d["date"] != today]
        if self.meter_type == METER_CYCLE or daily:
            # today = live meter minus the finished days (statistics lag behind the meter)
            today_kwh = max(0.0, kwh - sum(d["kwh"] for d in full_days))
            daily = [*full_days, {"date": today, "kwh": round(today_kwh, 3)}]
        recent = full_days[-RECENT_DAYS:]
        recent_daily = sum(d["kwh"] for d in recent) / len(recent) if len(recent) >= 2 else None

        closed = await self._closed_cycle(start, now, ft_info)
        prev_start, prev_end = previous_cycle(start, self.reset_day, self.months, self.anchor)
        if closed and (closed.get("cycle_start") == prev_start.isoformat() or self._covers(closed, start)):
            previous = closed
        else:
            prev_kwh = await self._previous_kwh(start)
            previous = None
            if prev_kwh:
                prev_bill, prev_profile = await self._bill(prev_kwh, prev_start, prev_end, ft)
                previous = {
                    **self._details(prev_start, prev_end, prev_profile),
                    "co2_kg": self._co2_kg(prev_kwh, prev_profile["co2"]),
                    "cycle_start": prev_start.isoformat(),
                    "cycle_end": prev_end.isoformat(),
                    "kwh": round(prev_kwh, 3),
                    "ft": ft,
                    "ft_period": ft_info.get("period"),
                    "tariff": self.tariff_name,
                    "bill": prev_bill,
                    "daily": [],
                }
        prev_days = (prev_end - prev_start).total_seconds() / 86400
        fallback = previous["kwh"] / prev_days if previous and prev_days > 0 else None

        fc = forecast_kwh(kwh, start, end, now, recent_daily, fallback)
        profile = await self._profile(start, now)
        usage, expected = await self._usages(kwh, fc, start, end, now, ft, profile)
        bill = self.contract.bill(usage)
        fbill = self.contract.bill(expected)
        live_price = self._entity_price()
        if self.contract.dynamic and live_price is not None:
            next_kwh = self.contract.bill(Usage(0, start, end, 0, ft, price=live_price, now=now))["marginal_price"]
            bill["marginal_price"] = fbill["marginal_price"] = next_kwh
        self._usage = usage
        self._expected = expected
        last_year = await self._last_year(start, ft)
        await self._announce(start, bill, fbill)
        bills, tariff_check = await self._review(start, ft)

        hist_key = start.isoformat()
        if not self._hist_cache or self._hist_cache[0] != hist_key:
            self._hist_cache = (hist_key, await self._history(start, 5))
        history = [
            {"date": dt_util.as_local(end).date().isoformat(), "kwh": round(kwh, 1), "running": True},
            *self._hist_cache[1],
        ]

        rate = bill["tiers"][bill["current_tier"] - 1]["rate"]
        plan = self.contract.day_plan(now, rate)
        minute = now.hour * 60 + now.minute
        segment = next((p for p in plan if p["from"] <= minute < p["to"]), None)
        window_level = segment["level"] if segment else None
        window_name = segment["name"] if segment else None

        return {
            "name": self.title,
            "tariff": self.tariff_name,
            "tariff_key": self.tariff_key,
            "currency": self.currency,
            "symbol": self.symbol,
            "ft": ft,
            "ft_period": ft_info.get("period"),
            "ft_info": ft_info,
            "decimals": self.contract.decimals,
            "service_fee": self.contract.service_fee * self.months,
            "vat": self.contract.vat_for(end),
            "levy": self.contract.levy,
            "rebate": self.contract.rebate,
            "season": self.contract.in_season(start, end),
            "dynamic": self.contract.dynamic,
            "live_price": live_price,
            "tiers": self._steps(start, end, usage.price),
            "plan": plan,
            "window": window_name,
            "window_level": window_level,
            "budget": self._budget(bill, fbill),
            "advance": self._advance(fbill),
            "solar": self._solar(bill, fbill),
            "co2": self._co2(kwh, fc["kwh"], profile["co2"]),
            "last_year": last_year,
            "bills": bills,
            "tariff_check": tariff_check,
            "appliances": await self._appliance_costs(start, now, kwh, bill, fbill),
            "tip": saving_tip(self.contract, expected, kwh, fc["days_remaining"], self.budget),
            "cycle_start": start.isoformat(),
            "cycle_end": end.isoformat(),
            "kwh": round(kwh, 3),
            "bill": bill,
            "forecast": fc,
            "forecast_bill": fbill,
            "previous_kwh": previous["kwh"] if previous else None,
            "previous_total": previous["bill"]["total"] if previous else None,
            "previous": previous,
            "history": history,
            "days_to_next_tier": days_until(bill["kwh_to_next_tier"], fc["daily_rate"]),
            "recent_daily": None if recent_daily is None else round(recent_daily, 3),
            "daily": daily,
            "updated": now.isoformat(),
        }
