"""Tests with a real Home Assistant. Run: pytest tests/test_integration.py"""

from datetime import timedelta

import pytest
from homeassistant import config_entries
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.powerbill_forecast.const import DOMAIN
from custom_components.powerbill_forecast.diagnostics import async_get_config_entry_diagnostics

METER, EXPORT, PRICE = "sensor.house_energy", "sensor.solar_export", "sensor.spot_price"
OLD = {  # exactly what version 0.1.5 stored
    "source_entity": METER, "meter_type": "lifetime", "reset_day": 24, "tariff": "pea_1_2", "ft_source": "fixed", "ft_value": 0.1623,
}


@pytest.fixture(autouse=True)
def _setup(recorder_mock, enable_custom_integrations):
    """Recorder first, then custom integrations."""


async def seed(hass: HomeAssistant, days: int = 420, kwh: float = 0.6) -> float:
    """Hourly statistics: consumption, solar export and a price that is twice as high from 16 to 20."""
    now = dt_util.now().replace(minute=0, second=0, microsecond=0)
    first = now - timedelta(days=days)
    hours = int((now - first).total_seconds() // 3600)
    for entity, step in ((METER, kwh), (EXPORT, 0.1)):
        rows = [{"start": first + timedelta(hours=h), "state": (h + 1) * step, "sum": (h + 1) * step} for h in range(hours)]
        async_import_statistics(
            hass,
            {"has_mean": False, "mean_type": StatisticMeanType.NONE, "has_sum": True, "name": None, "source": "recorder",
             "statistic_id": entity, "unit_of_measurement": "kWh", "unit_class": "energy"},
            rows,
        )
    rows = []
    for h in range(hours):
        start = first + timedelta(hours=h)
        value = 40.0 if 16 <= dt_util.as_local(start).hour < 20 else 20.0
        rows.append({"start": start, "mean": value, "min": value, "max": value})
    async_import_statistics(
        hass,
        {"has_mean": True, "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False, "name": None, "source": "recorder",
         "statistic_id": PRICE, "unit_of_measurement": "ct/kWh", "unit_class": None},
        rows,
    )
    await async_wait_recording_done(hass)
    attrs = {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"}
    hass.states.async_set(METER, hours * kwh, attrs)
    hass.states.async_set(EXPORT, hours * 0.1, attrs)
    hass.states.async_set(PRICE, 25, {"unit_of_measurement": "ct/kWh", "state_class": "measurement"})
    return hours * kwh


async def start(hass: HomeAssistant, data: dict, title: str = "Powerbill Forecast") -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title=title, data=data, unique_id=data["source_entity"])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is config_entries.ConfigEntryState.LOADED
    return entry


async def ask(hass: HomeAssistant, service: str, **data):
    return await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)


async def test_configuration_of_the_old_version(hass: HomeAssistant) -> None:
    await seed(hass)
    entry = await start(hass, OLD)
    names = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    for old in (
        "forecast_bill", "current_bill", "previous_cycle_bill", "ft_surcharge", "cycle_energy", "forecast_energy", "current_tier",
        "energy_to_next_tier", "price_of_next_kwh", "average_price", "days_left_in_cycle",
    ):
        assert f"sensor.powerbill_forecast_{old}" in names
    assert "button.powerbill_forecast_meter_read_now" in names
    assert "binary_sensor.powerbill_forecast_top_tier" in names and "binary_sensor.powerbill_forecast_over_budget" not in names
    state = hass.states.get("sensor.powerbill_forecast_forecast_bill")
    data = state.attributes["card_data"]
    days = round(data["forecast"]["days_total"])
    assert abs(data["forecast"]["kwh"] - days * 14.4) < 16
    assert data["service_fee"] == 24.62 and data["vat"] == 7.0 and len(data["tiers"]) == 3 and data["decimals"] == 2
    assert float(state.state) == data["forecast_bill"]["total"]
    # keys used by existing automations
    previous = data["previous"]
    assert {"kwh", "bill", "daily", "history", "cycle_start", "cycle_end", "ft", "tariff"} <= set(previous)
    assert {"energy", "ft", "service_fee", "subtotal", "vat", "total", "tiers"} <= set(previous["bill"])
    assert data["last_year"]["estimated"] is True and data["last_year"]["total"] > 1000
    current = hass.states.get("sensor.powerbill_forecast_current_bill")
    assert current.attributes["state_class"] == "total" and current.attributes["last_reset"] == data["cycle_start"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)


