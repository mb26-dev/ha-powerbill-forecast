<p align="center">
  <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/logo.png" alt="Powerbill Forecast" width="220">
</p>

<h1 align="center">⚡ Powerbill Forecast</h1>

<p align="center">
  <b>Your electricity bill, live - with a forecast for the end of the billing cycle.</b><br>
  Tiers, time-of-use, dynamic prices, solar, taxes and fees. For Home Assistant, anywhere in the world.
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=mb26-dev&repository=ha-powerbill-forecast&category=integration"><img src="https://img.shields.io/badge/HACS-Default-41BDF5?logo=homeassistantcommunitystore&logoColor=white" alt="HACS Default"></a>
  <a href="https://github.com/mb26-dev/ha-powerbill-forecast/releases"><img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/.github/badge-release.svg" alt="Release v0.4.0"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1%2B-18BCF2?logo=homeassistant&logoColor=white" alt="Home Assistant">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License MIT"></a>
  <a href="https://ko-fi.com/mb26dev"><img src="https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=ko-fi&logoColor=white" alt="Ko-fi"></a>
</p>

---

## 📸 Screenshots

<p align="center">
  <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/themes.png" alt="The card in four themes and four languages: Thailand, Japan, Quebec and Germany" width="100%">
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/card_savings.png" alt="Saving tip, cost per appliance, tariff check and billing history in English and German" width="80%">
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/card_solar.png" alt="Warnings, estimated appliances and the solar check in the gold and the light theme" width="80%">
</p>

| Tiers and budget | Time-of-use | Six tiers, two-month bill | Compact |
|:---:|:---:|:---:|:---:|
| <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/card_mobile.png" alt="Card on a phone" width="210"> | <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/card_tou.png" alt="Ontario time-of-use tariff with price clock and bill details" width="210"> | <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/card_steps.png" alt="Taiwan tariff with six tiers in the gold theme" width="210"> | <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/card_compact.png" alt="Compact card in the light theme" width="210"> |

---

## 🤔 Why

The energy dashboard multiplies your kWh with a price. A real electricity bill is more complicated: price steps, day and night prices, surcharges, standing charges, taxes, rebates. So the cost you see is wrong, and nobody tells you where the month will end.

Powerbill Forecast calculates your bill the way your utility does, and looks ahead:

- 💰 **Live bill** for the running billing cycle, line by line
- 🔮 **Forecast** of energy, tier and bill at the end of the cycle
- 🪜 **Tier tracking**: kWh and days left before the next, more expensive tier
- 🏷️ **Price of the next kWh** with everything included
- 🎯 **Budget** with warning before it is too late
- 🕐 **Time-of-use and dynamic prices**, with the cheapest start for your appliances
- ☀️ **Solar feed-in or net metering**
- 💡 **Tariff check**: with your real consumption, the card tells you how much another tariff would save you
- 🔌 **Cost per appliance**: what the fridge, the washing machine or the air conditioner adds to the bill
- ⏱️ **Appliances without a meter**: running time x power, clearly marked as estimated
- 🔆 **Solar check**: what solar panels and a battery would have saved on your last bills, and when they pay off
- 🚨 **Warnings** for an unusual day and for a rising base load
- 🌡️ **Weather-aware forecast**, used only if it is proven to be better for your home
- 🌱 **Saving tip**: how many kWh less per day keep you within the budget or in the cheaper tier
- 📊 **Billing history**: the last 12 bills at a glance
- 📧 **Bill report** by e-mail in 10 languages, ready to compare with the paper bill
- 📉 **Comparison** with the last cycle and with last year

## 🌍 Built-in tariffs

