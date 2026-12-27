"""Weather model, unusual consumption and the solar calculation (no Home Assistant imports, unit-testable)."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from statistics import fmean, median

# ---------------------------------------------------------------------------- weather

WEATHER_DAYS = 60  # days the model learns from
WEATHER_MIN_DAYS = 35
WEATHER_BLOCK = 7  # the test forecasts whole weeks, like the rest of a billing cycle
WEATHER_GAIN = 0.9  # the error must be at least 10 % smaller than without the weather
_CARRY = 0.5  # part of the last week's deviation that is carried on (guests, holidays, a new appliance)


@dataclass(frozen=True)
class WeatherModel:
    """Daily consumption = base + slope x degrees above (cooling) or below (heating) a limit."""

    base: float
    slope: float
    limit: float
    sign: int  # 1 cooling, -1 heating
    offset: float = 0.0

    def day(self, temperature: float) -> float:
        return max(0.0, self.base + self.offset + self.slope * max(0.0, self.sign * (temperature - self.limit)))


def _line(xs: list[float], ys: list[float]) -> tuple[float, float, float] | None:
    """Least squares line: (squared error, base, slope); None when all x are the same."""
    mx, my = fmean(xs), fmean(ys)
    spread = sum((x - mx) ** 2 for x in xs)
    if spread < 1e-6:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / spread
    base = my - slope * mx
    return sum((base + slope * x - y) ** 2 for x, y in zip(xs, ys, strict=True)), base, slope


def fit_weather(days: list[tuple[float, float]]) -> WeatherModel | None:
    """Best model for (mean temperature, kWh) of consecutive days, oldest first."""
    if len(days) < 14:
        return None
    temps, kwh = [t for t, _ in days], [k for _, k in days]
    best: tuple[float, WeatherModel] | None = None
    low, high = math.floor(min(temps)) * 2, math.ceil(max(temps)) * 2
    for sign in (1, -1):
        for step in range(low, high + 1):
            limit = step / 2
            xs = [max(0.0, sign * (t - limit)) for t in temps]
            if sum(x > 0 for x in xs) < 7:
                continue  # a slope from a handful of days is chance
            line = _line(xs, kwh)
            if line and line[2] > 0 and (best is None or line[0] < best[0]):
                best = (line[0], WeatherModel(line[1], line[2], limit, sign))
    if best is None:
        return None
    model = best[1]
    recent = days[-WEATHER_BLOCK:]
    offset = _CARRY * fmean(k - model.day(t) for t, k in recent)
    return WeatherModel(model.base, model.slope, model.limit, model.sign, offset)


def check_weather(days: list[tuple[float, float]]) -> tuple[WeatherModel | None, float | None]:
    """The model when it really forecasts better than the average of the last week, and its gain in percent.

    Every test week is forecast only with the days before it, exactly like in real use.
    """
    if len(days) < WEATHER_MIN_DAYS:
        return None, None
    with_weather = without = 0.0
    for start in range(28, len(days) - WEATHER_BLOCK + 1, 3):
        past, block = days[max(0, start - WEATHER_DAYS) : start], days[start : start + WEATHER_BLOCK]
        model = fit_weather(past)
        actual = sum(k for _, k in block)
        plain = fmean(k for _, k in past[-WEATHER_BLOCK:]) * WEATHER_BLOCK
        without += abs(plain - actual)
        with_weather += abs((sum(model.day(t) for t, _ in block) if model else plain) - actual)
    if without <= 0:
        return None, None
    gain = round((1 - with_weather / without) * 100, 1)
    return (fit_weather(days[-WEATHER_DAYS:]) if with_weather <= WEATHER_GAIN * without else None), gain


# ---------------------------------------------------------------------------- unusual consumption

UNUSUAL_MIN_DAYS = 14
UNUSUAL_SHARE = 0.4  # 40 % above the usual day
UNUSUAL_MIN_KWH = 1.0
BASE_DAYS = 3  # the base load has to be higher on that many days in a row
BASE_SHARE = 0.25
BASE_MIN_W = 25.0


def unusual_day(days: list[float]) -> dict[str, float | bool] | None:
    """Is the last day far above the days before it? None without two weeks of history."""
    *past, last = days
    past = past[-28:]
    if len(past) < UNUSUAL_MIN_DAYS:
        return None
    usual = median(past)
    spread = 1.4826 * median(abs(v - usual) for v in past)
    limit = max(usual * (1 + UNUSUAL_SHARE), usual + 2.5 * spread, usual + UNUSUAL_MIN_KWH)
    percent = round((last / usual - 1) * 100) if usual > 0 else 0
    return {"alarm": last > limit, "kwh": round(last, 2), "usual": round(usual, 2), "percent": percent}


def base_load(hours: list[tuple[datetime, float]]) -> list[tuple[date, float]]:
    """Base load per day in W: the third lowest hour of every complete day."""
    days: dict[date, list[float]] = {}
    for when, kwh in hours:
        days.setdefault(when.date(), []).append(kwh)
    return [(day, round(sorted(values)[2] * 1000, 1)) for day, values in sorted(days.items()) if len(values) >= 20]


def rising_base(days: list[tuple[date, float]]) -> dict[str, float | bool] | None:
    """Has the base load been clearly higher for some days? None without two weeks of history."""
    values = [w for _, w in days]
    past, recent = values[-28 - BASE_DAYS : -BASE_DAYS], values[-BASE_DAYS:]
    if len(past) < UNUSUAL_MIN_DAYS:
        return None
    usual = median(past)
    limit = max(usual * (1 + BASE_SHARE), usual + BASE_MIN_W)
    return {"alarm": min(recent) > limit, "watt": round(median(recent)), "usual": round(usual)}


# ---------------------------------------------------------------------------- solar and battery

BATTERY_EFFICIENCY = 0.9  # charging and discharging together
BATTERY_HOURS = 2.0  # the battery can be charged or emptied in two hours


def sun_height(when: datetime, latitude: float, longitude: float) -> float:
    """Sine of the solar elevation, 0 at night (accurate to about a degree)."""
    utc = when.astimezone(timezone.utc)
    day = utc.timetuple().tm_yday + utc.hour / 24
    angle = 2 * math.pi * (day - 1) / 365
    declination = 0.006918 - 0.399912 * math.cos(angle) + 0.070257 * math.sin(angle) - 0.006758 * math.cos(2 * angle)
    declination += 0.000907 * math.sin(2 * angle)
    equation = 229.18 * (0.000075 + 0.001868 * math.cos(angle) - 0.032077 * math.sin(angle)
                         - 0.014615 * math.cos(2 * angle) - 0.040849 * math.sin(2 * angle))
    minutes = utc.hour * 60 + utc.minute + equation + 4 * longitude
    hour_angle = math.radians(minutes / 4 - 180)
    lat = math.radians(latitude)
    return max(0.0, math.sin(lat) * math.sin(declination) + math.cos(lat) * math.cos(declination) * math.cos(hour_angle))


def sun_year(year: int, latitude: float, longitude: float) -> float:
    """Sum of the solar heights of all hours of a year (every third day is enough)."""
    start = datetime(year, 1, 1, 0, 30, tzinfo=timezone.utc)
    return 3 * sum(
        sun_height(start + timedelta(days=3 * d, hours=h), latitude, longitude) for d in range(122) for h in range(24)
    ) * 365 / 366


def solar_hours(
    hours: list[tuple[datetime, float]], per_height: float, latitude: float, longitude: float, battery: float = 0.0
) -> tuple[list[tuple[datetime, float]], float, float]:
    """What is still bought from the grid in every hour, the export and the production.

    `per_height` is the energy per unit of solar height (production of a year / sun_year). The battery only
    stores own solar power; it starts half full, so that the first night is neither a gift nor a loss.
    """
    level, power = battery / 2, battery / BATTERY_HOURS
    grid, export, produced = [], 0.0, 0.0
    for when, kwh in hours:
        made = per_height * sun_height(when + timedelta(minutes=30), latitude, longitude)
        produced += made
        rest = kwh - made
        if rest < 0:
            stored = min(-rest, power, (battery - level) / BATTERY_EFFICIENCY)
            level += stored * BATTERY_EFFICIENCY
            export += -rest - stored
            rest = 0.0
        elif battery:
            taken = min(rest, power, level)
            level -= taken
            rest -= taken
        grid.append((when, rest))
    return grid, export, produced


def payback_years(price: float, saving_per_year: float, limit: float = 50.0) -> float | None:
    """Years until the price is saved; None when it takes longer than `limit`."""
    if price <= 0 or saving_per_year <= 0 or price / saving_per_year > limit:
        return None
    return round(price / saving_per_year, 1)


# ---------------------------------------------------------------------------- appliances without a meter

OFF_STATES = frozenset({"off", "unavailable", "unknown", "idle", "standby", "paused", "docked", "closed", "none", "", "false", "0"})
OFF_ACTIONS = frozenset({"off", "idle"})


def is_running(state: str, action: str | None = None) -> bool:
    """Does the appliance work in this state? The action of a thermostat says it better than its mode."""
    if state.lower() in ("unavailable", "unknown"):
        return False
    return action.lower() not in OFF_ACTIONS if action else state.lower() not in OFF_STATES


def running_seconds(changes: list[tuple[datetime, bool]], start: datetime, end: datetime) -> float:
    """Seconds in `running` between start and end; `changes` are (time, running), oldest first."""
    total, since, active = 0.0, start, False
    for when, running in changes:
        when = min(max(when, start), end)
        if active:
            total += (when - since).total_seconds()
        since, active = when, running
    return total + ((end - since).total_seconds() if active and end > since else 0.0)


def parse_runtime(text: str, valid: Callable[[str], bool]) -> tuple[tuple[str, float, str], ...]:
    """Appliances without a meter, one per line: `<entity> | <watts> | <name>` (the name is optional)."""
    found = []
    for line in (p.strip() for p in text.split("\n")):
        if not line:
            continue
        entity, *rest = (p.strip() for p in line.split("|"))
        if not valid(entity) or not rest or len(rest) > 2:
            raise ValueError("entity and watts are required")
        watts = float(rest[0].lower().removesuffix("w"))
        if not 0 < watts <= 100000:
            raise ValueError("invalid watts")
        found.append((entity, watts, rest[1][:60] if len(rest) > 1 else ""))
    if len(found) > 20 or len({e for e, _, _ in found}) != len(found):
        raise ValueError("too many or duplicate appliances")
    return tuple(found)
