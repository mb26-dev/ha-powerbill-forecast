"""Pure tariff maths for Powerbill Forecast (no Home Assistant imports, unit-testable)."""

from __future__ import annotations

import calendar
import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from datetime import date, datetime, timedelta
from html import unescape as html_unescape

INF = float("inf")


@dataclass(frozen=True)
class Tier:
    """One step of a tariff: rate applies up to `limit` kWh; `fee` is a fixed charge once this step is reached."""

    limit: float  # cumulative upper bound in kWh, INF for the last step
    rate: float  # price per kWh
    fee: float = 0.0  # fixed charge of the highest step reached (e.g. Korea)


@dataclass(frozen=True)
class Window:
    """A time-of-use window: an absolute price or an adjustment on top of the tier price."""

    name: str
    price: float
    adjust: bool  # True: added to the tier price, False: replaces it
    days: frozenset[int]  # 0 = Monday
    months: frozenset[int]
    spans: tuple[tuple[int, int], ...]  # minutes of the day, start < end


BASIS_CYCLE = "cycle"  # tier limits count per billing cycle
BASIS_MONTH = "month"  # tier limits count per month (two-month bills double them)
BASIS_DAY = "day"  # tier limits count per day of the cycle
MODE_PROGRESSIVE = "progressive"  # every kWh is charged at the price of its own step
MODE_SLAB = "slab"  # all kWh are charged at the price of the step reached


