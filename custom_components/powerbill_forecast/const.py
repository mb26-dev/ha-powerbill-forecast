"""Constants for Powerbill Forecast."""

DOMAIN = "powerbill_forecast"
VERSION = "0.4.0"

CARD_FILE = "powerbill-forecast-card.js"
URL_FRONTEND = "/powerbill_forecast_static"

CONF_SOURCE = "source_entity"
CONF_METER_TYPE = "meter_type"
CONF_RESET_DAY = "reset_day"
CONF_TARIFF = "tariff"
CONF_TIERS = "tiers"
CONF_SERVICE_FEE = "service_fee"
CONF_VAT = "vat"
CONF_CURRENCY = "currency"
CONF_FT_ENTITY = "ft_entity"
CONF_FT_VALUE = "ft_value"
CONF_FT_SOURCE = "ft_source"
CONF_CYCLE_MONTHS = "cycle_months"
CONF_ANCHOR_MONTH = "anchor_month"
CONF_TIER_BASIS = "tier_basis"
CONF_TIER_MODE = "tier_mode"
CONF_SEASON_TIERS = "season_tiers"
CONF_SEASON_MONTHS = "season_months"
CONF_WINDOWS = "windows"
CONF_PRICE_ENTITY = "price_entity"
CONF_DAILY_FEE = "daily_fee"
CONF_DEMAND_RATE = "demand_rate"
CONF_LEVY = "levy"
CONF_REBATE = "rebate"
CONF_CREDIT = "credit"
CONF_MINIMUM = "minimum"
CONF_BUDGET = "budget"
CONF_ADVANCE = "advance"
CONF_EXPORT_ENTITY = "export_entity"
CONF_FEED_IN = "feed_in"
CONF_NET_METERING = "net_metering"
CONF_CO2 = "co2"
CONF_CO2_ENTITY = "co2_entity"
CONF_HOLIDAYS = "holidays"
CONF_APPLIANCES = "appliances"
CONF_OFFERS = "offers"
CONF_RUNTIME = "runtime_appliances"
CONF_TEMPERATURE = "temperature_entity"
CONF_WEATHER = "weather_entity"
CONF_SOLAR_KWP = "solar_kwp"
CONF_SOLAR_YIELD = "solar_yield"
CONF_SOLAR_PRICE = "solar_price"
CONF_SOLAR_BATTERY = "solar_battery"
CONF_SOLAR_FEED_IN = "solar_feed_in"

FT_SOURCE_PEA = "pea"  # official PEA website (same Ft for PEA and MEA)
FT_SOURCE_ENTITY = "entity"
FT_SOURCE_FIXED = "fixed"

METER_CYCLE = "cycle"  # resets at the start of every billing cycle (utility meter)
METER_LIFETIME = "lifetime"  # keeps counting up forever (smart plug / energy meter total)

DEFAULT_NAME = "Powerbill Forecast"
DEFAULT_RESET_DAY = 1
DEFAULT_TARIFF = "pea_1_2"

UPDATE_MINUTES = 10
RECENT_DAYS = 7

FT_REFRESH_HOURS = 12
CLOSE_DELAY_HOURS = 2  # wait for the statistics of the last hour before closing a cycle
READING_WINDOW_DAYS = 5  # a meter reading this close to the cycle change replaces the automatic close

EVENT_FT_CHANGED = "powerbill_forecast_ft_changed"
EVENT_CYCLE_CLOSED = "powerbill_forecast_cycle_closed"
EVENT_TIER_REACHED = "powerbill_forecast_tier_reached"
EVENT_BUDGET_EXCEEDED = "powerbill_forecast_budget_exceeded"
EVENT_UNUSUAL = "powerbill_forecast_unusual_consumption"

PROFILE_DAYS = 28  # how far back the time-of-use shares for the forecast look
REVIEW_BILLS = 12  # finished bills shown on the card and used for the tariff check
APPLIANCE_MINUTES = 5  # how often the appliance meters are read from the statistics
WEATHER_HOURS = 3  # how often the weather forecast is read
USUAL_DAYS = 32  # days read for the unusual consumption and the base load
BIAS_DAYS = 5  # forecast and sensor are compared for that many days before the forecast is used
ARCHIVE_LIMIT = 60  # finished bills kept for the history

SERVICE_CALCULATE = "calculate_bill"
SERVICE_COMPARE = "compare_tariffs"
SERVICE_APPLIANCE = "appliance_cost"
SERVICE_EXPORT = "export_history"
SERVICE_SOLAR = "simulate_solar"
SERVICE_BUILD_REPORT = "build_report"
SERVICE_METER_READING = "meter_reading"
