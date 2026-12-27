# Changelog

## 0.4.0 - 2026-12-28

Appliances without a meter, a solar check, warnings, and a forecast that knows the weather. Existing setups keep working without any change.

### New
- **Cost of appliances without a meter**: running time x power for any switch, thermostat or other entity, marked as estimated. Together they never get more than what the real meters leave over
- **Solar check**: your last bills with solar panels and a battery, calculated hour by hour, with saving, own use, self-sufficiency and payback time. As a section of the card, a sensor and the action `simulate_solar`
- **Unusual consumption**: a warning after a day far above normal or when the base load keeps rising, as binary sensor, event, blueprint and on the card. No warnings in the first 14 days
- **Base load** sensor
- **Forecast with the weather**: with an outside temperature sensor, and a weather forecast if you like. It is tested with your own history every day and used only when it makes the forecast at least 10 % better

### Tariffs
- **Malaysia**: TNB Domestic General and Time of Use, with energy efficiency incentive, service tax and renewable energy fund
- **India**: MSEDCL (Maharashtra) residential

### Improved
- Entities of functions that you switch off are removed instead of staying unavailable
- Hourly values of meters in Wh or MWh are converted everywhere
- New card options `show_solar` and `show_alert`, all texts in 10 languages

## 0.3.0 - 2026-12-26

Where does the money go, and would another tariff be cheaper? The card now answers both. Existing setups keep working without any change.

### Save money
- **Tariff check**: compares your tariff with the other tariffs of your utility and with offers you enter, using your last 12 bills and the real consumption of every hour. The card says how much you would save per bill - or that you already have the best tariff
- **Cost per appliance**: choose the meters of single appliances; card and sensors show what each one adds to the bill
- **Saving tip**: how many kWh less per day keep you within the budget or in the cheaper tier, or what moving consumption out of the expensive hours brings
- **Billing history** on the card: the last 12 bills. Months before the installation are estimated from the long-term statistics
- **Blueprints** for a budget warning and for a new price tier

### Tariffs
- **Thailand**: PEA 1.2 and MEA 1.3 time-of-use
- **France**: EDF Tarif Bleu Base and Heures Creuses
- **Great Britain**: Ofgem price cap from January 2027
- **United States**: PG&E E-ELEC and EV2-A
- **Public holidays** for time-of-use tariffs: automatic for Thailand and Ontario, any other country or region for custom tariffs

### Improved
- `compare_tariffs` and `calculate_bill` use the real hours of the finished cycle instead of the habits of the last weeks
- New setup page **Appliances and tariff check**, all texts in 10 languages

## 0.2.1 - 2026-12-25

- **Tariff comparison**: tariffs with a consumption limit (PEA 1.1.1 and MEA 1.1, up to 150 kWh per month) are no longer named as the cheapest when you use more. They are marked with `available: false` and listed last

## 0.2.0 - 2026-12-25

Powerbill Forecast goes international: 18 built-in tariffs in 8 countries, 10 languages, and a tariff engine for contracts anywhere in the world. Existing setups keep working without any change.

### Tariffs
- **Built-in tariffs** for Vietnam (EVN), Taiwan (Taipower), South Korea (KEPCO), Japan (TEPCO 30-60 A), Indonesia (PLN), Canada (Hydro-Quebec, BC Hydro, Ontario tiered and time-of-use) and South Africa (Cape Town), next to PEA and MEA in Thailand. Tariffs of your country are listed first
- **Time-of-use windows** by hour, weekday and month - as an own price or as an adjustment on top of the tiers
- **Dynamic prices** from an entity (Nord Pool, Tibber, EPEX and similar): every hour is charged at its own price; cents and prices per MWh are converted
- **Seasonal tiers**, e.g. summer prices
- **Tier limits per billing cycle, per month or per day**
- **Slab tariffs**: all kWh at the price of the tier reached
- **Fixed fee per tier reached**
- **Billing cycles of 1, 2, 3, 6 or 12 months**
- **Daily standing charge**
- **Demand charge** for the highest hourly power
- **Levy, rebate, fixed credit and minimum bill**
- **Amounts without decimals** for currencies such as JPY, KRW, VND, IDR and TWD

### Forecast and sensors
- **Solar export** with feed-in price or net metering
- **Budget** per billing cycle with sensor, warning and event `powerbill_forecast_budget_exceeded`
- **Advance payments**: expected refund or extra payment
- **Comparison with the same cycle last year**
- **CO2 emissions** from a fixed value or an entity
- **Binary sensors**: over budget, top tier, peak price
- **Event `powerbill_forecast_tier_reached`** when the next tier starts
- *Current bill* and *Cycle energy* now have a state class, so they get long-term statistics

### Actions
- `calculate_bill`: what would the bill be for another consumption or tariff?
- `compare_tariffs`: your real consumption in other tariffs and your own offers, sorted by price
- `appliance_cost`: cost of one run and the cheapest start within 24 hours
- `export_history`: all finished bills as a list and CSV (the last 60 bills are kept)

