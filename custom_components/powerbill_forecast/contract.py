"""The electricity contract: configured options and preset values as one object (no Home Assistant imports)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .tariff import (
    BASIS_CYCLE,
    BASIS_DAY,
    BASIS_MONTH,
    INF,
    MODE_PROGRESSIVE,
    PRESETS,
    Preset,
    Tier,
    Window,
    compute_bill,
    money_decimals,
    parse_months,
    parse_tiers,
    parse_windows,
    scale_tiers,
    window_at,
)

DEFAULT_PRESET = "pea_1_2"


def number(value: Any) -> float | None:
    """A finite float or None."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if abs(result) != INF and result == result else None


@dataclass(frozen=True)
class Usage:
    """Everything measured (or expected) in one billing cycle."""

    kwh: float
    start: datetime
    end: datetime
    days: float  # days to charge the daily fee for
    ft: float = 0.0
    export_kwh: float = 0.0
    window_kwh: dict[int | None, float] = field(default_factory=dict)
    peak_kw: float = 0.0
    price: float | None = None  # average energy price of a dynamic tariff
    now: datetime | None = None  # local time for the price of the next kWh


@dataclass(frozen=True)
class Contract:
    """Prices and rules of one tariff."""

    key: str
    name: str
    currency: str
    tiers: tuple[Tier, ...]
    basis: str
    mode: str
    season_tiers: tuple[Tier, ...]
    season_months: frozenset[int]
    windows: tuple[Window, ...]
    service_fee: float  # per month
    daily_fee: float
    surcharge: float
    vat: float | None  # None: the preset decides (it may change on a date)
    levy: float
    levy_vat: bool
    rebate: float
    credit: float
    minimum: float
    demand_rate: float
    feed_in: float
    net_metering: bool
    cycle_months: int
    dynamic: bool
    preset: Preset

    @classmethod
    def from_options(cls, opts: dict[str, Any], default_currency: str = "") -> Contract:
        """Build the contract; raises ValueError when a tariff text cannot be read."""
        key = opts.get("tariff") or DEFAULT_PRESET
        preset = PRESETS.get(key, PRESETS[DEFAULT_PRESET])
        custom = key == "custom"

        def pick(option: str, fallback: float) -> float:
            value = number(opts.get(option))
            return fallback if value is None else value

        def text(option: str) -> str:
            return str(opts.get(option) or "").strip() if custom else ""

        currency = str(opts.get("currency") or preset.currency or default_currency or "").upper()
        return cls(
            key=key,
            name=str(opts.get("tariff_name") or preset.name),
            currency=currency,
            tiers=parse_tiers(text("tiers")) if text("tiers") else preset.tiers,
            basis=(opts.get("tier_basis") or BASIS_CYCLE) if custom else preset.basis,
            mode=(opts.get("tier_mode") or MODE_PROGRESSIVE) if custom else preset.mode,
            season_tiers=parse_tiers(text("season_tiers")) if text("season_tiers") else preset.season_tiers,
            season_months=parse_months(text("season_months")) if text("season_months") else preset.season_months,
            windows=parse_windows(text("windows")) if text("windows") else preset.windows,
            service_fee=pick("service_fee", preset.service_fee),
            daily_fee=pick("daily_fee", preset.daily_fee),
            surcharge=pick("surcharge", preset.surcharge),
            vat=number(opts.get("vat")),
            levy=pick("levy", preset.levy),
            levy_vat=preset.levy_vat,
            rebate=pick("rebate", preset.rebate),
            credit=pick("credit", 0.0),
            minimum=pick("minimum", preset.minimum),
            demand_rate=pick("demand_rate", 0.0),
            feed_in=pick("feed_in", 0.0),
            net_metering=bool(opts.get("net_metering")),
            cycle_months=int(pick("cycle_months", preset.cycle_months)),
            dynamic=custom and bool(opts.get("price_entity")),
            preset=preset,
        )

    @property
    def decimals(self) -> int:
        return money_decimals(self.currency)

    def available_for(self, kwh: float, months: int) -> bool:
        """False when the utility does not offer this tariff for such a high consumption."""
        limit = self.preset.max_month_kwh
        return limit is None or kwh / max(1, months) <= limit

    def vat_for(self, end: datetime) -> float:
        """VAT of a cycle; a changed rate counts from the first cycle that ends after the change."""
        return self.preset.vat_on(end.date()) if self.vat is None else self.vat

    def in_season(self, start: datetime, end: datetime) -> bool:
        """The month in the middle of the cycle decides about the seasonal prices."""
        return bool(self.season_tiers) and (start + (end - start) / 2).month in self.season_months

    def tiers_for(self, start: datetime, end: datetime, price: float | None = None) -> tuple[Tier, ...]:
        """The price steps of one cycle with the limits for the whole cycle."""
        if self.dynamic:
            return (Tier(INF, 0.0 if price is None else price),)
        tiers = self.season_tiers if self.in_season(start, end) else self.tiers
        if self.basis == BASIS_DAY:
            return scale_tiers(tiers, round((end - start).total_seconds() / 86400) or 1)
        if self.basis == BASIS_MONTH:
            return scale_tiers(tiers, self.cycle_months)
        return tiers

    def bill(self, usage: Usage) -> dict[str, Any]:
        """The complete bill for this usage."""
        return compute_bill(
            usage.kwh,
            self.tiers_for(usage.start, usage.end, usage.price),
            usage.ft,
            self.service_fee * self.cycle_months,
            self.vat_for(usage.end),
            mode=self.mode,
            windows=self.windows,
            window_kwh=usage.window_kwh,
            window_now=window_at(usage.now, self.windows) if usage.now and self.windows else None,
            daily_fee=self.daily_fee,
            days=usage.days,
            demand_rate=self.demand_rate,
            peak_kw=usage.peak_kw,
            levy=self.levy,
            levy_vat=self.levy_vat,
            rebate=self.rebate,
            credit=self.credit,
            export_kwh=usage.export_kwh,
            feed_in=self.feed_in,
            net_metering=self.net_metering,
            minimum=self.minimum,
            decimals=self.decimals,
        )

    def window_price(self, index: int | None, tier_rate: float) -> float:
        """Energy price per kWh in a window (None = outside all windows)."""
        if index is None:
            return tier_rate
        window = self.windows[index]
        return tier_rate + window.price if window.adjust else window.price

    def day_plan(self, day: datetime, tier_rate: float) -> list[dict[str, Any]]:
        """The 24 hours of a day as price segments with a level 0 (cheap) to 2 (expensive)."""
        if not self.windows:
            return []
        prices = sorted({round(self.window_price(i, tier_rate), 6) for i in [None, *range(len(self.windows))]})
        segments: list[dict[str, Any]] = []
        for q in range(96):
            moment = day.replace(hour=q // 4, minute=q % 4 * 15, second=0, microsecond=0)
            index = window_at(moment, self.windows)
            if segments and segments[-1]["index"] == index:
                segments[-1]["to"] = (q + 1) * 15
                continue
            price = round(self.window_price(index, tier_rate), 6)
            rank = prices.index(price)
            level = 0 if rank == 0 else 2 if rank == len(prices) - 1 else 1
            name = None if index is None else self.windows[index].name
            segments.append({"from": q * 15, "to": (q + 1) * 15, "index": index, "name": name, "price": price, "level": level})
        return segments

    def tax_factor(self, end: datetime) -> float:
        """What VAT, levy and rebate make of one unit of money on the energy lines."""
        vat, levy, rebate = self.vat_for(end) / 100, self.levy / 100, self.rebate / 100
        return (1 + levy) * (1 + vat - rebate) if self.levy_vat else 1 + levy + vat - rebate

    def run_price(self, start: datetime, minutes: float, tier_rate: float) -> float:
        """Average energy price of a run that starts at `start`."""
        steps = max(1, round(minutes / 5))
        prices = (
            self.window_price(window_at(start + timedelta(minutes=5 * k), self.windows), tier_rate) for k in range(steps)
        )
        return sum(prices) / steps

    def cheapest_start(self, now: datetime, minutes: float, tier_rate: float) -> tuple[datetime, float]:
        """Best start in the next 24 hours for a run of `minutes`: (local start, average energy price)."""
        first = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
        starts = [now, *(first + timedelta(minutes=15 * k) for k in range(1, 96))]
        priced = [(round(self.run_price(start, minutes, tier_rate), 6), k) for k, start in enumerate(starts)]
        price, index = min(priced)
        return starts[index], price
