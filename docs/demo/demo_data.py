"""Build realistic demo data for the screenshots and tests with the real tariff maths."""

import importlib
import math
import random
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# the pure modules of the integration, loaded without Home Assistant
_package = types.ModuleType("powerbill_demo")
_package.__path__ = [str(ROOT / "custom_components/powerbill_forecast")]
sys.modules.setdefault("powerbill_demo", _package)
tariff = importlib.import_module("powerbill_demo.tariff")
contract = importlib.import_module("powerbill_demo.contract")
insight = importlib.import_module("powerbill_demo.insight")

BKK = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 21, 13, 50, tzinfo=BKK)
FT = 0.1623
PREVIOUS_KWH = 386.9454


def _hours(start: datetime, end: datetime) -> list:
    """Typical household: low at night, a morning and an evening peak."""
    out = []
    moment = start
    while moment < end:
        h = moment.hour
        out.append((moment, 0.35 + 0.5 * math.exp(-((h - 8) ** 2) / 6) + 1.1 * math.exp(-((h - 19) ** 2) / 10)))
        moment += timedelta(hours=1)
    return out


def card_data(options: dict, kwh: float, *, now: datetime = NOW, day: int = 24, before: float = PREVIOUS_KWH, ft: float | None = None,
              export: float = 0.0, seed: int = 3, budget: float | None = None, advance: float | None = None,
              co2: float | None = None, last_year: float | None = None, months: int | None = None,
              appliances: dict[str, float] | None = None, others: list | None = None, history: int = 0) -> dict:
    """The same structure as the coordinator delivers to the card."""
    deal = contract.Contract.from_options({**options, **({"cycle_months": months} if months else {})})
    months = deal.cycle_months
    ft = deal.surcharge if ft is None else ft
    anchor = now.month if months > 1 else 1
    start, end = tariff.cycle_bounds(now, day, months, anchor)
    rnd = random.Random(seed)
    full = (now - start).days
    raw = [rnd.uniform(11, 19) for _ in range(full)]
    scale = kwh * 0.97 / sum(raw)
    daily = [{"date": (start + timedelta(days=i)).date().isoformat(), "kwh": round(v * scale, 3)} for i, v in enumerate(raw)]
    daily.append({"date": now.date().isoformat(), "kwh": round(kwh - sum(d["kwh"] for d in daily), 3)})
    recent = sum(d["kwh"] for d in daily[-8:-1]) / len(daily[-8:-1])
    fc = tariff.forecast_kwh(kwh, start, end, now, recent, before / (30 * months))
    shares = tariff.split_windows(_hours(start, now), deal.windows) if deal.windows else {}

    def bill(total: float, days: float, begin: datetime, stop: datetime, sent: float) -> dict:
        return deal.bill(contract.Usage(total, begin, stop, days, ft, sent, shares, 4.2 if deal.demand_rate else 0.0, None, now))

    current = bill(kwh, full + 1, start, end, export)
    expected = bill(fc["kwh"], round(fc["days_total"]), start, end, export * fc["days_total"] / fc["days_elapsed"])
    p_start, p_end = tariff.previous_cycle(start, day, months, anchor)
    y_start, y_end = tariff.year_before(start, day, months, anchor)
    plan = deal.day_plan(now, current["tiers"][current["current_tier"] - 1]["rate"])
    minute = now.hour * 60 + now.minute
    remaining = fc["days_remaining"]
    used = appliances or {}
    parts = sorted(((n, v) for n, v in used.items()), key=lambda x: -x[1])
    parts = [*parts, ("", kwh - sum(used.values()))] if used else []
    bills, cursor = [], start
    for k in range(history):
        begin, stop = tariff.previous_cycle(cursor, day, months, anchor)
        cursor = begin
        amount = round(before * (1 + 0.24 * math.sin(k * 0.9 + 0.4) + rnd.uniform(-0.05, 0.05)), 1) if k else before
        bills.insert(0, (begin, stop, amount, k >= 5))
    past = [
        {"date": stop.date().isoformat(), "kwh": v, "tier": (b := bill(v, round((stop - begin).days), begin, stop, export))["current_tier"],
         "total": b["total"], "estimated": old}
        for begin, stop, v, old in bills
    ]
    check = None
    if others and bills:
        deals = [deal, *(contract.Contract.from_options({"tariff": o}) if isinstance(o, str) else deal.offer(*o) for o in others)]
        sums = []
        for d in deals:
            total = 0.0
            for begin, stop, v, _old in bills:
                split = tariff.split_windows(_hours(begin, stop), d.windows) if d.windows else {}
                total += d.bill(contract.Usage(v, begin, stop, round((stop - begin).days), ft, export, split))["total"]
            sums.append(total / len(bills))
        rows = sorted(
            ({"tariff": d.name, "current": d is deal, "total": round(t, 2), "difference": round(t - sums[0], 2)} for d, t in zip(deals, sums, strict=True)),
            key=lambda r: r["total"],
        )
        check = {"bills": len(bills), "best": rows[0]["tariff"], "saving": round(max(0.0, -rows[0]["difference"]), 2), "rows": rows}
    active = next((p for p in plan if p["from"] <= minute < p["to"]), None)
    return {
        "name": "Powerbill Forecast",
        "tariff": deal.name,
        "tariff_key": deal.key,
        "currency": deal.currency,
        "symbol": tariff.CURRENCY_SYMBOLS.get(deal.currency, deal.currency),
        "decimals": deal.decimals,
        "ft": ft,
        "ft_period": "Sep - Dec 2026" if deal.currency == "THB" else None,
        "service_fee": deal.service_fee * months,
        "vat": deal.vat_for(end),
        "levy": deal.levy,
        "rebate": deal.rebate,
        "dynamic": False,
        "tiers": [
            {"index": i, "to": None if t.limit == tariff.INF else t.limit, "rate": t.rate}
            for i, t in enumerate(deal.tiers_for(start, end), start=1)
        ],
        "plan": plan,
        "window": active["name"] if active else None,
        "window_level": active["level"] if active else None,
        "cycle_start": start.isoformat(),
        "cycle_end": end.isoformat(),
        "kwh": kwh,
        "bill": current,
        "forecast": fc,
        "forecast_bill": expected,
        "previous_kwh": before,
        "previous_total": bill(before, round((p_end - p_start).days), p_start, p_end, export)["total"],
        "last_year": None if last_year is None else {
            "cycle_start": y_start.isoformat(), "cycle_end": y_end.isoformat(), "kwh": last_year, "estimated": True,
            "total": bill(last_year, round((y_end - y_start).days), y_start, y_end, export)["total"],
        },
        "budget": None if budget is None else {
            "amount": budget, "used_percent": round(current["total"] / budget * 100, 1),
            "forecast_percent": round(expected["total"] / budget * 100, 1), "remaining": round(budget - current["total"], 2),
            "exceeded": expected["total"] > budget,
        },
        "advance": None if advance is None else {
            "monthly": advance, "paid": advance * months, "balance": round(advance * months - expected["total"], 2),
        },
        "solar": None if not export else {
            "export_kwh": export, "credit": current["solar"], "forecast_kwh": expected["export_kwh"], "forecast_credit": expected["solar"],
        },
        "co2": None if co2 is None else {"kg": round(kwh * co2 / 1000, 2), "forecast_kg": round(fc["kwh"] * co2 / 1000, 2), "factor": co2},
        "bills": past,
        "tariff_check": check,
        "appliances": [
            {"name": n, "entity": f"sensor.{i}" if n else None, "kwh": round(v, 2), "percent": round(v / kwh * 100, 1),
             "cost": round(current["total"] * v / kwh, deal.decimals), "forecast": round(expected["total"] * v / kwh, deal.decimals)}
            for i, (n, v) in enumerate(parts)
        ],
        "tip": contract.saving_tip(
            deal, contract.Usage(fc["kwh"], start, end, round(fc["days_total"]), ft, export, shares, now=now), kwh, remaining, budget
        ),
        "days_to_next_tier": tariff.days_until(current["kwh_to_next_tier"], fc["daily_rate"]),
        "recent_daily": round(recent, 3),
        "daily": daily,
        "updated": now.isoformat(),
    }


