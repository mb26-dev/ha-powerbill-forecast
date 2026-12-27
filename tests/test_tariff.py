"""Tests for the tariff maths. Run: python tests/test_tariff.py"""

import importlib.util
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "powerbill_forecast" / "tariff.py"
_spec = importlib.util.spec_from_file_location("tariff", _PATH)
tariff = importlib.util.module_from_spec(_spec)
sys.modules["tariff"] = tariff
_spec.loader.exec_module(tariff)

BKK = timezone(timedelta(hours=7))


def approx(a, b, tol=0.001):
    assert abs(a - b) <= tol, f"{a} != {b}"


def test_pea_large_bill_matches_paper_bill():
    """PEA bill 11/2569: 473 kWh, Ft 0.1623 -> energy 1,749.84, total 1,980.82."""
    p = tariff.PRESETS["pea_1_2"]
    bill = tariff.compute_bill(473, p.tiers, ft=0.1623, service_fee=p.service_fee, vat=p.vat)
    approx(bill["energy"], 1749.84)
    approx(bill["ft"], 76.77)
    approx(bill["subtotal"], 1851.23)
    approx(bill["vat"], 129.59)
    approx(bill["total"], 1980.82)
    assert bill["current_tier"] == 3
    assert bill["kwh_to_next_tier"] is None
    approx(bill["marginal_price"], (4.3583 + 0.1623) * 1.07, 0.0001)
    assert bill["total"] == 1980.82  # to the satang, line by line like the paper bill
    # PEA bill 10/2569: 421 kWh -> 1,729.28
    approx(tariff.compute_bill(421, p.tiers, 0.1623, p.service_fee, p.vat)["total"], 1729.28)


def test_pea_small_bill():
    p = tariff.PRESETS["pea_1_1"]
    bill = tariff.compute_bill(120, p.tiers, ft=0.0, service_fee=p.service_fee, vat=7)
    approx(bill["energy"], 15 * 2.3488 + 10 * 2.9882 + 95 * 3.0, 0.006)
    assert bill["current_tier"] == 3
    approx(bill["kwh_to_next_tier"], 80)


def test_boundary_and_zero():
    tiers = tariff.PRESETS["pea_1_2"].tiers
    assert tariff.compute_bill(200, tiers)["current_tier"] == 1
    assert tariff.compute_bill(200.01, tiers)["current_tier"] == 2
    zero = tariff.compute_bill(0, tiers, service_fee=24.62, vat=7)
    approx(zero["total"], 26.34)
    assert zero["average_price"] is None