@dataclass(frozen=True)
class Preset:
    """A ready-made tariff."""

    name: str
    tiers: tuple[Tier, ...]
    service_fee: float
    vat: float
    currency: str
    country: str = ""
    basis: str = BASIS_CYCLE
    mode: str = MODE_PROGRESSIVE
    season_tiers: tuple[Tier, ...] = ()
    season_months: frozenset[int] = frozenset()
    windows: tuple[Window, ...] = ()
    daily_fee: float = 0.0
    surcharge: float = 0.0  # per kWh, used when no own surcharge is configured
    levy: float = 0.0  # percent
    levy_vat: bool = True  # is VAT charged on the levy?
    levy_energy: bool = False  # the levy counts on the energy only, not on surcharge and fees
    levy_over: float = 0.0  # no levy up to this consumption per month
    relief_kwh: float = 0.0  # up to this consumption per month: no surcharge, no fee, and VAT only on the kWh above
    rebate: float = 0.0  # percent
    minimum: float = 0.0
    cycle_months: int = 1
    max_month_kwh: float | None = None  # the tariff is only available up to this consumption per month
    provider: str = ""  # tariffs of the same provider are alternatives for the tariff check
    holidays: str = ""  # country or region whose public holidays count as Sundays, e.g. TH or CA-ON
    valid_from: str = ""
    valid_until: str = ""
    vat_change: tuple[str, float] | None = None  # (first day, new VAT)

    def vat_on(self, day: date) -> float:
        """VAT that applies to a cycle that ends on `day`."""
        if self.vat_change and day.isoformat() >= self.vat_change[0]:
            return self.vat_change[1]
        return self.vat


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_ALL_DAYS = frozenset(range(7))
_ALL_MONTHS = frozenset(range(1, 13))
_SPAN = re.compile(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def _names(token: str, names: tuple[str, ...], base: int) -> frozenset[int] | None:
    """'mon-fri' or 'nov-apr' (may wrap around) as a set of numbers, None when it is another word."""
    ends = token.split("-")
    if not 1 <= len(ends) <= 2 or any(e not in names for e in ends):
        return None
    a, b = names.index(ends[0]), names.index(ends[-1])
    count = (b - a) % len(names) + 1
    return frozenset((a + k) % len(names) + base for k in range(count))


def parse_months(text: str) -> frozenset[int]:
    """'jun-sep' or 'jan, feb, 7' as month numbers."""
    months: set[int] = set()
    for token in re.split(r"[\s,;]+", text.strip().lower()):
        if not token:
            continue
        found = _names(token, _MONTHS, 1)
        if found is None:
            if not token.isdigit() or not 1 <= int(token) <= 12:
                raise ValueError("unknown month")
            found = frozenset({int(token)})
        months |= found
    return frozenset(months)


def parse_windows(text: str) -> tuple[Window, ...]:
    """Parse time-of-use windows, one per line (or separated by semicolons).

    `<name> [days] [months] <HH:MM-HH:MM>[, <HH:MM-HH:MM>] = <price>`, for example
    `Peak mon-fri nov-apr 07:00-11:00, 17:00-19:00 = 0.189`. A price with a sign (`+0.05`,
    `-0.05`) is added to the tier price, a plain price replaces it. The first match wins.
    """
    windows: list[Window] = []
    for line in (p.strip() for p in text.replace(";", "\n").split("\n")):
        if not line:
            continue
        head, sep, price = line.rpartition("=")
        price = price.strip()
        if not sep or not price:
            raise ValueError("price missing")
        value = float(price)
        if not math.isfinite(value):
            raise ValueError("price must be a number")
        spans: list[tuple[int, int]] = []
        for h1, m1, h2, m2 in _SPAN.findall(head):
            start, end = int(h1) * 60 + int(m1), int(h2) * 60 + int(m2)
            if start >= 1440 or end > 1440 or int(m1) > 59 or int(m2) > 59 or start == end:
                raise ValueError("invalid time")
            spans += [(start, end)] if start < end else [(start, 1440), (0, end)]
        days: frozenset[int] | None = None
        months: frozenset[int] | None = None
        words = []
        for token in re.split(r"[\s,]+", _SPAN.sub(" ", head)):
            low = token.lower()
            if not token:
                continue
            if low in ("weekday", "weekdays"):
                found = frozenset(range(5))
            elif low in ("weekend", "weekends"):
                found = frozenset({5, 6})
            else:
                found = _names(low, _DAYS, 0)
            if found is not None:
                days = (days or frozenset()) | found
                continue
            found = _names(low, _MONTHS, 1)
            if found is not None:
                months = (months or frozenset()) | found
                continue
            if ":" in token or re.fullmatch(r"\d+-\d+", token):
                raise ValueError("invalid time")
            words.append(token)
        windows.append(
            Window(
                " ".join(words)[:40] or f"Window {len(windows) + 1}",
                value,
                price[0] in "+-",
                days or _ALL_DAYS,
                months or _ALL_MONTHS,
                tuple(s for s in spans if s[0] < s[1]) or ((0, 1440),),
            )
        )
    if len(windows) > 12:
        raise ValueError("too many windows")
    return tuple(windows)


def window_at(when: datetime, windows: tuple[Window, ...], holidays: frozenset[date] = frozenset()) -> int | None:
    """Index of the window that is active at the local time `when`; public holidays count as Sundays."""
    minute = when.hour * 60 + when.minute
    weekday = 6 if holidays and when.date() in holidays else when.weekday()
    for i, w in enumerate(windows):
        if weekday in w.days and when.month in w.months and any(a <= minute < b for a, b in w.spans):
            return i
    return None


def split_windows(
    hours: list[tuple[datetime, float]], windows: tuple[Window, ...], holidays: frozenset[date] = frozenset()
) -> dict[int | None, float]:
    """Distribute hourly energy (local start of the hour, kWh) over the windows, in quarter hours."""
    out: dict[int | None, float] = {}
    for start, kwh in hours:
        for q in range(4):
            idx = window_at(start + timedelta(minutes=15 * q), windows, holidays)
            out[idx] = out.get(idx, 0.0) + kwh / 4
    return out


# Thailand uses one national residential tariff for PEA and MEA.
# Progressive rates of the ERC, valid from the September 2026 bills (first 200 kWh at 3.00 THB).
_TH_SMALL = (
    Tier(15, 2.3488),
    Tier(25, 2.9882),
    Tier(200, 3.0000),
    Tier(400, 4.1584),
    Tier(INF, 4.3583),
)
_TH_LARGE = (Tier(200, 3.0000), Tier(400, 4.1584), Tier(INF, 4.3583))


def _t(text: str) -> tuple[Tier, ...]:
    return parse_tiers(text)


def _tepco(amps: int, fee: float) -> Preset:
    # Tokyo, Meter-Lighting B from 1 November 2026; prices include consumption tax, fuel adjustment and levy extra
    return Preset(
        f"TEPCO Meter-Lighting B {amps} A", _t("120=29.85, 300=36.45, *=40.54"), fee, 0.0, "JPY", "JP",
        minimum=368.64, valid_from="2026-11-01",
    )


def _tnb(price: float) -> tuple[Tier, ...]:
    """TNB: energy, capacity and network charge minus the Energy Efficiency Incentive of the whole month's band."""
    incentive = {
        200: 25.0, 250: 24.5, 300: 22.5, 350: 21.0, 400: 17.0, 450: 14.5, 500: 12.0, 550: 10.5, 600: 9.0, 650: 7.5,
        700: 5.5, 750: 4.5, 800: 4.0, 850: 2.5, 900: 1.0, 1000: 0.5, 1500: 0.0,
    }
    tiers = [Tier(limit, round(price - sen / 100, 4)) for limit, sen in incentive.items()]
    return (*tiers, Tier(INF, round(price + 0.10, 4)))


def _presets() -> dict[str, Preset]:
    th = {"country": "TH", "valid_from": "2026-09-01"}
    pea, mea = {**th, "provider": "pea"}, {**th, "provider": "mea"}
    # residential time-of-use below 22 kV (PEA 1.2) and below 12 kV (MEA 1.3): the same prices everywhere
    th_tou = {"windows": parse_windows("Peak mon-fri 09:00-22:00 = 5.7982"), "holidays": "TH"}
    on = {"country": "CA", "provider": "ontario", "rebate": 15.7, "valid_from": "2026-11-01", "valid_until": "2027-10-31"}
    fr = {"country": "FR", "valid_from": "2026-08-01"}  # prices include all taxes
    creuses = parse_windows("Heures creuses 22:00-06:00 = 0.1589")
    us = {"country": "US", "provider": "pge", "daily_fee": 0.79343, "valid_from": "2026-06-01"}
    # Peninsular Malaysia; the fuel adjustment (AFA) changes every month: 3.79 sen in December 2026
    tnb = {
        "country": "MY", "provider": "tnb", "basis": BASIS_MONTH, "mode": MODE_SLAB, "surcharge": 0.0379, "relief_kwh": 600,
        "levy": 1.6, "levy_vat": False, "levy_energy": True, "levy_over": 300, "valid_from": "2027-01-01",
    }
    return {
        "pea_1_1": Preset("PEA 1.1.1 Residential (up to 150 kWh/month)", _TH_SMALL, 8.19, 7.0, "THB", max_month_kwh=150, **pea),
        "pea_1_2": Preset("PEA 1.1.2 Residential (over 150 kWh/month)", _TH_LARGE, 24.62, 7.0, "THB", **pea),
        "mea_1_1": Preset("MEA 1.1 Residential (up to 150 kWh/month)", _TH_SMALL, 8.19, 7.0, "THB", max_month_kwh=150, **mea),
        "mea_1_2": Preset("MEA 1.2 Residential (over 150 kWh/month)", _TH_LARGE, 24.62, 7.0, "THB", **mea),
        "pea_tou": Preset("PEA 1.2 Residential time-of-use", _t("2.6369"), 24.62, 7.0, "THB", **th_tou, **pea),
        "mea_tou": Preset("MEA 1.3 Residential time-of-use", _t("2.6369"), 24.62, 7.0, "THB", **th_tou, **mea),
        "vn_evn": Preset(
            "EVN Residential", _t("100=1901, 200=2289, 400=2894, 700=3456, *=3844"), 0.0, 8.0, "VND", "VN",
            valid_from="2026-11-01", valid_until="2027-03-31", vat_change=("2027-01-01", 10.0),
        ),
        "tw_taipower": Preset(
            "Taipower Residential", _t("120=1.78, 330=2.26, 500=3.13, 700=4.24, 1000=5.27, *=7.03"), 0.0, 0.0, "TWD", "TW",
            basis=BASIS_MONTH, cycle_months=2, valid_from="2025-10-01",
            season_tiers=_t("120=1.78, 330=2.55, 500=3.80, 700=5.14, 1000=6.44, *=8.86"), season_months=parse_months("jun-sep"),
        ),
        "kr_kepco": Preset(
            "KEPCO Residential low voltage", _t("200=120.0|910, 400=214.6|1600, *=307.3|7300"), 0.0, 10.0, "KRW", "KR",
            season_tiers=_t("300=120.0|910, 450=214.6|1600, *=307.3|7300"), season_months=parse_months("jul-aug"),
            surcharge=14.0, levy=2.7, levy_vat=False, valid_from="2023-05-16",
        ),
        "jp_tepco_30": _tepco(30, 1176.18),
        "jp_tepco_40": _tepco(40, 1568.24),
        "jp_tepco_50": _tepco(50, 1960.30),
        "jp_tepco_60": _tepco(60, 2352.36),
        "id_r1": Preset("PLN R-1 1300-2200 VA", _t("1444.70"), 0.0, 0.0, "IDR", "ID", valid_from="2026-10-01"),
        "id_r2": Preset("PLN R-2 / R-3 from 3500 VA", _t("1699.53"), 0.0, 0.0, "IDR", "ID", valid_from="2026-10-01"),
        "ca_qc_d": Preset(
            "Hydro-Quebec Rate D", _t("40=0.07065, *=0.11142"), 0.0, 14.975, "CAD", "CA",
            basis=BASIS_DAY, daily_fee=0.46154, cycle_months=2, valid_from="2026-04-01", valid_until="2027-03-31",
        ),
        "ca_bc_tiered": Preset(
            "BC Hydro Residential tiered", _t("22.1918=0.1187, *=0.1408"), 0.0, 5.0, "CAD", "CA",
            basis=BASIS_DAY, daily_fee=0.2344, cycle_months=2, valid_from="2026-04-01", valid_until="2027-03-31",
        ),
        "ca_on_tiered": Preset(
            "Ontario RPP tiered", _t("1000=0.112, *=0.132"), 0.0, 13.0, "CAD",
            season_tiers=_t("600=0.112, *=0.132"), season_months=parse_months("may-oct"), basis=BASIS_MONTH, **on,
        ),
        "ca_on_tou": Preset(
            "Ontario RPP time-of-use", _t("0.091"), 0.0, 13.0, "CAD",
            windows=parse_windows(
                "On-peak mon-fri nov-apr 07:00-11:00, 17:00-19:00 = 0.189\n"
                "Mid-peak mon-fri nov-apr 11:00-17:00 = 0.146\n"
                "On-peak mon-fri may-oct 11:00-17:00 = 0.189\n"
                "Mid-peak mon-fri may-oct 07:00-11:00, 17:00-19:00 = 0.146"
            ), holidays="CA-ON", **on,
        ),
        "za_capetown": Preset(
            "City of Cape Town Domestic", _t("600=3.5982, *=4.2948"), 0.0, 15.0, "ZAR", "ZA",
            basis=BASIS_MONTH, daily_fee=2.14, valid_from="2026-07-01", valid_until="2027-06-30",
        ),
        "fr_base": Preset("EDF Tarif Bleu Base 6 kVA", _t("0.2001"), 15.86, 0.0, "EUR", provider="edf6", **fr),
        "fr_hc": Preset("EDF Tarif Bleu Heures Creuses 6 kVA", _t("0.2142"), 15.86, 0.0, "EUR", windows=creuses, provider="edf6", **fr),
        "fr_hc_9": Preset("EDF Tarif Bleu Heures Creuses 9 kVA", _t("0.2142"), 19.88, 0.0, "EUR", windows=creuses, provider="edf9", **fr),
        "gb_cap": Preset(
            "Ofgem price cap, average Jan-Mar 2027", _t("0.3269"), 0.0, 0.0, "GBP", "GB",
            daily_fee=0.5477, valid_from="2027-01-01", valid_until="2027-03-31",
        ),
        "us_pge_elec": Preset(
            "PG&E E-ELEC", _t("0.285"), 0.0, 0.0, "USD",
            windows=parse_windows(
                "Summer peak jun-sep 16:00-21:00 = 0.552\n"
                "Summer part-peak jun-sep 15:00-16:00, 21:00-24:00 = 0.390\n"
                "Summer off-peak jun-sep = 0.334\n"
                "Winter peak oct-may 16:00-21:00 = 0.321\n"
                "Winter part-peak oct-may 15:00-16:00, 21:00-24:00 = 0.299"
            ), **us,
        ),
        "us_pge_ev2": Preset(
            "PG&E EV2-A", _t("0.226"), 0.0, 0.0, "USD",
            windows=parse_windows(
                "Summer peak jun-sep 16:00-21:00 = 0.538\n"
                "Summer part-peak jun-sep 15:00-16:00, 21:00-24:00 = 0.428\n"
                "Winter peak oct-may 16:00-21:00 = 0.411\n"
                "Winter part-peak oct-may 15:00-16:00, 21:00-24:00 = 0.394"
            ), **us,
        ),
        "my_tnb": Preset("TNB Domestic General", _tnb(0.4443), 10.0, 8.0, "MYR", **tnb),
        "my_tnb_tou": Preset(
            "TNB Domestic time-of-use", _tnb(0.4183), 10.0, 8.0, "MYR",
            windows=parse_windows("Peak mon-fri 14:00-22:00 = +0.0409"), holidays="MY", **tnb,
        ),
        "in_msedcl": Preset(
            "MSEDCL LT I(B) Residential, Maharashtra", _t("100=5.56, 300=12.40, 500=16.64, *=19.13"), 130.0, 16.0, "INR", "IN",
            basis=BASIS_MONTH, valid_from="2026-04-01", valid_until="2027-03-31",
        ),
        "custom": Preset("Custom tariff", (Tier(INF, 0.30),), 0.0, 0.0, ""),
    }


CURRENCY_SYMBOLS = {
    "THB": "฿", "EUR": "€", "USD": "$", "GBP": "£", "JPY": "¥", "CNY": "¥", "INR": "₹",
    "PHP": "₱", "VND": "₫", "KRW": "₩", "IDR": "Rp", "MYR": "RM", "SGD": "S$", "AUD": "A$",
    "CAD": "C$", "CHF": "CHF", "ZAR": "R", "BRL": "R$", "MXN": "$", "PKR": "₨", "LKR": "Rs",
    "TWD": "NT$", "PLN": "zł", "SEK": "kr", "NOK": "kr", "DKK": "kr", "CZK": "Kč", "HUF": "Ft",
    "TRY": "₺", "ILS": "₪", "UAH": "₴", "NZD": "NZ$", "HKD": "HK$", "BDT": "৳", "NGN": "₦",
    "RON": "lei", "BGN": "лв", "ISK": "kr", "CLP": "$", "COP": "$", "ARS": "$", "PEN": "S/", "EGP": "E£",
}

# amounts on a bill have no minor unit in these currencies
ZERO_DECIMALS = frozenset({"JPY", "KRW", "VND", "IDR", "TWD", "HUF", "CLP", "COP", "ISK"})


def money_decimals(currency: str) -> int:
    """Digits after the decimal point on a bill in this currency."""
    return 0 if currency in ZERO_DECIMALS else 2


def parse_tiers(text: str) -> tuple[Tier, ...]:
    """Parse '150=3.2484, 400=4.2218, *=4.4217' into tiers.

    Each entry is `<upper kWh>=<price>`; the last entry may use `*` (or be a bare price) for
    "everything above". `<price>|<fee>` adds a fixed charge once the step is reached.
    Separators: comma, semicolon or new line.
    """
    tiers: list[Tier] = []
    raw = [p.strip() for p in text.replace(";", ",").replace("\n", ",").split(",")]
    for part in (p for p in raw if p):
        if "=" in part:
            lim_s, rate_s = (x.strip() for x in part.split("=", 1))
        else:
            lim_s, rate_s = "*", part
        limit = INF if lim_s in ("*", "", "inf", "max") else float(lim_s)
        rate_s, _, fee_s = rate_s.partition("|")
        tier = Tier(limit, float(rate_s), float(fee_s) if fee_s.strip() else 0.0)
        if math.isnan(limit) or not math.isfinite(tier.rate) or not math.isfinite(tier.fee):
            raise ValueError("not a number")
        tiers.append(tier)
    if not tiers:
        raise ValueError("no tiers")
    if len(tiers) > 20:
        raise ValueError("too many tiers")
    tiers.sort(key=lambda t: t.limit)
    if any(a.limit >= b.limit for a, b in zip(tiers, tiers[1:], strict=False)):
        raise ValueError("tier limits must be unique")
    if tiers[0].limit <= 0:
        raise ValueError("tier limits must be positive")
    if tiers[-1].limit != INF:
        tiers.append(Tier(INF, tiers[-1].rate, tiers[-1].fee))
    return tuple(tiers)


def parse_offers(text: str) -> tuple[tuple[str, tuple[Tier, ...], float, tuple[Window, ...]], ...]:
    """Other contracts for the tariff check, one per line: `<name> | <price or tiers> | <monthly fee> | <windows>`.

    The monthly fee and the windows are optional; several windows are separated by semicolons.
    """
    offers = []
    for line in (p.strip() for p in text.split("\n")):
        if not line:
            continue
        name, *rest = (p.strip() for p in line.split("|"))
        if not name or not rest or not rest[0] or len(rest) > 3:
            raise ValueError("offer needs a name and a price")
        fee = float(rest[1]) if len(rest) > 1 and rest[1] else 0.0
        if not math.isfinite(fee):
            raise ValueError("not a number")
        offers.append((name[:60], parse_tiers(rest[0]), fee, parse_windows(rest[2]) if len(rest) > 2 else ()))
    if len(offers) > 10:
        raise ValueError("too many offers")
    return tuple(offers)


def format_tiers(tiers: tuple[Tier, ...]) -> str:
    """Inverse of parse_tiers."""
    return ", ".join(
        f"{'*' if t.limit == INF else f'{t.limit:.10g}'}={t.rate:.10g}" + (f"|{t.fee:.10g}" if t.fee else "") for t in tiers
    )


def scale_tiers(tiers: tuple[Tier, ...], factor: float) -> tuple[Tier, ...]:
    """Tier limits for a whole cycle when the tariff counts them per day or per month."""
    if factor == 1:
        return tiers
    return tuple(Tier(t.limit if t.limit == INF else round(t.limit * factor, 4), t.rate, t.fee) for t in tiers)


PRESETS: dict[str, Preset] = _presets()


def _round(value: float, decimals: int = 2) -> float:
    """Round to the smallest coin like a paper bill (half up, not banker's rounding)."""
    return float(Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def compute_bill(
    kwh: float,
    tiers: tuple[Tier, ...],
    ft: float = 0.0,
    service_fee: float = 0.0,
    vat: float = 0.0,
    *,
    mode: str = MODE_PROGRESSIVE,
    windows: tuple[Window, ...] = (),
    window_kwh: dict[int | None, float] | None = None,
    window_now: int | None = None,
    daily_fee: float = 0.0,
    days: float = 0.0,
    demand_rate: float = 0.0,
    peak_kw: float = 0.0,
    levy: float = 0.0,
    levy_vat: bool = True,
    rebate: float = 0.0,
    credit: float = 0.0,
    export_kwh: float = 0.0,
    feed_in: float = 0.0,
    net_metering: bool = False,
    minimum: float = 0.0,
    decimals: int = 2,
    relief_kwh: float = 0.0,
    levy_over: float = 0.0,
    levy_energy: bool = False,
) -> dict:
    """Bill for `kwh` in one billing cycle.

    Tiers and time windows make the energy charge; per-kWh surcharge, fees, demand charge and levy
    follow, then VAT, and finally rebate, credit and solar feed-in are deducted.
    """
    kwh = max(0.0, float(kwh))
    export_kwh = max(0.0, float(export_kwh))
    billed = max(0.0, kwh - export_kwh) if net_metering else kwh
    surplus = max(0.0, export_kwh - kwh) if net_metering else export_kwh
    shrink = billed / kwh if kwh > 0 else 0.0

    win_rows = []
    outside = 0.0  # kWh charged at an absolute window price never reach the tiers
    win_cost = 0.0
    if windows:
        known = sum((window_kwh or {}).values())
        scale = billed / known if known > 0 else 0.0
        for i, w in enumerate(windows):
            used = (window_kwh or {}).get(i, 0.0) * scale
            cost = used * w.price
            win_cost += cost
            if not w.adjust:
                outside += used
            win_rows.append(
                {"index": i, "name": w.name, "rate": w.price, "adjust": w.adjust, "kwh": round(used, 4), "cost": round(cost, 4)}
            )
    tier_kwh = max(0.0, billed - outside)
    taxed = 1.0  # share of the energy that VAT is charged on
    if relief_kwh:
        taxed = max(0.0, billed - relief_kwh) / billed if billed > 0 else 0.0
        if billed <= relief_kwh:
            ft = service_fee = vat = 0.0
    if billed <= levy_over:
        levy = 0.0

    current = 1
    lower = 0.0
    for idx, tier in enumerate(tiers, start=1):
        if tier_kwh > lower or idx == 1:
            current = idx
        lower = tier.limit
    rows = []
    lower = 0.0
    energy = win_cost
    for idx, tier in enumerate(tiers, start=1):
        if mode == MODE_SLAB:
            used = tier_kwh if idx == current else 0.0
        else:
            used = max(0.0, min(tier_kwh, tier.limit) - lower)
        cost = used * tier.rate
        energy += cost
        rows.append(
            {
                "index": idx,
                "from": lower,
                "to": None if tier.limit == INF else tier.limit,
                "rate": tier.rate,
                "kwh": round(used, 4),
                "cost": round(cost, 4),
            }
        )
        lower = tier.limit
    cur = tiers[current - 1]
    next_tier = tiers[current] if current < len(tiers) else None

    # every line is rounded to the smallest coin first, then added up - exactly like the utility prints it
    def r(value: float) -> float:
        return _round(value, decimals)

    energy = r(energy)
    ft_cost = r(billed * ft)
    fee = r(service_fee + cur.fee)
    day_fee = r(daily_fee * days)
    demand = r(demand_rate * peak_kw)
    base = r(energy + ft_cost + fee + day_fee + demand)
    levy_cost = r((energy if levy_energy else base) * levy / 100)
    subtotal = r(base + levy_cost) if levy_vat else base
    vat_cost = r((subtotal - (energy + ft_cost) * (1 - taxed)) * vat / 100)
    rebate_cost = r(subtotal * rebate / 100)
    solar = r(surplus * feed_in)
    total = r(subtotal + (0.0 if levy_vat else levy_cost) + vat_cost - rebate_cost - credit - solar)
    minimum_applied = bool(minimum) and total < minimum
    if minimum_applied:
        total = r(minimum)

    levy_f = levy / 100
    factor = ((1 + levy_f) * (1 + vat / 100 - rebate / 100)) if levy_vat else (1 + levy_f + vat / 100 - rebate / 100)

    def unit(tier: Tier) -> float:
        rate = tier.rate
        if window_now is not None and window_now < len(windows):
            w = windows[window_now]
            rate = rate + w.price if w.adjust else w.price
        return round((rate + ft) * factor, 4)

    return {
        "kwh": round(kwh, 4),
        "billed_kwh": round(billed, 4),
        "tier_kwh": round(tier_kwh, 4),
        "tiers": rows,
        "windows": win_rows,
        "energy": energy,
        "ft": ft_cost,
        "service_fee": fee,
        "daily_fee": day_fee,
        "demand": demand,
        "peak_kw": round(peak_kw, 3),
        "levy": levy_cost,
        "subtotal": subtotal,
        "vat": vat_cost,
        "rebate": rebate_cost,
        "credit": r(credit),
        "export_kwh": round(export_kwh, 4),
        "solar": solar,
        "solar_saving": round(kwh * (1 - shrink) * cur.rate, 2) if net_metering else 0.0,
        "minimum_applied": minimum_applied,
        "total": total,
        "current_tier": current,
        "tier_count": len(tiers),
        "kwh_to_next_tier": None if next_tier is None else round(cur.limit - tier_kwh, 3),
        "next_rate": None if next_tier is None else next_tier.rate,
        "marginal_price": unit(cur),
        "next_marginal_price": None if next_tier is None else unit(next_tier),
        "average_price": round(total / kwh, 4) if kwh > 0 else None,
    }


def _clamped(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _shift(year: int, month: int, by: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + by
    return index // 12, index % 12 + 1


def cycle_bounds(now: datetime, reset_day: int, months: int = 1, anchor: int = 1) -> tuple[datetime, datetime]:
    """Start (inclusive) and end (exclusive) of the billing cycle that contains `now`.

    The cycle starts at local midnight of `reset_day` (clamped to short months) and lasts `months`
    months; `anchor` is a month in which a cycle starts. `now` must be timezone-aware; the result
    uses the same tzinfo.
    """
    tz = now.tzinfo
    year, month = now.year, now.month
    if now.date() < _clamped(year, month, reset_day):
        year, month = _shift(year, month, -1)
    year, month = _shift(year, month, -((month - anchor) % months))
    start_d = _clamped(year, month, reset_day)
    end_d = _clamped(*_shift(year, month, months), reset_day)
    start = datetime(start_d.year, start_d.month, start_d.day, tzinfo=tz)
    end = datetime(end_d.year, end_d.month, end_d.day, tzinfo=tz)
    return start, end


def previous_cycle(start: datetime, reset_day: int, months: int = 1, anchor: int = 1) -> tuple[datetime, datetime]:
    """The cycle right before the one starting at `start`."""
    return cycle_bounds(start - timedelta(hours=12), reset_day, months, anchor)


def year_before(start: datetime, reset_day: int, months: int = 1, anchor: int = 1) -> tuple[datetime, datetime]:
    """The same cycle one year earlier."""
    middle = start + timedelta(days=10)
    return cycle_bounds(middle - timedelta(days=365), reset_day, months, anchor)


def forecast_kwh(
    kwh: float,
    start: datetime,
    end: datetime,
    now: datetime,
    recent_daily: float | None = None,
    fallback_daily: float | None = None,
) -> dict:
    """Project the consumption at the end of the cycle.

    The daily rate blends the cycle average with the last full days (recent behaviour,
    e.g. air conditioning season). Early in a cycle the previous cycle's average helps.
    """
    total_days = (end - start).total_seconds() / 86400
    elapsed = max(0.0, (now - start).total_seconds() / 86400)
    remaining = max(0.0, total_days - elapsed)
    cycle_daily = kwh / elapsed if elapsed >= 0.5 else None

    parts: list[tuple[float, float]] = []
    if cycle_daily is not None:
        parts.append((cycle_daily, min(1.0, elapsed / 7)))
    if recent_daily is not None:
        parts.append((recent_daily, 1.0))
    if fallback_daily is not None:
        parts.append((fallback_daily, max(0.0, 1 - elapsed / 5)))
    weight = sum(w for _, w in parts)
    daily = sum(v * w for v, w in parts) / weight if weight > 0 else 0.0

    return {
        "kwh": round(kwh + daily * remaining, 3),
        "daily_rate": round(daily, 3),
        "cycle_daily": None if cycle_daily is None else round(cycle_daily, 3),
        "days_total": round(total_days, 3),
        "days_elapsed": round(elapsed, 3),
        "days_remaining": round(remaining, 3),
    }


def days_until(kwh_needed: float | None, daily_rate: float) -> float | None:
    """Days until `kwh_needed` more kWh are used at `daily_rate`."""
    if kwh_needed is None or daily_rate <= 0:
        return None
    return round(kwh_needed / daily_rate, 2)


PEA_FT_URL = "https://www.pea.co.th/en/our-services/tariff/ft"

_TAG = re.compile(r"<[^>]+>")
# The value may follow the heading directly or after a sentence about the tariff groups;
# the first decimal THB value after the heading is the residential Ft.
_FT = re.compile(r"Current\s+Ft\s*\(([^)]{3,40})\)(?:(?!Current\s+Ft).){0,500}?(-?\d+\.\d+)\s*(THB|Baht|บาท)", re.IGNORECASE)


def parse_pea_ft(html: str) -> tuple[float, str] | None:
    """Read the current Ft (THB per kWh) and its period from the official PEA Ft page.

    The page shows e.g. 'Current Ft (Jan - Apr 2027) ... Schedule 1 Residential ...
    0.1623 THB/Unit ... 1.0334 THB/Unit' or, in older layouts,
    'Current Ft (Sep - Dec 2026)<br><span>0.1623</span> THB/Unit'.
    Returns (value, period) or None when the layout is not recognised.
    """
    text = " ".join(html_unescape(_TAG.sub(" ", html)).split())
    match = _FT.search(text)
    if not match:
        return None
    value = float(match.group(2))
    if not -5 < value < 5:  # a Ft of +-5 THB/kWh would be absurd - the layout changed
        return None
    return value, " ".join(match.group(1).split())