def solar_check(options: dict, bills: int, kwh: float, ft: float, *, day: int, kwp: float, per_kwp: float, price: float, battery: float,
                feed_in: float, place: tuple[float, float]) -> dict:
    """The solar check of the coordinator for a typical household."""
    deal = contract.Contract.from_options(options)
    sunny = contract.replace(deal, feed_in=feed_in)
    before = after = used = bought = produced = exported = 0.0
    cursor = tariff.cycle_bounds(NOW, day, 1, 1)[0]
    for _ in range(bills):
        begin, end = tariff.previous_cycle(cursor, day, 1, 1)
        cursor = begin
        hours = _hours(begin, end)
        scale = kwh / sum(v for _, v in hours)
        hours = [(w, v * scale) for w, v in hours]
        grid, export, made = insight.solar_hours(hours, kwp * per_kwp / insight.sun_year(begin.year, *place), *place, battery)
        left = sum(v for _, v in grid)
        days = round((end - begin).days)
        before += deal.bill(contract.Usage(kwh, begin, end, days, ft, 0.0, tariff.split_windows(hours, deal.windows)))["total"]
        after += sunny.bill(contract.Usage(left, begin, end, days, ft, export, tariff.split_windows(grid, deal.windows)))["total"]
        used, bought, produced, exported = used + kwh, bought + left, produced + made, exported + export
    saving = (before - after) / bills
    per_year = (before - after) / produced * kwp * per_kwp
    return {
        "kwp": kwp, "battery": battery, "price": price, "bills": bills, "before": round(before / bills, 2), "after": round(after / bills, 2),
        "saving": round(saving, 2), "saving_year": round(per_year, 2), "payback": insight.payback_years(price, per_year),
        "own_use": round((1 - exported / produced) * 100, 1), "self_sufficient": round((1 - bought / used) * 100, 1),
        "production_kwh": round(produced / bills, 1), "export_kwh": round(exported / bills, 1),
    }