async def test_time_of_use_solar_budget(hass: HomeAssistant) -> None:
    await seed(hass)
    events = async_capture_events(hass, "powerbill_forecast_budget_exceeded")
    await start(
        hass,
        {
            "source_entity": METER, "meter_type": "lifetime", "reset_day": 1, "tariff": "custom", "currency": "EUR",
            "tiers": "0.30", "windows": "Peak 16:00-20:00 = 0.45\nNight 22:00-06:00 = -0.10", "service_fee": 10, "daily_fee": 0.2,
            "vat": 19, "levy": 5, "rebate": 2, "credit": 3, "demand_rate": 2, "ft_source": "fixed", "ft_value": 0.02,
            "budget": 50, "advance": 90, "export_entity": EXPORT, "feed_in": 0.08, "co2": 380,
        },
    )
    data = hass.states.get("sensor.powerbill_forecast_forecast_bill").attributes["card_data"]
    fb, kwh = data["forecast_bill"], data["forecast"]["kwh"]
    share = {w["name"]: w["kwh"] / kwh for w in fb["windows"]}
    assert abs(share["Peak"] - 4 / 24) < 0.01 and abs(share["Night"] - 8 / 24) < 0.01
    assert abs(fb["energy"] - kwh * (4 / 24 * 0.45 + 20 / 24 * 0.30 - 8 / 24 * 0.10)) < 0.6
    assert abs(fb["demand"] - 1.2) < 0.01 and fb["solar"] > 0 and fb["rebate"] > 0 and fb["credit"] == 3
    assert data["budget"]["exceeded"] and data["co2"]["forecast_kg"] == pytest.approx(kwh * 0.38, abs=0.1)
    assert data["advance"]["balance"] == pytest.approx(90 - fb["total"], abs=0.01)
    assert hass.states.get("binary_sensor.powerbill_forecast_over_budget").state == "on"
    assert hass.states.get("sensor.powerbill_forecast_price_window").state in ("Peak", "Night", "standard")
    assert sum(p["to"] - p["from"] for p in data["plan"]) == 1440
    assert len(events) == (1 if dt_util.now() - dt_util.parse_datetime(data["cycle_start"]) > timedelta(days=3) else 0)

    answer = await ask(hass, "appliance_cost", power=2000, duration=90)
    assert answer["kwh"] == 3 and answer["cost_cheapest"] <= answer["cost_now"]
    assert 22 <= dt_util.parse_datetime(answer["cheapest_start"]).hour or dt_util.parse_datetime(answer["cheapest_start"]).hour < 6
    answer = await ask(
        hass, "compare_tariffs", cycle="previous", custom=[{"name": "Flat", "tiers": "0.05"}, {"name": "Dear", "tiers": "0.9"}]
    )
    assert answer["cheapest"] == "Flat" and [r["tariff"] for r in answer["tariffs"]][-1] == "Dear"
    with pytest.raises(ServiceValidationError):
        await ask(hass, "compare_tariffs", custom=[{"name": "Broken", "tiers": "x=y"}])
    answer = await ask(hass, "calculate_bill", consumption=1000, export=0)
    assert answer["kwh"] == 1000 and answer["solar"] == 0 and answer["currency"] == "EUR"
    assert (await ask(hass, "calculate_bill", consumption=300, tariff="jp_tepco_30"))["total"] == round(1176.18 + 120 * 29.85 + 180 * 36.45)