| Country | Tariffs | Prices valid from | Not included |
|---|---|---|---|
| 🇹🇭 Thailand | PEA 1.1.1, 1.1.2 and 1.2 time-of-use, MEA 1.1, 1.2 and 1.3 time-of-use, with public holidays (Ft read from the PEA website) | September 2026 | - |
| 🇻🇳 Vietnam | EVN residential, 5 tiers | November 2026 | - |
| 🇹🇼 Taiwan | Taipower residential, 6 tiers, summer prices | October 2025 | - |
| 🇰🇷 South Korea | KEPCO residential low voltage, summer tiers | May 2023, surcharges Q4 2026 | extra tier above 1,000 kWh in summer and winter |
| 🇯🇵 Japan | TEPCO Meter-Lighting B, 30 / 40 / 50 / 60 A | November 2026 | fuel adjustment and renewable levy: enter them as surcharge |
| 🇮🇩 Indonesia | PLN R-1 (1300-2200 VA), R-2 / R-3 | October 2026 | regional street lighting tax: enter it as levy |
| 🇲🇾 Malaysia | TNB Domestic General and Domestic Time of Use, with energy efficiency incentive | January 2027 | the fuel adjustment (AFA) changes every month: enter it as surcharge |
| 🇮🇳 India | MSEDCL Maharashtra LT I(B) Residential, single phase | April 2026 | monthly fuel adjustment (FAC): enter it as surcharge |
| 🇨🇦 Canada | Hydro-Québec Rate D, BC Hydro tiered, Ontario RPP tiered and time-of-use | April / November 2026 | BC rate riders; Ontario delivery and regulatory charges |
| 🇫🇷 France | EDF Tarif Bleu Base and Heures Creuses 6 kVA, Heures Creuses 9 kVA | August 2026, all taxes included | off-peak hours are set to 22:00-06:00; other hours: custom tariff |
| 🇬🇧 Great Britain | Ofgem price cap, average for direct debit | January to March 2027 | regional prices: enter yours as custom tariff |
| 🇺🇸 United States | PG&E E-ELEC and EV2-A | June 2026 | taxes, local fees, baseline plans (they depend on your climate zone) |
| 🇿🇦 South Africa | City of Cape Town Domestic | July 2026 | - |