def closed_cycle() -> dict:
    """The finished cycle before the demo cycle, for the bill report screenshot."""
    preset = tariff.PRESETS["pea_1_2"]
    start = datetime(2026, 9, 24, tzinfo=BKK)
    rnd = random.Random(5)
    daily = [{"date": (start + timedelta(days=i)).date().isoformat(), "kwh": round(rnd.uniform(9, 17), 2)} for i in range(30)]
    kwh = round(sum(d["kwh"] for d in daily), 3)
    return {
        "cycle_start": start.isoformat(),
        "cycle_end": datetime(2026, 10, 24, tzinfo=BKK).isoformat(),
        "kwh": kwh,
        "ft": FT,
        "ft_period": "Sep - Dec 2026",
        "tariff": preset.name,
        "bill": tariff.compute_bill(kwh, preset.tiers, FT, preset.service_fee, preset.vat),
        "daily": daily,
        "before_kwh": 402.1,
        "before_total": 1789.4,
        "history": [
            {"date": "2026-10-24", "kwh": round(kwh, 1)},
            {"date": "2026-09-24", "kwh": 402.1},
            {"date": "2026-08-24", "kwh": 388.6},
            {"date": "2026-07-24", "kwh": 241.3},
            {"date": "2026-06-24", "kwh": 229.8},
            {"date": "2026-05-24", "kwh": 436.2},
        ],
    }