async def test_dynamic_price(hass: HomeAssistant) -> None:
    await seed(hass)
    await start(
        hass,
        {"source_entity": METER, "meter_type": "lifetime", "reset_day": 1, "tariff": "custom", "currency": "EUR", "price_entity": PRICE,
         "vat": 25, "ft_source": "fixed", "co2_entity": PRICE},
    )
    data = hass.states.get("sensor.powerbill_forecast_forecast_bill").attributes["card_data"]
    assert data["dynamic"] and data["tiers"][0]["rate"] == pytest.approx(0.2 * 20 / 24 + 0.4 * 4 / 24, abs=0.02)
    assert data["bill"]["marginal_price"] == pytest.approx(0.25 * 1.25)
    assert hass.states.get("binary_sensor.powerbill_forecast_top_tier") is None


async def test_meter_reading_archive_and_diagnostics(hass: HomeAssistant) -> None:
    await seed(hass)
    entry = await start(hass, OLD)
    closed = async_capture_events(hass, "powerbill_forecast_cycle_closed")
    answer = await ask(hass, "meter_reading", consumption=473)
    assert answer["total"] == 1980.82 and answer["kwh"] == 473
    await hass.async_block_till_done()
    assert len(closed) == 1
    export = await ask(hass, "export_history")
    assert export["bills"][-1]["total"] == 1980.82 and "1980.82" in export["csv"]
    for language in ("en", "de", "ja"):
        report = await ask(hass, "build_report", language=language)
        assert report["total"] == 1980.82 and report["language"] == language
    info = await async_get_config_entry_diagnostics(hass, entry)
    assert info["tariff"]["key"] == "pea_1_2" and info["archive"]


async def test_comparison_respects_consumption_limits(hass: HomeAssistant) -> None:
    """PEA 1.1.1 ends at 150 kWh per month: never the cheapest for a large household, but for a small one."""
    await seed(hass, 70)
    await start(hass, OLD)
    answer = await ask(hass, "compare_tariffs", cycle="current")
    available = {r["key"]: r["available"] for r in answer["tariffs"]}
    assert available == {"pea_1_1": False, "mea_1_1": False, "pea_1_2": True, "mea_1_2": True, "pea_tou": True, "mea_tou": True}
    assert answer["cheapest"].startswith("PEA 1.1.2") and not answer["tariffs"][-1]["available"]


async def test_comparison_for_a_small_household(hass: HomeAssistant) -> None:
    await seed(hass, 70, 0.15)
    await start(hass, OLD)
    answer = await ask(hass, "compare_tariffs", cycle="current")
    assert all(r["available"] for r in answer["tariffs"]) and "1.1" in answer["cheapest"] and "up to 150" in answer["cheapest"]


async def test_appliances_history_and_tariff_check(hass: HomeAssistant) -> None:
    await seed(hass)
    offer = "Cheap | 2.0 | 0\nNight | 9 | 0 | Night 22:00-06:00 = 1"
    entry = await start(hass, {**OLD, "appliances": [EXPORT], "offers": offer})
    data = hass.states.get("sensor.powerbill_forecast_forecast_bill").attributes["card_data"]
    # history: the statistics cover 420 days
    assert len(data["bills"]) == 12 and [b["date"] for b in data["bills"]] == sorted(b["date"] for b in data["bills"])
    assert data["bills"][0]["estimated"] is True and data["bills"][-1]["total"] == data["previous"]["bill"]["total"]
    # appliances: 0.1 of 0.6 kWh per hour
    plug, other = data["appliances"]
    assert plug["percent"] == pytest.approx(16.7, abs=0.4) and other["entity"] is None
    assert plug["cost"] + other["cost"] == pytest.approx(data["bill"]["total"], abs=0.02)
    costs = [s for s in hass.states.async_all("sensor") if "cost" in s.entity_id]
    assert len(costs) == 1 and float(costs[0].state) == plug["cost"]
    # tariff check: own tariff, time-of-use of the same utility and both offers; nothing of MEA, nothing limited to 150 kWh
    check = data["tariff_check"]
    names = {r["tariff"]: r for r in check["rows"]}
    assert set(names) == {"PEA 1.1.2 Residential (over 150 kWh/month)", "PEA 1.2 Residential time-of-use", "Cheap", "Night"}
    assert check["best"] == "Cheap" and check["bills"] == 12 and check["saving"] == -names["Cheap"]["difference"] > 0
    kwh = sum(b["kwh"] for b in data["bills"]) / 12
    assert names["Cheap"]["total"] == pytest.approx(kwh * (2.0 + 0.1623) * 1.07, abs=0.1)
    assert names["Night"]["total"] == pytest.approx(kwh * (9 * 16 / 24 + 8 / 24 + 0.1623) * 1.07, abs=0.5)
    assert float(hass.states.get("sensor.powerbill_forecast_possible_saving_with_another_tariff").state) == check["saving"]
    # an appliance that is removed takes its entity along
    hass.config_entries.async_update_entry(entry, options=OLD)
    await hass.async_block_till_done()
    assert not [s for s in hass.states.async_all("sensor") if "cost" in s.entity_id]
    data = hass.states.get("sensor.powerbill_forecast_forecast_bill").attributes["card_data"]
    assert data["appliances"] == [] and data["tariff_check"]["saving"] >= 0