Prices change. When built-in prices expire, Home Assistant shows a repair hint. **Is your utility missing?** Choose **Custom tariff** and enter the prices from your bill - or [open an issue](https://github.com/mb26-dev/ha-powerbill-forecast/issues) with a link to the official price list.

## 🧮 Any other tariff

| Your contract | What to enter |
|---|---|
| One price | `0.31` |
| Tiers | `150=3.24, 400=4.22, *=4.42` - upper kWh = price, `*` = everything above |
| Tiers with a fixed fee per step | `200=120\|910, 400=214.6\|1600, *=307.3\|7300` |
| Day and night | Price `0.31` and window `Night 22:00-06:00 = 0.24` |
| Peak and off-peak | `Peak mon-fri 07:00-11:00, 17:00-19:00 = 0.189` - one window per line |
| Different in summer | `Peak jun-sep mon-fri 16:00-21:00 = 0.52` |
| Grid fee by time of day | `High 17:00-20:00 = +0.05` - with a sign the value is added to the price |
| Cheap on public holidays | Enter the country or region, e.g. `TH` or `DE-BY`: on holidays the prices of a Sunday apply |
| Hourly market price | **Dynamic price from entity**, e.g. a Nord Pool, Tibber or EPEX sensor |

Tier limits can count per billing cycle, per month or per day. Standing charges, VAT, levies, rebates, credits, demand charges, a minimum bill and billing cycles of up to 12 months are set in the next step.

---

## 📦 Installation

### HACS / Home Assistant Marketplace (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mb26-dev&repository=ha-powerbill-forecast&category=integration)

1. Click the button above, or open HACS (**Settings → Marketplace** on Home Assistant 2026.11+), search for **Powerbill Forecast** and install it.
2. Restart Home Assistant.
3. **Settings → Devices & services → Add integration → Powerbill Forecast**.

<details>
<summary>Not showing up in HACS? Add it as a custom repository</summary>

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/mb26-dev/ha-powerbill-forecast`, type **Integration**.
2. Install **Powerbill Forecast** and restart Home Assistant.

</details>

### Manual

Copy `custom_components/powerbill_forecast` into your `config/custom_components` folder and restart Home Assistant.

The dashboard card is registered automatically - no resource to add.

---

## ⚙️ Setup

| Step | What you enter |
|---|---|
| **Meter and tariff** | Your kWh sensor (a utility meter that resets every cycle, or a total meter that only counts up), the tariff, the day of the meter reading and the length of the cycle |
| **Prices** | Only for *Custom tariff*: price or tiers, time windows, dynamic price, seasonal tiers |
| **Fees and taxes** | Service fee, daily charge, VAT, currency, surcharge per kWh, levy, rebate, credit, minimum bill, demand charge. Empty fields use the values of the tariff |
| **Budget, solar and CO₂** | Budget per cycle, monthly advance payment, outside temperature and weather forecast, export meter with feed-in price or net metering, CO₂ intensity |
| **Appliances and tariff check** | Energy meters of single appliances, appliances without a meter, and offers of other suppliers to compare |
| **Solar check** | Size, yearly yield and price of a solar system you are thinking about, battery, feed-in price |

Everything can be changed later under **Configure**, one topic at a time. Energy in Wh or MWh and prices in cents or per MWh are converted automatically.

### 🔌 Cost per appliance

Choose the energy meters of your appliances, for example smart plugs. The card shows the share of each appliance in the bill; what is left is "Other". Fees and taxes are spread evenly over all kWh, so the parts always add up to the bill. Each appliance also gets its own sensor.

#### Without a meter

Most appliances have no meter, but Home Assistant knows when they are running. Enter one per line: `entity | average watts | name`

```text
climate.bedroom | 900 | Bedroom AC
switch.water_pump | 750 | Water pump
```

The running time comes from the recorder and is added up over the whole billing cycle, also across restarts. A thermostat counts only while it is really heating or cooling, if it reports that (`hvac_action`). These appliances are marked as **estimated**, and together they never get more than what your real meters leave over. States that the recorder has already deleted, or entities excluded from it, cannot be counted.

### 🔆 Would solar panels pay off?

Enter the size of the system and its yearly yield per kWp - the [Global Solar Atlas](https://globalsolaratlas.info) and [PVGIS](https://re.jrc.ec.europa.eu/pvg_tools/en/) show it for your place. The card then calculates your last bills (up to 12) again, hour by hour: what you use directly, what goes through the battery, and what is fed into the grid. You see the saving per bill, the own use, the self-sufficiency and the years until the price is paid back.

It is an estimate: the sun is spread over the year by its height in the sky, without clouds on single days, shade or the direction of the roof. Loans, maintenance, ageing and future prices are not included. With a battery the real result is lower, above all where winters are dark, because cloudy days in a row empty it. To try other sizes without changing the settings, use the action `simulate_solar`.

### 🚨 Unusual consumption

Once a day the finished day is compared with your last weeks. **Unusual consumption** turns on when

- yesterday was more than 40 % above your usual day, and clearly outside the normal ups and downs, or
- the **base load**, what your home uses when nothing is going on, has been more than 25 % higher for three days in a row.

There is no warning in the first 14 days.

### 🌡️ Forecast with the weather

Air conditioning and heating follow the temperature. Choose an outside temperature sensor, and if you like a weather entity with a daily forecast. Every day the integration tests with your own history whether the weather would have made the forecast better. Only if the error is at least 10 % smaller, the weather is used and the card says so. It needs about five weeks of history. The attribute `card_data.forecast.weather` shows the result of the test.

### 💡 Would another tariff be cheaper?

The card compares your tariff with

- the **other tariffs of the same utility** (PEA, MEA, Ontario, EDF, PG&E), and
- the **offers you enter**, one per line: `name | price or tiers | monthly fee | time windows`

```text
Night saver | 0.31 | 12 | Night 22:00-06:00 = 0.22
Flat | 0.285 | 9.50
```

It takes up to 12 finished bills and the real consumption of every hour, so day and night prices are charged exactly as they would have been. The result is the average difference per bill. One-off costs, such as a new meter, are not included.

---

## 📈 Entities

| Entity | Description |
|---|---|
| **Forecast bill** | Bill expected at the end of the cycle (the card reads this one) |
| **Current bill** | Bill for the energy used so far |
| **Previous cycle bill** | Last finished cycle, frozen as the bill |
| **Same cycle last year** | Stored bill of last year, or last year's consumption at today's prices |
| **Cycle energy**, **Forecast energy** | kWh so far and at the end of the cycle |
| **Current tier**, **Energy to next tier** | Where you are and how much is left, with `days_to_next_tier` |
| **Price of next kWh**, **Average price** | With surcharge, levy, VAT and rebate |
| **Ft surcharge** | Surcharge per kWh in use, with source and period |
| **Days left in cycle** | Until the meter reading |
| **Budget used** · **Over budget** | With a budget |
| **Balance of advance payments** | Expected refund (+) or extra payment (-) |
| **Price window** · **Peak price** | With time-of-use windows; the attribute `today` holds the plan of the day |
| **Peak demand** | With a demand charge |
| **Solar credit** | With an export meter |
| **CO₂ emissions** | With a CO₂ intensity |
| **Possible saving with another tariff** | Average saving per bill, `0` when you have the best tariff. Attributes: `best`, `rows`, `bills` |
| **Possible saving with solar** | With the solar check: average saving per bill. Attributes: `payback`, `own_use`, `self_sufficient`, `saving_year` |
| **Base load** | Watts your home uses when nothing is going on, from yesterday |
| **Unusual consumption** | On after an unusual day or with a rising base load. Attributes: `day`, `base_load` |
| **Saving tip** | Amount you can still save, with `kind`, `kwh_per_day` and the goal (`tier` or `window`) |
| **Cost ...** | One per appliance, with `kwh`, `percent`, `forecast` and `estimated` |
| **Top tier** | On when the most expensive tier is reached |
| **Meter read now** (button) | Closes the bill at this moment |

Entity names follow the language of Home Assistant, and entity IDs are created from them once. Existing entity IDs do not change.

---

## 🖼️ Card

```yaml
type: custom:powerbill-forecast-card
entity: sensor.powerbill_forecast_forecast_bill
theme: gold
```

| Option | Default | Description |
|---|---|---|
| `entity` | auto | The **Forecast bill** sensor. Found automatically if you have only one |
| `title` | `Powerbill Forecast` | Card title |
| `theme` | `neon` | `neon`, `gold`, `light`, `ocean` or `auto` (light or dark like Home Assistant) |
| `language` | `auto` | `en`, `de`, `es`, `fr`, `it`, `ja`, `nl`, `pl`, `pt-BR`, `th` |
| `compact` | `false` | Only the amounts, the progress, the budget and the prices |
| `show_chips` | `true` | Price of the next kWh, distance to the next tier, average price, surcharge |
| `show_stairs` | `true` | Tier staircase |
| `show_extras` | `true` | Budget, price clock, solar, CO₂ and advance payments |
| `show_tip` | `true` | Saving tip |
| `show_appliances` | `true` | Cost per appliance |
| `show_check` | `true` | Tariff check |
| `show_solar` | `true` | Solar check |
| `show_alert` | `true` | Warnings for unusual consumption |
| `show_history` | `true` | The last 12 bills |
| `show_daily` | `true` | Daily energy bars (weeks for long cycles) |
| `show_breakdown` | `true` | Collapsible bill details |
| `animate` | `true` | Animations; *reduce motion* of the device is respected |

All options are available in the visual editor. The card works on phones and wall tablets.

---

## 🛠️ Actions

| Action | What it returns |
|---|---|
| `powerbill_forecast.calculate_bill` | The complete bill for any consumption, also in another built-in tariff |
| `powerbill_forecast.compare_tariffs` | Your consumption in other tariffs, sorted by price. Tariffs with a consumption limit you exceed are marked `available: false` and come last |
| `powerbill_forecast.appliance_cost` | Cost of one run, and the cheapest start within 24 hours |
| `powerbill_forecast.simulate_solar` | Your last bills with a solar system and a battery of any size |
| `powerbill_forecast.export_history` | All finished bills as a list and as CSV |
| `powerbill_forecast.build_report` | Subject, HTML and text of the bill report |
| `powerbill_forecast.meter_reading` | Closes the cycle at the utility's meter reading |

Compare your contract with offers you found:

```yaml
action: powerbill_forecast.compare_tariffs
data:
  cycle: previous
  custom:
    - name: Night saver
      tiers: "0.31"
      windows: "Night 22:00-06:00 = 0.22"
      service_fee: 12
    - name: Flat
      tiers: "0.285"
      service_fee: 9.5
response_variable: result
```

When should the washing machine start?

```yaml
action: powerbill_forecast.appliance_cost
data:
  power: 900
  duration: 120
response_variable: run
```

How much would a battery add?

```yaml
action: powerbill_forecast.simulate_solar
data:
  kwp: 5
  yield_per_kwp: 1400
  battery: 10
  price: 250000
  feed_in: 2.2
response_variable: solar
```

<details>
<summary>Keys of the built-in tariffs</summary>

`pea_1_1` · `pea_1_2` · `mea_1_1` · `mea_1_2` · `pea_tou` · `mea_tou` · `vn_evn` · `tw_taipower` · `kr_kepco` · `jp_tepco_30` · `jp_tepco_40` · `jp_tepco_50` · `jp_tepco_60` · `id_r1` · `id_r2` · `my_tnb` · `my_tnb_tou` · `in_msedcl` · `ca_qc_d` · `ca_bc_tiered` · `ca_on_tiered` · `ca_on_tou` · `fr_base` · `fr_hc` · `fr_hc_9` · `gb_cap` · `us_pge_elec` · `us_pge_ev2` · `za_capetown`

</details>

### Events

| Event | When |
|---|---|
| `powerbill_forecast_cycle_closed` | A billing cycle has finished |
| `powerbill_forecast_tier_reached` | A more expensive tier has started (`tier`, `marginal_price`) |
| `powerbill_forecast_budget_exceeded` | The forecast is above the budget, once per cycle (`budget`, `forecast`) |
| `powerbill_forecast_unusual_consumption` | An unusual day or a rising base load, once per day (`kinds`, `day`, `base_load`) |
| `powerbill_forecast_ft_changed` | PEA published a new Ft (`old`, `new`, `period`) |

### 🔔 Ready-made warnings

| Blueprint | What it does | |
|---|---|---|
| **Budget warning** | Once per cycle when the forecast is above the budget, with the saving tip | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmb26-dev%2Fha-powerbill-forecast%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpowerbill_forecast%2Fbudget_warning.yaml) |
| **New price tier** | When the next, more expensive tier starts | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmb26-dev%2Fha-powerbill-forecast%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpowerbill_forecast%2Ftier_warning.yaml) |
| **Unusual consumption** | After a day far above normal, or when the base load keeps rising | [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmb26-dev%2Fha-powerbill-forecast%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpowerbill_forecast%2Funusual_consumption.yaml) |

Choose your forecast and add the notification, for example with `title: "{{ warning_title }}"` and `message: "{{ warning_text }}"`.

---

## 📧 Bill report

The finished cycle is frozen as **your bill**. The report is laid out like a paper bill, so you can check it line by line - in the language of Home Assistant, or in the one you choose with `language`.

| English | Deutsch |
|:---:|:---:|
| <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/report.png" alt="Bill report in English" width="400"> | <img src="https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/docs/images/report_de.png" alt="Bill report in German" width="400"> |

### Blueprint
[![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmb26-dev%2Fha-powerbill-forecast%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpowerbill_forecast%2Fmonthly_bill_report.yaml)

The automation sends the report when a cycle closes - at the send time if that happens at night, right away after a recorded meter reading, and safe across restarts - and runs your send actions with the variables `report_subject`, `report_html`, `report_text`, `report_total` and `report_kwh`. Example for an SMTP e-mail:

```yaml
action: notify.send_message
target:
  entity_id: notify.my_mailbox
data:
  title: "{{ report_subject }}"
  message: "{{ report_text }}"
```

For HTML mail use the action of your mail integration with `html: "{{ report_html }}"`.

### 🧮 Match the paper bill exactly
The utility does not read the meter at midnight. To end the cycle at the real reading, record it - the bill is then closed right away and the report is sent:

- press **Meter read now** (button entity) when the meter reader has been, or
- use the action with the date and time printed on the bill - optionally with the consumption from the bill, which is then compared with your Home Assistant meter:

```yaml
action: powerbill_forecast.meter_reading
data:
  reading_time: "2026-11-23 12:20:00"
  consumption: 473
```

The next cycle continues exactly at this reading. Without a recorded reading the cycle closes automatically on the configured day. Every line of the bill is rounded to satang before it is added up, the same way PEA prints it.

### Try the report
`cycle: previous` is the finished bill, `cycle: current` the running cycle with forecast:

```yaml
action: powerbill_forecast.build_report
data:
  cycle: current
  language: en
response_variable: report
```

---

## ℹ️ Good to know

- The forecast is an estimate. The utility's own reading and rounding decide the final bill.
- The forecast blends the average of the running cycle with the last 7 days; right after the start of a cycle, the previous cycle fills the gap. Time windows follow your habits of the last 28 days.
- Time windows, dynamic prices and the demand charge need the long-term statistics of your energy meter (hourly values).
- Bills from the time before the installation are estimated from the long-term statistics at today's prices and marked as estimated.
- For seasonal prices, the month in the middle of the billing cycle decides.
- Thai tariff 1.1.1 applies only while you stay at or below 150 kWh per month; pick the tariff that is printed on your bill.
- The first finished cycle after the installation is stored quietly; reports start with the next meter reading.

## 🗣️ Languages

English, Deutsch, Español, Français, Italiano, 日本語, Nederlands, Polski, Português (Brasil) and ไทย. Did you find a mistake, or do you want to add your language? All texts are in one simple file per language in [`tools/i18n`](tools/i18n) - pull requests are welcome.

## 🙏 Support

If Powerbill Forecast helps you keep the bill down, a coffee keeps the next project going: [ko-fi.com/mb26dev](https://ko-fi.com/mb26dev)

## 📄 License

MIT