def test_parse_tiers():
    t = tariff.parse_tiers("400=4.2218; 150=3.2484\n*=4.4217")
    assert [x.limit for x in t] == [150, 400, tariff.INF]
    assert tariff.parse_tiers("0.31") == (tariff.Tier(tariff.INF, 0.31),)
    assert tariff.parse_tiers("100=0.2")[-1] == tariff.Tier(tariff.INF, 0.2)
    assert tariff.format_tiers(t) == "150=3.2484, 400=4.2218, *=4.4217"
    for bad in ("", "100=1, 100=2", "0=1"):
        try:
            tariff.parse_tiers(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_cycle_bounds():
    s, e = tariff.cycle_bounds(datetime(2026, 11, 21, 13, 0, tzinfo=BKK), 24)
    assert (s.date().isoformat(), e.date().isoformat()) == ("2026-10-24", "2026-11-24")
    s, e = tariff.cycle_bounds(datetime(2026, 11, 24, 0, 0, tzinfo=BKK), 24)
    assert (s.day, s.month, e.day, e.month) == (24, 11, 24, 12)
    s, e = tariff.cycle_bounds(datetime(2026, 12, 30, tzinfo=BKK), 24)
    assert (e.year, e.month) == (2027, 1)
    s, e = tariff.cycle_bounds(datetime(2027, 2, 28, 10, tzinfo=BKK), 31)
    assert (s.month, s.day, e.month, e.day) == (2, 28, 3, 31)
    s, e = tariff.cycle_bounds(datetime(2026, 1, 5, tzinfo=BKK), 1)
    assert (s.month, s.day, e.month, e.day) == (1, 1, 2, 1)
    ps, pe = tariff.previous_cycle(datetime(2026, 10, 24, tzinfo=BKK), 24)
    assert (ps.month, ps.day, pe.month, pe.day) == (9, 24, 10, 24)


def test_forecast():
    start, end = datetime(2026, 10, 24, tzinfo=BKK), datetime(2026, 11, 24, tzinfo=BKK)
    now = datetime(2026, 11, 21, 12, tzinfo=BKK)
    f = tariff.forecast_kwh(447.5, start, end, now)
    approx(f["days_remaining"], 2.5)
    approx(f["kwh"], 447.5 + 447.5 / 28.5 * 2.5, 0.01)
    f2 = tariff.forecast_kwh(447.5, start, end, now, recent_daily=20)
    assert f2["kwh"] > f["kwh"]
    early = tariff.forecast_kwh(3, start, end, start + timedelta(hours=6), fallback_daily=12.5)
    approx(early["daily_rate"], 12.5)
    assert tariff.days_until(10, 5) == 2
    assert tariff.days_until(None, 5) is None


def test_parse_pea_ft():
    page = (
        '<div class="field"><h3 class="text-center mb-5">Current Ft (Sep - Dec 2026)<br>'
        '<span class="text-primary">0.1623</span> THB/Unit</h3></div>'
    )
    assert tariff.parse_pea_ft(page) == (0.1623, "Sep - Dec 2026")
    assert tariff.parse_pea_ft("<h3>Current Ft (Jan - Apr 2027)<br><span>-0.0521</span> THB/Unit</h3>") == (
        -0.0521,
        "Jan - Apr 2027",
    )
    assert tariff.parse_pea_ft("<p>maintenance</p>") is None
    assert tariff.parse_pea_ft("<h3>Current Ft (Sep - Dec 2026)<br><span>99</span> THB/Unit</h3>") is None


def test_presets_are_complete():
    for key, p in tariff.PRESETS.items():
        assert p.tiers[-1].limit == tariff.INF, key
        assert key == "custom" or (len(p.currency) == 3 and len(p.country) == 2 and p.valid_from), key
        assert bool(p.season_tiers) == bool(p.season_months), key
        assert tariff.compute_bill(300, p.tiers, 0, p.service_fee, p.vat)["total"] > 0


def test_hydro_quebec_bill():
    """60 days, 3,000 kWh: 2,400 kWh at 7.065 c, 600 kWh at 11.142 c, 46.154 c per day, 14.975 % tax."""
    p = tariff.PRESETS["ca_qc_d"]
    tiers = tariff.scale_tiers(p.tiers, 60)
    bill = tariff.compute_bill(3000, tiers, vat=p.vat, daily_fee=p.daily_fee, days=60)
    approx(bill["energy"], 169.56 + 66.85, 0.011)
    approx(bill["daily_fee"], 27.69)
    approx(bill["total"], (236.41 + 27.69) * 1.14975, 0.011)


def test_kepco_bill():
    """300 kWh in October: 1,600 + 45,460 + 300 x 14 = 51,260 KRW, VAT 5,126, fund 2.7 % -> about 57,770."""
    p = tariff.PRESETS["kr_kepco"]
    bill = tariff.compute_bill(300, p.tiers, p.surcharge, 0, p.vat, levy=p.levy, levy_vat=p.levy_vat, decimals=0)
    assert (bill["energy"], bill["service_fee"], bill["ft"], bill["subtotal"], bill["vat"]) == (45460, 1600, 4200, 51260, 5126)
    assert bill["total"] == 51260 + 5126 + 1384


def test_taipower_bill():
    """300 kWh in one month: 120 x 1.78 + 180 x 2.26 = 620 TWD, in summer 673 TWD."""
    p = tariff.PRESETS["tw_taipower"]
    assert tariff.compute_bill(300, p.tiers, decimals=0)["total"] == 620
    assert tariff.compute_bill(300, p.season_tiers, decimals=0)["total"] == 673


def test_ontario_tou():
    p = tariff.PRESETS["ca_on_tou"]
    winter, summer, saturday = datetime(2026, 12, 23, 8), datetime(2027, 7, 7, 8), datetime(2026, 12, 26, 8)
    names = [p.windows[i].name if (i := tariff.window_at(t, p.windows)) is not None else None for t in (winter, summer, saturday)]
    assert names == ["On-peak", "Mid-peak", None]
    hours = [(datetime(2026, 12, 23, h), 1.0) for h in range(24)]
    split = tariff.split_windows(hours, p.windows)
    bill = tariff.compute_bill(24, p.tiers, windows=p.windows, window_kwh=split, vat=13, rebate=15.7)
    approx(bill["energy"], 6 * 0.189 + 6 * 0.146 + 12 * 0.091, 0.006)
    approx(bill["total"], bill["subtotal"] * (1 + 0.13 - 0.157), 0.011)


def test_windows_parser():
    w = tariff.parse_windows("Night 22:00-06:00 = -0.05; Peak weekdays nov-feb 17:00-20:00, 07:00-09:00 = 0.4")
    assert w[0].adjust and w[0].spans == ((1320, 1440), (0, 360)) and w[0].price == -0.05
    assert w[1].months == {11, 12, 1, 2} and w[1].days == {0, 1, 2, 3, 4} and len(w[1].spans) == 2
    for bad in ("Peak 25:00-26:00 = 1", "Peak 10:00-12:00", "Peak = x", "Peak 7-9 = 0.4", "Peak 10:00-10:00 = 1", "A = nan"):
        try:
            tariff.parse_windows(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    for bad in ("nan=1", "100=inf", "100=1|x"):
        try:
            tariff.parse_tiers(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_adjusting_window_keeps_tiers():
    tiers = tariff.parse_tiers("100=0.10, *=0.20")
    windows = tariff.parse_windows("Peak 16:00-21:00 = +0.05")
    bill = tariff.compute_bill(150, tiers, windows=windows, window_kwh={0: 50, None: 100}, window_now=0)
    approx(bill["energy"], 10 + 10 + 2.5)
    approx(bill["marginal_price"], 0.25)
    fixed = tariff.parse_windows("Peak 16:00-21:00 = 0.5")
    bill = tariff.compute_bill(150, tiers, windows=fixed, window_kwh={0: 50, None: 100})
    approx(bill["energy"], 100 * 0.10 + 50 * 0.5)
    assert bill["kwh_to_next_tier"] == 0


def test_slab_solar_minimum_and_demand():
    tiers = tariff.parse_tiers("100=0.10, *=0.20")
    assert tariff.compute_bill(150, tiers, mode="slab")["energy"] == 30
    export = tariff.compute_bill(150, tiers, vat=10, export_kwh=40, feed_in=0.08)
    approx(export["total"], 20 * 1.1 - 3.2)
    net = tariff.compute_bill(150, tiers, export_kwh=180, feed_in=0.08, net_metering=True)
    assert net["energy"] == 0 and net["solar"] == 2.4 and net["total"] == -2.4
    assert tariff.compute_bill(10, tiers, minimum=15)["total"] == 15
    assert tariff.compute_bill(10, tiers, demand_rate=5, peak_kw=3)["demand"] == 15


def test_long_cycles():
    now = datetime(2026, 12, 25, 12, tzinfo=BKK)
    s, e = tariff.cycle_bounds(now, 15, 2, 1)
    assert (s.month, s.day, e.month, e.year) == (11, 15, 1, 2027)
    s, e = tariff.cycle_bounds(now, 1, 12, 7)
    assert (s.year, s.month, e.year, e.month) == (2026, 7, 2027, 7)
    ps, pe = tariff.previous_cycle(s, 1, 12, 7)
    assert (ps.year, pe) == (2025, s)
    ys, ye = tariff.year_before(datetime(2026, 11, 24, tzinfo=BKK), 24)
    assert (ys.year, ys.month, ys.day, ye.month) == (2025, 11, 24, 12)


def _package():
    """tariff.py and contract.py as one package, without Home Assistant."""
    import types

    name = "pbf_pure"
    if name not in sys.modules:
        package = types.ModuleType(name)
        package.__path__ = [str(_PATH.parent)]
        sys.modules[name] = package
    return importlib.import_module(f"{name}.contract"), importlib.import_module(f"{name}.calendar_days")


def test_thai_time_of_use_and_holidays():
    """PEA 1.2: weekdays 9-22 h are peak; weekends and public holidays are off-peak all day."""
    windows = tariff.PRESETS["pea_tou"].windows
    days = frozenset({datetime(2026, 12, 10).date()})
    assert tariff.window_at(datetime(2026, 12, 9, 9, 0), windows, days) == 0
    assert tariff.window_at(datetime(2026, 12, 9, 22, 0), windows, days) is None
    assert tariff.window_at(datetime(2026, 12, 12, 12, 0), windows, days) is None  # Saturday
    assert tariff.window_at(datetime(2026, 12, 10, 12, 0), windows, days) is None  # Constitution Day, a Thursday
    p = tariff.PRESETS["pea_tou"]
    bill = tariff.compute_bill(500, p.tiers, 0.1623, p.service_fee, p.vat, windows=windows, window_kwh={0: 200, None: 300})
    approx(bill["energy"], 200 * 5.7982 + 300 * 2.6369, 0.006)


def test_offers():
    name, tiers, fee, windows = tariff.parse_offers("Night saver | 0.31 | 12 | Night 22:00-06:00 = 0.22\n\nFlat|0.28")[0]
    assert (name, tiers[0].rate, fee, windows[0].price) == ("Night saver", 0.31, 12, 0.22)
    assert tariff.parse_offers("Flat | 100=0.2, *=0.3")[0][1][0].limit == 100
    for bad in ("Flat", "Flat |", "| 0.3", "Flat | x", "A | 1 | 2 | x", "A | 1 | nan", "\n".join(["A | 1"] * 11)):
        try:
            tariff.parse_offers(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_saving_tip():
    contract, _ = _package()
    start, end = datetime(2026, 11, 24, tzinfo=BKK), datetime(2026, 12, 24, tzinfo=BKK)
    pea = contract.Contract.from_options({"tariff": "pea_1_2"})

    def usage(kwh, **more):
        return contract.Usage(kwh, start, end, 30, 0.1623, **more)

    tip = contract.saving_tip(pea, usage(420), 200, 15, None)
    assert tip["kind"] == "tier" and tip["tier"] == 2 and tip["kwh_per_day"] == 1.4  # 20 kWh in 15 days, rounded up
    approx(tip["saving"], pea.bill(usage(420))["total"] - pea.bill(usage(399))["total"])
    tip = contract.saving_tip(pea, usage(420), 200, 15, 1600)
    assert tip["kind"] == "budget" and pea.bill(usage(420 - 15 * tip["kwh_per_day"]))["total"] <= 1600
    assert contract.saving_tip(pea, usage(600), 200, 15, 1000)["kind"] == "daily"  # both goals are out of reach
    assert contract.saving_tip(pea, usage(420), 420, 0, None) is None
    tou = contract.Contract.from_options({"tariff": "pea_tou"})
    tip = contract.saving_tip(tou, usage(450, window_kwh={0: 180.0, None: 270.0}), 200, 10, None)
    assert tip["kind"] == "shift" and tip["window"] == "Peak"
    approx(tip["saving"], (5.7982 - 2.6369) * 10 * 1.07, 0.01)


def test_holiday_calendar():
    try:
        import holidays  # noqa: F401
    except ImportError:
        print("  (package holidays not installed - skipped)")
        return
    _, calendar_days = _package()
    thai = {d.isoformat() for d in calendar_days.holiday_dates("TH", range(2026, 2028))}
    assert {"2026-12-10", "2026-05-01", "2027-04-13"} <= thai
    assert "2026-12-07" not in thai  # substitute day for 5 December: normal prices
    ontario = {d.isoformat() for d in calendar_days.holiday_dates("CA-ON", range(2026, 2027))}
    assert {"2026-02-16", "2026-08-03", "2026-12-28"} <= ontario and not {"2026-04-06", "2026-11-11"} & ontario
    assert calendar_days.holiday_dates("de-by", range(2026, 2027))
    for bad in ("XX", "Thailand", "DE-ZZ", "../x"):
        try:
            calendar_days.holiday_dates(bad, range(2026, 2027))
        except ValueError:
            continue
        raise AssertionError(bad)



def _bill(key, kwh, start=datetime(2027, 2, 1, tzinfo=BKK), end=datetime(2027, 3, 1, tzinfo=BKK), surcharge=0.0):
    contract, _ = _package()
    deal = contract.Contract.from_options({"tariff": key})
    return deal.bill(contract.Usage(kwh, start, end, 28, surcharge))


def test_malaysia_tnb():
    """Published examples of the tariff, 900 and 1,000 kWh with an AFA of 3.67 sen; up to 600 kWh no retail charge and no service tax."""
    approx(_bill("my_tnb", 300)["total"], 65.79, 0.02)
    approx(_bill("my_tnb", 550)["total"], 189.59, 0.02)
    approx(_bill("my_tnb", 900, surcharge=0.0367)["total"], 452.15, 0.12)
    approx(_bill("my_tnb", 1000, surcharge=0.0367)["total"], 509.01, 0.12)
    # up to 600 kWh there is no fuel adjustment either
    assert _bill("my_tnb", 550, surcharge=0.05)["total"] == _bill("my_tnb", 550)["total"]
    assert _bill("my_tnb", 700, surcharge=0.05)["total"] > _bill("my_tnb", 700)["total"] + 30


def test_india_msedcl():
    """200 kWh: published example of the tariff order, 2,234 rupees."""
    approx(_bill("in_msedcl", 200)["total"], 2234, 1)


def _insight():
    contract, _ = _package()
    return importlib.import_module(contract.__name__.replace("contract", "insight"))


def test_unusual_day_and_base_load():
    insight = _insight()
    normal = [10, 11, 9, 10.5, 12, 9.5, 10, 11, 10, 9, 10.5, 11.5, 10, 9.8]
    assert insight.unusual_day([*normal[:12], 30]) is None  # too early
    found = insight.unusual_day([*normal, 18])
    assert found["alarm"] is True and found["percent"] > 40
    assert insight.unusual_day([*normal, 12.5])["alarm"] is False
    wild = [5, 20, 8, 25, 6, 22, 9, 24, 5, 21, 7, 26, 6, 20]
    assert insight.unusual_day([*wild, 24])["alarm"] is False  # large ups and downs are normal here


def test_solar_hours():
    insight = _insight()
    start = datetime(2026, 1, 1, tzinfo=BKK)
    hours = [(start + timedelta(hours=h), 0.5) for h in range(365 * 24)]
    per_height = 5 * 1400 / insight.sun_year(2026, 13.75, 100.5)
    grid, export, made = insight.solar_hours(hours, per_height, 13.75, 100.5, 0)
    left = sum(v for _, v in grid)
    approx(made, 7000, 20)
    approx(365 * 24 * 0.5 - left, made - export, 0.5)  # nothing gets lost without a battery
    assert all(v == 0.5 for w, v in grid if w.hour in (0, 1, 2, 3, 22, 23))  # no sun at night
    with_battery, less, _ = insight.solar_hours(hours, per_height, 13.75, 100.5, 10)
    assert sum(v for _, v in with_battery) < left and less < export
    assert insight.payback_years(100000, 10000) == 10 and insight.payback_years(100000, 100) is None


def test_running_time():
    insight = _insight()
    t = datetime(2026, 1, 1, tzinfo=BKK)
    hour = timedelta(hours=1)
    assert insight.running_seconds([(t, True), (t + hour, False), (t + 2 * hour, True)], t, t + 3 * hour) == 7200
    assert insight.is_running("cool", "cooling") and not insight.is_running("cool", "idle") and not insight.is_running("unavailable")
    for bad in ("switch.pump", "switch.pump | many", "switch.pump | 0", "pump | 100"):
        try:
            insight.parse_runtime(bad, lambda e: "." in e)
        except ValueError:
            continue
        raise AssertionError(bad)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