async def test_new_installation_without_history(hass: HomeAssistant) -> None:
    await seed(hass, 3)
    await start(hass, {**OLD, "appliances": ["sensor.not_there"]})
    data = hass.states.get("sensor.powerbill_forecast_forecast_bill").attributes["card_data"]
    assert data["bills"] == [] and data["tariff_check"] is None and data["appliances"][0]["kwh"] == 0


async def test_missing_meter_and_expired_tariff(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2028-01-10 12:00:00+00:00")
    hass.states.async_set(METER, 100, {"unit_of_measurement": "kWh", "device_class": "energy"})
    entry = await start(hass, {"source_entity": METER, "meter_type": "cycle", "reset_day": 1, "tariff": "vn_evn", "ft_source": "fixed"})
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, f"tariff_expired_{entry.entry_id}")
    data = hass.states.get("sensor.powerbill_forecast_current_bill")
    assert float(data.state) == pytest.approx(100 * 1901 * 1.10)  # the reduced VAT of 8 % ended on 31 December 2026
    hass.states.async_remove(METER)
    await hass.data[DOMAIN][entry.entry_id].async_refresh()
    assert issues.async_get_issue(DOMAIN, f"meter_missing_{entry.entry_id}")
    await hass.config_entries.async_remove(entry.entry_id)
    assert not issues.async_get_issue(DOMAIN, f"meter_missing_{entry.entry_id}")