WORKDAY = datetime(2026, 11, 20, 17, 20, tzinfo=BKK)
GERMAN = {
    "tariff": "custom", "tariff_name": "Ökostrom Tag/Nacht", "currency": "EUR", "tiers": "0.3190", "service_fee": 12.9, "vat": 0,
    "windows": "Abend mon-fri 17:00-21:00 = 0.3890\nNacht 22:00-06:00 = 0.2490", "feed_in": 0.0786,
}
DEMO = {
    "now": NOW.isoformat(),
    "cards": {
        "top_tier": card_data({"tariff": "pea_1_2"}, 447.53, ft=FT, budget=1900, co2=480, last_year=416, history=12, others=["pea_tou"],
            appliances={"Air conditioner": 212.4, "Fridge": 41.0, "Water heater": 27.8, "Washing machine": 11.4},
        ),
        "tier_two": card_data({"tariff": "pea_1_2"}, 362.0, ft=FT, history=4),
        "small_tariff": card_data({"tariff": "pea_1_1"}, 118.0, ft=FT, before=141.2),
        "germany": card_data(GERMAN, 251.4, day=1, now=WORKDAY, before=268, export=84.2, advance=95, co2=363, last_year=301, history=9,
            others=[("Fix 24", tariff.parse_tiers("0.2790"), 10.9, ()), ("Nachtstrom Plus", tariff.parse_tiers("0.3350"), 9.9, tariff.parse_windows("Nacht 22:00-06:00 = 0.2150"))],
            appliances={"Wärmepumpe": 96.0, "Wallbox": 52.5, "Kühlschrank": 14.1, "Server": 21.7, "Trockner": 9.3, "Spülmaschine": 8.8, "Backofen": 6.2, "TV": 5.0, "Lampen": 4.4},
        ),
        "japan": card_data({"tariff": "jp_tepco_40"}, 288.0, day=5, before=402, ft=4.18, budget=16000, last_year=431),
        "quebec": card_data({"tariff": "ca_qc_d"}, 1610.0, day=1, now=NOW.replace(day=30), before=3080, budget=320, co2=2, last_year=3050),
        "ontario": card_data({"tariff": "ca_on_tou"}, 512.0, day=1, now=WORKDAY, before=602, budget=90, last_year=690, history=12, others=["ca_on_tiered"]),
        "taiwan": card_data({"tariff": "tw_taipower"}, 704.0, day=1, before=2050, last_year=1980),
    },
}
DEMO["cards"]["top_tier"]["previous"] = closed_cycle()
DEMO["cards"]["top_tier"]["previous_kwh"] = DEMO["cards"]["top_tier"]["previous"]["kwh"]
DEMO["cards"]["top_tier"]["previous_total"] = DEMO["cards"]["top_tier"]["previous"]["bill"]["total"]
top = DEMO["cards"]["top_tier"]
top["solar_check"] = solar_check({"tariff": "pea_1_2"}, 12, 402, FT, day=24, kwp=3, per_kwp=1400, price=135000, battery=3, feed_in=2.2, place=(13.75, 100.5))
top["unusual"] = {
    "date": "2026-11-20", "alarm": True, "base_watt": 231.0,
    "day": {"alarm": True, "kwh": 23.8, "usual": 16.9, "percent": 41.0}, "base": {"alarm": True, "watt": 231.0, "usual": 176.0},
}
top["forecast"] = {**top["forecast"], "weather": {"used": True, "gain_percent": 18.4, "days": 60, "temperature": 29.4, "forecast_days": 6}}
top["appliances"][2]["estimated"] = True
DEMO["cards"]["germany"]["solar_check"] = solar_check(GERMAN, 9, 268, 0, day=1, kwp=4, per_kwp=950, price=5600, battery=0, feed_in=0.0786, place=(50.0, 9.1))
DEMO["cards"]["germany"]["appliances"][-2]["estimated"] = True
DEMO["cards"]["malaysia"] = card_data({"tariff": "my_tnb"}, 742.0, day=1, before=905, ft=0.0379)
DEMO["cards"]["mumbai"] = card_data({"tariff": "in_msedcl"}, 214.0, day=1, before=268)