### Card and report
- **New card design** with an isometric glass staircase, budget bar, 24-hour price clock, solar, CO2 and advance payments
- **Four colour themes** (neon, gold, light, ocean) or automatic light/dark, a **compact mode**, and a tap on the amounts opens the details
- **10 languages**: English, German, Spanish, French, Italian, Japanese, Dutch, Polish, Brazilian Portuguese and Thai - for setup, entities, actions, card and bill report, with local number and date formats

### Setup and maintenance
- **Setup in clear steps**; under *Configure* every topic can be changed on its own
- **Repair hints** when the energy meter is missing or built-in prices have expired
- **Diagnostics download** for bug reports
- The stored bills are deleted together with the integration entry

### Good to know when updating
- The bill report now uses the language of Home Assistant. Set `language: en` in `powerbill_forecast.build_report` to keep it in English
- The new card design is used automatically. Reload the browser once after the update

## 0.1.5 - 2026-11-27

- **Safe rendering:** Card: apart from the known text fields every value of the bill data is forced to a number before it goes into the markup; an invalid date shows "–" instead of stopping the card.

## 0.1.4 - 2026-11-24

- **Currency symbol escaped** in the card and in the bill e-mail, and the currency must now be a three-letter ISO code (e.g. THB, EUR) in the setup and options form
- **Button "Meter read now"** shows a clear error message instead of a traceback when the meter has no statistics for the period

## 0.1.3 - 2026-11-24

- **Bill e-mail on tablets**: the meter reading box shows the date only, the time moved to the meter check line - the wide box made Gmail on tablets squeeze the usage history and hide the daily energy bars
- **Meter reading during the day**: the daily energy counts only the part of the reading day that belongs to the cycle - the morning before a 12:20 reading is no longer missing, and the next cycle starts with the afternoon

## 0.1.2 - 2026-11-24

- **Meter reading**: new action `powerbill_forecast.meter_reading` (date and time from the bill, optional consumption from the bill) and button **Meter read now** - the bill ends exactly at the utility's reading, the next cycle continues from there
- **Meter check** in the report: consumption on the bill vs. your Home Assistant meter
- **Satang-exact bills**: every line (energy, Ft, subtotal, VAT) is rounded before it is added up, like the paper bill
- **Blueprint survives restarts**: the report no longer waits for hours after the cycle closes - it is sent at the send time (or right away after a meter reading), even if Home Assistant restarted in between. Re-import the blueprint to update

## 0.1.1 - 2026-11-23

- **New Thai residential tariff** (valid from the September 2026 bills) in the PEA / MEA presets: first 200 kWh at 3.0000, 201-400 at 4.1584, from 401 at 4.3583 THB/kWh. Checked against real PEA bills to the satang
- **Bill report e-mail laid out like a paper electricity bill**: bill period, meter reading date, consumption, charges in the usual order (energy with tier lines, service charge, Ft, total, VAT), total amount to pay and a six-month usage history
- Usage history of the last cycles from the long-term statistics

## 0.1.0 - 2026-11-22

First stable release.

- Tiered electricity bills for Thailand (PEA / MEA 1.1.1 and 1.1.2) and fully custom tiered tariffs, with service fee and VAT
- Ft surcharge fetched automatically from the official PEA website (twice a day, last value kept when the page is down)
- Billing cycle on any day of the month, utility meters and lifetime meters
- Month-end forecast from the cycle average, the last 7 days and the previous cycle
- 11 sensors: forecast bill, current bill, previous cycle bill, Ft surcharge, cycle and forecast energy, tier, energy to next tier, price of the next kWh, average price, days left
- Finished cycle frozen as the bill, action `powerbill_forecast.build_report` and a blueprint that emails the monthly bill report
- `custom:powerbill-forecast-card` with animated tier staircase, daily energy bars and bill details

## 0.1.0b3 - 2026-11-21

- Daily energy of a cycle no longer includes the meter reading day of the next cycle (the recorder returned one day too many - extra bar in card and bill report)

## 0.1.0b2 - 2026-11-21

- **Ft from the official PEA website**: new Ft source "Official PEA website" (default in Thailand), fetched twice a day, last value kept when the page is down, event `powerbill_forecast_ft_changed`
- New sensor **Ft surcharge** with period, source and last download
- **Monthly bill report**: the finished cycle is frozen as the bill, event `powerbill_forecast_cycle_closed`, action `powerbill_forecast.build_report` (subject, HTML, text) and blueprint to send it
- Card shows the Ft period
- Setups from 0.1.0b1 keep their Ft entity or fixed value - switch to the PEA website under Configure

## 0.1.0b1 - 2026-11-21

First beta.

- Integration `powerbill_forecast` with config and options flow
- Tariff presets for Thailand (PEA / MEA 1.1.1 and 1.1.2) and fully custom tiered tariffs
- Fuel adjustment (Ft) as a fixed value or from any sensor, service fee and VAT
- Billing cycle on any day of the month, utility meters and lifetime meters
- Month-end forecast that blends the cycle average with the last 7 days
- 10 sensors: forecast bill, current bill, previous cycle bill, cycle and forecast energy, tier, energy to next tier, price of the next kWh, average price, days left
- `custom:powerbill-forecast-card` with animated tier staircase, daily energy bars and bill details