async def test_setup_dialog(hass: HomeAssistant) -> None:
    await seed(hass, 40)
    hass.config.country = "CA"
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["step_id"] == "user"
    tariff = next(k for k in flow["data_schema"].schema if k == "tariff")
    assert tariff.default() == "ca_qc_d"

    async def go(**data):
        return await hass.config_entries.flow.async_configure(flow["flow_id"], data)

    step = await go(name="Home", source_entity=METER, meter_type="lifetime", tariff="custom", reset_day=15, cycle_months="2", anchor_month=1)
    assert step["step_id"] == "prices"
    step = await go(tier_basis="cycle", tier_mode="progressive")
    assert step["errors"] == {"tiers": "tiers_required"}
    step = await go(tiers="a=b", tier_basis="cycle", tier_mode="progressive", windows="x", season_tiers="0.3", holidays="Mars")
    assert step["errors"] == {"holidays": "invalid_holidays", "tiers": "invalid_tiers", "windows": "invalid_windows", "season_months": "invalid_months"}
    step = await go(tiers="600=0.11; *=0.13", tier_basis="month", tier_mode="progressive", windows="Peak mon-fri 16:00-21:00 = +0.05", holidays="ca-on")
    assert step["step_id"] == "charges"
    step = await go(ft_source="entity", currency="dollar")
    assert step["errors"] == {"ft_entity": "ft_entity_required", "currency": "invalid_currency"}
    step = await go(ft_source="fixed", currency="cad", vat=13)
    assert step["step_id"] == "extras"
    step = await go(net_metering=False, export_entity=METER)
    assert step["errors"] == {"export_entity": "same_entity"}
    step = await go(net_metering=False, budget=200)
    assert step["step_id"] == "compare"
    step = await go(appliances=[METER], offers="Broken", runtime_appliances="climate.bedroom | many")
    assert step["errors"] == {"appliances": "main_meter", "offers": "invalid_offers", "runtime_appliances": "invalid_runtime"}
    step = await go(offers="Flat | 0.12 | 5")
    assert step["step_id"] == "solar"
    step = await go(solar_kwp=5)
    assert step["errors"] == {"solar_yield": "yield_required"}
    step = await go()
    assert step["type"] is FlowResultType.CREATE_ENTRY and step["title"] == "Home"
    assert step["data"]["currency"] == "CAD" and "name" not in step["data"]
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    data = hass.states.get("sensor.home_forecast_bill").attributes["card_data"]
    assert data["tiers"][0]["to"] == 1200

    # change to a built-in tariff: the old prices, fees and the currency must disappear
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["type"] is FlowResultType.MENU and menu["menu_options"] == ["meter", "prices", "charges", "extras", "compare", "solar"]
    step = await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": "meter"})
    step = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"source_entity": METER, "meter_type": "lifetime", "tariff": "ca_on_tou", "reset_day": 1}
    )
    assert step["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "tiers" not in entry.options and "vat" not in entry.options and entry.options["budget"] == 200
    data = hass.states.get("sensor.home_forecast_bill").attributes["card_data"]
    assert data["tariff"] == "Ontario RPP time-of-use" and data["rebate"] == 15.7 and data["plan"]

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    again = await hass.config_entries.flow.async_configure(
        again["flow_id"], {"name": "Two", "source_entity": METER, "meter_type": "lifetime", "tariff": "ca_bc_tiered", "reset_day": 1}
    )
    assert again["type"] is FlowResultType.ABORT


async def test_options_of_the_old_version(hass: HomeAssistant) -> None:
    await seed(hass, 40)
    entry = await start(hass, OLD)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    assert menu["menu_options"] == ["meter", "charges", "extras", "compare", "solar"]
    step = await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": "extras"})
    step = await hass.config_entries.options.async_configure(menu["flow_id"], {"net_metering": False, "budget": 1500})
    assert step["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert {**OLD, "net_metering": False, "budget": 1500} == entry.options
    assert hass.states.get("sensor.powerbill_forecast_budget_used") is not None


async def test_every_builtin_tariff_loads(hass: HomeAssistant) -> None:
    from custom_components.powerbill_forecast.tariff import PRESETS

    await seed(hass, 70)
    for number, key in enumerate(PRESETS):
        entry = await start(hass, {"source_entity": METER, "meter_type": "lifetime", "reset_day": 5, "tariff": key, "ft_source": "fixed"}, f"T{number}")
        data = hass.states.get(f"sensor.t{number}_forecast_bill").attributes["card_data"]
        assert data["forecast_bill"]["total"] > 0, key
        assert await hass.config_entries.async_remove(entry.entry_id)


CARD = "sensor.powerbill_forecast_forecast_bill"


async def test_appliances_without_a_meter(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-20 03:00:00+00:00")
    await seed(hass, 40)
    hass.states.async_set("climate.bedroom", "cool", {"hvac_action": "cooling"})
    hass.states.async_set("switch.pump", "off")
    await async_wait_recording_done(hass)
    lines = "climate.bedroom | 1200 | Bedroom AC\nswitch.pump | 750"
    entry = await start(hass, {**OLD, "appliances": [EXPORT], "runtime_appliances": lines})
    coordinator = hass.data[DOMAIN][entry.entry_id]

    async def later(minutes: int) -> dict:
        freezer.tick(timedelta(minutes=minutes))
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        return {a["name"]: a for a in hass.states.get(CARD).attributes["card_data"]["appliances"]}

    rows = await later(60)
    assert rows["Bedroom AC"]["kwh"] == pytest.approx(1.2, abs=0.03) and rows["Bedroom AC"]["estimated"] is True
    metered = next(r for r in rows.values() if r["entity"] == EXPORT)
    assert metered["estimated"] is False
    # the thermostat is still on, but the compressor stops: no more energy
    hass.states.async_set("climate.bedroom", "cool", {"hvac_action": "idle"})
    hass.states.async_set("switch.pump", "on")
    await async_wait_recording_done(hass)
    rows = await later(120)
    assert rows["Bedroom AC"]["kwh"] == pytest.approx(1.2, abs=0.03)
    pump = next(r for r in rows.values() if r["entity"] == "switch.pump")
    assert pump["kwh"] == pytest.approx(1.5, abs=0.03)
    # a restart: the running time is kept, the time in between comes from the recorder
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(timedelta(minutes=60))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    rows = {a["entity"]: a for a in hass.states.get(CARD).attributes["card_data"]["appliances"]}
    assert rows["switch.pump"]["kwh"] == pytest.approx(2.25, abs=0.04)
    assert min(r["kwh"] for r in rows.values()) >= 0
    # an estimate can never be more than the measured consumption
    hass.config_entries.async_update_entry(entry, options={**OLD, "runtime_appliances": "switch.pump | 90000"})
    await hass.async_block_till_done()
    data = hass.states.get(CARD).attributes["card_data"]
    assert sum(a["kwh"] for a in data["appliances"]) == pytest.approx(data["kwh"], abs=0.02)
    assert len([s for s in hass.states.async_all("sensor") if "cost" in s.entity_id]) == 1


async def test_solar_check(hass: HomeAssistant) -> None:
    await seed(hass)
    hass.config.latitude, hass.config.longitude = 13.75, 100.5
    await hass.config.async_set_time_zone("Asia/Bangkok")
    solar = {"solar_kwp": 5, "solar_yield": 1400, "solar_price": 165000, "solar_battery": 0, "solar_feed_in": 2.2}
    entry = await start(hass, {**OLD, **solar})
    check = hass.states.get(CARD).attributes["card_data"]["solar_check"]
    assert check["bills"] == 12 and check["before"] > check["after"] and 0 < check["self_sufficient"] < 60
    assert check["production_kwh"] == pytest.approx(5 * 1400 / 12, rel=0.05)
    assert check["saving"] == pytest.approx(check["before"] - check["after"], abs=0.02)
    assert check["payback"] == pytest.approx(165000 / check["saving_year"], abs=0.1)
    assert float(hass.states.get("sensor.powerbill_forecast_possible_saving_with_solar").state) == check["saving"]
    battery = await ask(hass, "simulate_solar", kwp=5, yield_per_kwp=1400, battery=10)
    assert battery["self_sufficient"] > check["self_sufficient"] and battery["payback"] is None and battery["currency"] == "THB"
    nothing = await ask(hass, "simulate_solar", kwp=5, yield_per_kwp=1400, feed_in=0)
    assert nothing["saving"] < check["saving"]
    # without the size of a system there is no solar check
    hass.config_entries.async_update_entry(entry, options=OLD)
    await hass.async_block_till_done()
    assert hass.states.get(CARD).attributes["card_data"]["solar_check"] is None
    assert hass.states.get("sensor.powerbill_forecast_possible_saving_with_solar") is None


async def rows_of(hass: HomeAssistant, entity: str, values: list[tuple], total: bool) -> None:
    kind = StatisticMeanType.NONE if total else StatisticMeanType.ARITHMETIC
    rows, added = [], 0.0
    for when, value in values:
        added += value
        rows.append({"start": when, "state": added, "sum": added} if total else {"start": when, "mean": value, "min": value, "max": value})
    async_import_statistics(
        hass,
        {"has_mean": not total, "mean_type": kind, "has_sum": total, "name": None, "source": "recorder", "statistic_id": entity,
         "unit_of_measurement": "kWh" if total else "°C", "unit_class": "energy" if total else "temperature"},
        rows,
    )
    await async_wait_recording_done(hass)


async def house(hass: HomeAssistant, days: int, day_kwh, temperature=None) -> None:
    """Hourly statistics with a consumption and a temperature per day (day 1 = yesterday)."""
    midnight = dt_util.start_of_local_day()
    kwh, temps = [], []
    for back in range(days, 0, -1):
        for hour in range(24):
            when = dt_util.as_utc(midnight - timedelta(days=back)) + timedelta(hours=hour)
            kwh.append((when, day_kwh(back, hour)))
            if temperature:
                temps.append((when, temperature(back)))
    await rows_of(hass, METER, kwh, True)
    if temperature:
        await rows_of(hass, "sensor.outside", temps, False)
        hass.states.async_set("sensor.outside", 30, {"unit_of_measurement": "°C", "device_class": "temperature"})
    hass.states.async_set(METER, sum(v for _, v in kwh), {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"})


async def test_unusual_consumption(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-20 19:00:00+00:00")
    events = async_capture_events(hass, "powerbill_forecast_unusual_consumption")
    await house(hass, 30, lambda back, hour: (0.2 if back > 3 else 0.3) + (0.6 if 8 <= hour < 20 else 0) * (2.2 if back == 1 else 1 + 0.05 * (back % 3)))
    entry = await start(hass, OLD)
    state = hass.states.get("binary_sensor.powerbill_forecast_unusual_consumption")
    assert state.state == "on" and state.attributes["day"]["percent"] > 40 and state.attributes["base_load"]["alarm"] is True
    assert float(hass.states.get("sensor.powerbill_forecast_base_load").state) == pytest.approx(300)
    await hass.data[DOMAIN][entry.entry_id].async_refresh()
    await hass.async_block_till_done()
    assert len(events) == 1 and events[0].data["kinds"] == ["day", "base"]


async def test_no_warning_in_the_first_two_weeks(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-20 19:00:00+00:00")
    events = async_capture_events(hass, "powerbill_forecast_unusual_consumption")
    await house(hass, 10, lambda back, hour: 5.0 if back == 1 else 0.3)
    await start(hass, OLD)
    assert hass.states.get("binary_sensor.powerbill_forecast_unusual_consumption").state == "unknown" and not events


async def test_forecast_with_weather(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-11-28 19:00:00+00:00")

    def warm(back: int) -> float:
        return 27.0 + 4.0 * ((back // 5) % 3)

    await house(hass, 80, lambda back, hour: (8 + 1.5 * (warm(back) - 25)) / 24, warm)
    calls = []

    async def forecast(call):
        calls.append(call)
        today = dt_util.start_of_local_day()
        days = [{"datetime": (today + timedelta(days=i, hours=12)).isoformat(), "temperature": 40, "templow": 34} for i in range(7)]
        return {"weather.home": {"forecast": days}}

    hass.services.async_register("weather", "get_forecasts", forecast, supports_response=SupportsResponse.ONLY)
    hass.states.async_set("weather.home", "sunny", {"temperature_unit": "°C"})
    entry = await start(hass, {**OLD, "temperature_entity": "sensor.outside", "weather_entity": "weather.home"})
    fc = hass.states.get(CARD).attributes["card_data"]["forecast"]
    assert fc["weather"]["used"] is True and fc["weather"]["gain_percent"] >= 10
    # nothing is known about the quality of this forecast yet, so the usual temperature is used
    assert fc["weather"]["forecast_days"] == 0 and 27 <= fc["weather"]["temperature"] <= 35
    # five days on which it was 6 degrees too high: the forecast is corrected by that
    coordinator = hass.data[DOMAIN][entry.entry_id]
    midnight = dt_util.start_of_local_day()
    coordinator._saved["outlook"] = {(midnight - timedelta(days=b)).date().isoformat(): warm(b) + 6 for b in range(1, 7)}
    await coordinator.async_refresh()
    fc = hass.states.get(CARD).attributes["card_data"]["forecast"]
    assert fc["weather"]["forecast_days"] == 7 and len(calls) == 1
    # a sensor that says nothing about the consumption is not used
    hass.config_entries.async_update_entry(entry, options={**OLD, "temperature_entity": "sensor.not_there"})
    await hass.async_block_till_done()
    assert hass.states.get(CARD).attributes["card_data"]["forecast"]["weather"]["used"] is False
