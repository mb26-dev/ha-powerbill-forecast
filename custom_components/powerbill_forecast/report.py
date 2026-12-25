"""Bill report e-mail laid out like a paper electricity bill (pure functions, no Home Assistant imports).

E-mail clients are picky: only tables, inline styles, rgba() colours, no flexbox, no CSS variables.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any

PALETTE = ["#22d3ee", "#2dd4bf", "#4ade80", "#facc15", "#fb923c", "#f97316", "#ef4444"]

LOGO_URL = "https://raw.githubusercontent.com/mb26-dev/ha-powerbill-forecast/main/custom_components/powerbill_forecast/brand/icon.png"

PAGE = "#e8edf3"
PAPER = "#ffffff"
INK = "#0f172a"
MUTED = "#64748b"
LABEL_BG = "#ecfeff"
LABEL_INK = "#0e7490"
LINE = "#e2e8f0"
BAND = "#0b1220"
ACCENT = "#06b6d4"
TOTAL_BG = "#fefce8"
TOTAL_LINE = "#eab308"
FONT = "Segoe UI,Roboto,Helvetica,Arial,sans-serif"


def tier_color(i: int, n: int) -> str:
    """Same colour ramp as the card: cyan -> green -> yellow -> orange -> red."""
    if n <= 1:
        return PALETTE[0]
    pos = i / (n - 1) * (len(PALETTE) - 1)
    a = int(pos)
    b = min(len(PALETTE) - 1, a + 1)
    f = pos - a
    ca = [int(PALETTE[a][k : k + 2], 16) for k in (1, 3, 5)]
    cb = [int(PALETTE[b][k : k + 2], 16) for k in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(ca, cb))


def _rgba(hex_color: str, alpha: float) -> str:
    r, g, b = (int(hex_color[k : k + 2], 16) for k in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


TEXTS: dict[str, dict[str, Any]] = json.loads((Path(__file__).parent / "texts.json").read_text(encoding="utf-8"))

# thousands separator, decimal separator, date with numbers, symbol position
_FORMATS = {
    "en": (",", ".", "{d:02}/{m:02}/{y}", "front"),
    "th": (",", ".", "{d:02}/{m:02}/{y}", "front"),
    "ja": (",", ".", "{y}/{m:02}/{d:02}", "front"),
    "de": (".", ",", "{d:02}.{m:02}.{y}", "back"),
    "es": (".", ",", "{d:02}/{m:02}/{y}", "back"),
    "it": (".", ",", "{d:02}/{m:02}/{y}", "back"),
    "fr": ("\u202f", ",", "{d:02}/{m:02}/{y}", "back"),
    "pl": ("\u00a0", ",", "{d:02}.{m:02}.{y}", "back"),
    "nl": (".", ",", "{d:02}-{m:02}-{y}", "space"),
    "pt-BR": (".", ",", "{d:02}/{m:02}/{y}", "space"),
}


def pick_language(language: str | None) -> str:
    """The best available language for a code like 'de', 'pt' or 'es-419'."""
    wanted = (language or "en").replace("_", "-")
    if wanted in TEXTS:
        return wanted
    base = wanted.split("-")[0].lower()
    return next((code for code in TEXTS if code.split("-")[0] == base), "en")


class _Local:
    """Texts, numbers and dates in one language."""

    def __init__(self, language: str | None, symbol: str = "", decimals: int = 2) -> None:
        self.code = pick_language(language)
        self.texts = TEXTS[self.code]
        self.thousands, self.point, self.numeric, self.position = _FORMATS[self.code]
        self.symbol = symbol
        self.decimals = decimals

    def t(self, key: str, **values: Any) -> str:
        """Text for HTML; the inserted values must be escaped already."""
        return escape(self.raw(key)).format(**values)

    def raw(self, key: str) -> str:
        return self.texts[key]

    def num(self, v: float | None, d: int = 2) -> str:
        if v is None:
            return "-"
        return f"{v:,.{d}f}".replace(",", "\0").replace(".", self.point).replace("\0", self.thousands)

    def rate(self, v: float) -> str:
        """Price per kWh with four digits, or more when the tariff has them."""
        if abs(v) >= 1000:
            return self.num(v, 2 if v % 1 else 0)
        return self.num(v, 4 if round(v, 4) == round(v, 6) else 5)

    def amount(self, v: float | None) -> str:
        return self.num(v, self.decimals)

    def money(self, v: float | None, html: bool = True, d: int | None = None) -> str:
        """Amount with the currency symbol; the symbol is escaped for HTML (it can be any text the user typed)."""
        if v is None:
            return "-"
        sym = escape(self.symbol) if html else self.symbol
        value = self.num(v, self.decimals if d is None else d)
        if self.position == "front" and (len(self.symbol) <= 2 or self.symbol.endswith("$")):
            return f"{sym}{value}"
        if self.position == "space" and len(self.symbol) <= 3:
            return f"{sym}\u00a0{value}"
        return f"{value} {sym}"

    def date(self, day: date) -> str:
        return self.numeric.format(d=day.day, m=day.month, y=day.year)

    def short(self, day: date, year: bool = True) -> str:
        """'24 Oct 2026' in the usual order of the language."""
        if self.code == "ja":
            return (f"{day.year}年" if year else "") + f"{day.month}月{day.day}日"
        month = self.texts["_months"][0][day.month - 1]
        text = f"{day.day:02} {month}" if self.code == "en" else f"{day.day}{'.' if self.code == 'de' else ''} {month}"
        return f"{text} {day.year}" if year else text

    def month(self, day: date) -> str:
        if self.code == "ja":
            return f"{day.year}年{day.month}月"
        return f"{self.texts['_months'][1][day.month - 1]} {day.year}"


def _day(iso: str) -> date:
    return datetime.fromisoformat(iso).date()


def _last_day(end_iso: str) -> date:
    """Last day of the cycle: the day before a midnight change, the reading day for a meter reading."""
    end = datetime.fromisoformat(end_iso)
    return end.date() - timedelta(days=1) if (end.hour, end.minute, end.second) == (0, 0, 0) else end.date()


def _at_midnight(end_iso: str) -> bool:
    end = datetime.fromisoformat(end_iso)
    return (end.hour, end.minute, end.second) == (0, 0, 0)


def _reading_label(end_iso: str, loc: _Local) -> str:
    end = datetime.fromisoformat(end_iso)
    return loc.date(end.date()) if _at_midnight(end_iso) else f"{loc.date(end.date())} {end:%H:%M}"


def _period(start_iso: str, end_iso: str, loc: _Local) -> str:
    start = _day(start_iso)
    last = _last_day(end_iso)
    return f"{loc.short(start, start.year != last.year)} - {loc.short(last)}"


def _snapshot(data: dict[str, Any], which: str) -> dict[str, Any] | None:
    if which == "current":
        return {
            "cycle_start": data["cycle_start"],
            "cycle_end": data["cycle_end"],
            "kwh": data["kwh"],
            "ft": data["ft"],
            "ft_period": data.get("ft_period"),
            "tariff": data["tariff"],
            "bill": data["bill"],
            "daily": data.get("daily") or [],
            "before_kwh": data.get("previous_kwh"),
            "before_total": data.get("previous_total"),
            "co2_kg": (data.get("co2") or {}).get("kg"),
            "vat": data.get("vat"),
            "forecast_bill": data["forecast_bill"],
            "forecast": data["forecast"],
            "history": data.get("history") or [],
        }
    snap = data.get("previous")
    if snap and not snap.get("history"):
        snap = {**snap, "history": [h for h in data.get("history") or [] if not h.get("running")]}
    return snap


def _label_cell(label: str, value: str, width: str) -> str:
    return (
        f'<td width="{width}" valign="top" style="padding:3px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid {LINE};border-radius:6px;">'
        f'<tr><td style="background:{LABEL_BG};color:{LABEL_INK};font-size:10px;font-weight:700;letter-spacing:.5px;padding:4px 7px;border-radius:6px 6px 0 0;">{label}</td></tr>'
        f'<tr><td style="color:{INK};font-size:14px;font-weight:700;padding:6px 7px;white-space:nowrap;">{value}</td></tr>'
        "</table></td>"
    )


def _charge_row(label: str, detail: str, amount: str, strong: bool = False) -> str:
    weight = "800" if strong else "400"
    size = "14px" if strong else "13px"
    border = f"border-top:2px solid {INK};" if strong else f"border-top:1px solid {LINE};"
    return (
        f'<tr><td style="padding:7px 8px;{border}color:{INK};font-size:{size};font-weight:{weight};">{label}</td>'
        f'<td align="right" style="padding:7px 8px;{border}color:{MUTED};font-size:12px;white-space:nowrap;">{detail}</td>'
        f'<td align="right" style="padding:7px 8px;{border}color:{INK};font-size:{size};font-weight:{weight};white-space:nowrap;">{amount}</td></tr>'
    )


def _history_day(iso: str, loc: _Local) -> str:
    day = date.fromisoformat(iso)
    if loc.code == "ja":
        return f"{day:%y}/{day.month}/{day.day}"
    return f"{loc.short(day, False)} {day:%y}"


def _history(rows: list[dict[str, Any]], loc: _Local) -> str:
    rows = rows[:6]
    if not rows:
        return ""
    head = "".join(
        f'<td align="center" style="padding:5px 4px;border:1px solid {LINE};font-size:11px;color:{INK};font-weight:700;background:{LABEL_BG if r.get("running") else PAPER};">'
        f'{_history_day(r["date"], loc)}</td>'
        for r in rows
    )
    vals = "".join(
        f'<td align="center" style="padding:6px 4px;border:1px solid {LINE};font-size:13px;color:{INK};">{loc.num(r["kwh"], 0)}</td>'
        for r in rows
    )
    label = f'style="padding:5px 6px;border:1px solid {LINE};font-size:10px;font-weight:700;color:{LABEL_INK};background:{LABEL_BG};white-space:nowrap;"'
    return (
        f'<div style="font-size:12px;font-weight:700;color:{INK};margin:18px 0 6px;">{loc.t("r_history")}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">'
        f"<tr><td {label}>{loc.t("r_date")}</td>{head}</tr>"
        f"<tr><td {label}>{loc.t("r_kwh")}</td>{vals}</tr></table>"
    )


def _daily(snap: dict[str, Any], tiers: list[dict[str, Any]], loc: _Local) -> str:
    days = snap.get("daily") or []
    if not days:
        return ""
    n = len(tiers)
    count = len(days)
    average = sum(d["kwh"] for d in days) / count
    if count > 62:  # long billing cycles: one bar per week
        days = [{"date": days[k]["date"], "kwh": sum(d["kwh"] for d in days[k : k + 7])} for k in range(0, count, 7)]
    top = max((d["kwh"] for d in days), default=0) or 1
    cum = 0.0
    cells = []
    for d in days:
        cum += d["kwh"]
        idx = n - 1
        for k, t in enumerate(tiers):
            if t["to"] is None or cum <= t["to"]:
                idx = k
                break
        h = max(2, round(d["kwh"] / top * 44))
        cells.append(
            f'<td valign="bottom" style="padding:0 1px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
            f'<tr><td height="{h}" title="{d["date"]}: {d["kwh"]:.1f} kWh" style="height:{h}px;background:{tier_color(idx, n)};border-radius:2px 2px 0 0;font-size:0;line-height:0;">&nbsp;</td></tr></table></td>'
        )
    return (
        f'<div style="font-size:12px;font-weight:700;color:{INK};margin:18px 0 6px;">{loc.t("daily")} '
        f'<span style="font-weight:400;color:{MUTED};">&middot; {loc.t("r_daily", n=loc.num(average, 1))}</span></div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="height:46px;"><tr>{"".join(cells)}</tr></table>'
    )


def build_report(
    data: dict[str, Any], which: str = "previous", version: str = "", language: str | None = "en"
) -> dict[str, Any] | None:
    """Subject, HTML and plain text of the bill report for the finished ('previous') or running cycle."""
    snap = _snapshot(data, which)
    if not snap:
        return None
    sym = data.get("symbol") or ""
    decimals = data.get("decimals")
    loc = _Local(language, sym, 2 if decimals is None else decimals)
    tiers = snap.get("tier_steps") or data["tiers"]
    n = len(tiers)
    bill = snap["bill"]
    vat = data.get("vat") if snap.get("vat") is None else snap["vat"]
    period = _period(snap["cycle_start"], snap["cycle_end"], loc)
    month = _last_day(snap["cycle_end"])
    running = which == "current"
    name = escape(data.get("name") or "Powerbill Forecast")
    tariff_name = escape(snap.get("tariff") or "")
    thai = data.get("currency") == "THB"
    subject = f"⚡ {loc.raw('r_subject').format(month=loc.month(month), amount=loc.money(bill['total'], html=False))}"
    subject += f" ({loc.raw('r_so_far')})" if running else ""

    info_top = "".join(
        [
            _label_cell(loc.t("r_tariff"), tariff_name.split(" Residential")[0] or "-", "25%"),
            _label_cell(loc.t("r_period"), f"{month:%m/%Y}", "25%"),
            # date only: a long, non-wrapping box widens the mail and some clients (Gmail on tablets) then squeeze the charts
            _label_cell(
                loc.t("r_reading"), loc.date(datetime.fromisoformat(snap["cycle_end"]).date()) + (f" ({loc.t('r_next')})" if running else ""), "25%"
            ),
            _label_cell(loc.t("r_consumption"), f"{loc.num(bill['kwh'], 2)} kWh", "25%"),
        ]
    )
    info_bottom = "".join(
        [
            _label_cell(loc.t("r_cycle"), period, "50%"),
            _label_cell(loc.t("r_tier"), loc.t("r_of", a=bill["current_tier"], b=n), "25%"),
            _label_cell(loc.t("r_average"), f"{loc.money(bill.get('average_price'), d=2)}/kWh", "25%"),
        ]
    )

    meter_check = ""
    read_at = _reading_label(snap["cycle_end"], loc)
    parts = [] if running or _at_midnight(snap["cycle_end"]) else [loc.t("r_read_at", t=read_at)]
    if snap.get("utility_kwh") is not None and snap.get("ha_kwh"):
        dev = (snap["ha_kwh"] - snap["utility_kwh"]) / snap["utility_kwh"] * 100 if snap["utility_kwh"] else 0.0
        parts.append(
            f'{loc.t("r_utility")} <b style="color:{INK};">{loc.num(snap["utility_kwh"], 2)} kWh</b>'
            f' &middot; Home Assistant <b style="color:{INK};">{loc.num(snap["ha_kwh"], 2)} kWh</b> ({"+" if dev >= 0 else ""}{loc.num(dev, 1)}%)'
        )
    if snap.get("co2_kg") is not None:
        parts.append(f'CO&#8322; <b style="color:{INK};">{loc.num(snap["co2_kg"], 1)} kg</b>')
    if parts:
        meter_check = f'<div style="font-size:11px;color:{MUTED};margin:6px 3px 0;">{" &middot; ".join(parts)}</div>'

    def percent(value: float | None) -> str:
        if not value:
            return ""
        digits = next(d for d in range(4) if d == 3 or round(value, d) == round(value, 6))
        return f" {loc.num(value, digits)}%"

    detail_style = f"color:{MUTED};font-size:11px;"
    detail_rows = []
    single = n == 1 and bool(bill.get("windows"))
    for i, r in enumerate(bill["tiers"]):
        if r["kwh"] <= 0:
            continue
        dot = f'<span style="display:inline-block;width:7px;height:7px;border-radius:4px;background:{tier_color(i, n)};margin-right:5px;"></span>'
        upper = "+" if r["to"] is None else f"-{loc.num(r['to'], 0)}"
        label = loc.t("standard") if single else f"{loc.t('r_units')} {loc.num(r['from'] + 1, 0)}{upper}"
        detail_rows.append((f"{dot}{label}", r["kwh"], r["rate"], r["cost"]))
    for w in bill.get("windows") or []:
        if w["kwh"] > 0:
            detail_rows.append((escape(str(w["name"])), w["kwh"], w["rate"], w["cost"]))
    tier_lines = [
        f'<tr><td style="padding:2px 8px 2px 22px;{detail_style}">{label}</td>'
        f'<td align="right" style="padding:2px 8px;{detail_style}white-space:nowrap;">{loc.num(kwh, 2)} kWh &times; {loc.rate(rate)}</td>'
        f'<td align="right" style="padding:2px 8px;{detail_style}white-space:nowrap;">{loc.amount(cost)}</td></tr>'
        for label, kwh, rate, cost in detail_rows
    ]
    ft_label = "r_ft" if thai else "surcharge"
    ft_detail = f"{loc.rate(snap['ft'])} {escape(sym)}/kWh" if snap.get("ft") else ""
    if snap.get("ft_period"):
        ft_detail += f" &middot; {escape(str(snap['ft_period']))}"
    # label key, detail, amount, shown even when zero, suffix
    charges = [
        ("r_service", "", bill["service_fee"], thai, ""),
        ("daily_fee", "", bill.get("daily_fee"), False, ""),
        ("demand", f"{loc.num(bill.get('peak_kw'), 2)} kW", bill.get("demand"), False, ""),
        (ft_label, ft_detail, bill["ft"], False, ""),
        ("levy", "", bill.get("levy"), False, percent(data.get("levy"))),
        ("r_subtotal", "", bill["subtotal"], True, ""),
        ("vat", "", bill["vat"], bool(vat), percent(vat)),
        ("rebate", "", -(bill.get("rebate") or 0), False, percent(data.get("rebate"))),
        ("credit", "", -(bill.get("credit") or 0), False, ""),
        ("solar", f"{loc.num(bill.get('export_kwh'), 1)} kWh", -(bill.get("solar") or 0), False, ""),
    ]
    charges = [c for c in charges if c[2] or c[3]]
    rows = [_charge_row(loc.t("r_energy"), f"{loc.num(bill['kwh'], 2)} kWh", loc.amount(bill["energy"])), *tier_lines]
    rows += [_charge_row(loc.t(key) + suffix, detail, loc.amount(value or 0)) for key, detail, value, _, suffix in charges]
    if bill.get("minimum_applied"):
        rows.append(_charge_row(loc.t("minimum"), "", ""))
    rows.append(_charge_row(loc.t("r_total"), "", loc.money(bill["total"]), strong=True))

    def difference(before: float | None, kwh: float | None, label: str) -> str:
        if not before or before <= 0:
            return ""
        diff = bill["total"] - before
        c = "#dc2626" if diff > 0 else "#16a34a"
        arrow = "&#9650;" if diff > 0 else "&#9660;"
        return (
            f'<div style="font-size:12px;color:{MUTED};margin-top:6px;">'
            f'<span style="color:{c};font-weight:700;">{arrow} {loc.num(abs(diff / before * 100), 0)}%</span> {loc.t(label)} '
            f"{loc.money(before)} ({loc.num(kwh, 0)} kWh)</div>"
        )

    compare = difference(snap.get("before_total"), snap.get("before_kwh"), "r_vs")
    year = data.get("last_year") if running else None
    if year:
        compare += difference(year.get("total"), year.get("kwh"), "r_vs_year")

    forecast = ""
    if running and snap.get("forecast_bill"):
        fb = snap["forecast_bill"]
        extra = ""
        if data.get("budget"):
            over = fb["total"] - data["budget"]["amount"]
            note = loc.t("budget_over", x=loc.money(over)) if over > 0 else loc.t("budget_ok")
            extra += f"<br>{loc.t('budget')} {loc.money(data['budget']['amount'])}: {note}"
        if data.get("advance"):
            balance = data["advance"]["balance"]
            extra += f"<br>{loc.t('refund' if balance >= 0 else 'extra')}: {loc.money(abs(balance))}"
        forecast = (
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin-top:10px;border:1px dashed {ACCENT};border-radius:8px;">'
            f'<tr><td style="padding:10px 12px;font-size:12px;color:{LABEL_INK};font-weight:700;">{loc.t("r_forecast")}</td>'
            f'<td align="right" style="padding:10px 12px;font-size:18px;font-weight:800;color:{INK};white-space:nowrap;">{loc.money(fb["total"])}'
            f'<div style="font-size:11px;color:{MUTED};font-weight:400;">{loc.num(fb["kwh"], 0)} kWh &middot; {loc.t("tier").lower() if loc.code == "en" else loc.t("tier")} {fb["current_tier"]}/{n}{extra}</div></td></tr></table>'
        )

    html = f"""<!DOCTYPE html>
<html lang="{loc.code}"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:{PAGE};font-family:{FONT};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAGE};padding:16px 8px;"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:640px;background:{PAPER};border:1px solid #cbd5e1;border-radius:6px;">
<tr><td height="14" style="height:14px;background:{BAND};border-radius:6px 6px 0 0;font-size:0;line-height:0;">&nbsp;</td></tr>
<tr><td style="padding:16px 18px 6px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
    <td width="52" valign="middle"><img src="{LOGO_URL}" width="44" height="44" alt="Powerbill Forecast" style="display:block;border:0;border-radius:10px;"></td>
    <td valign="middle" style="padding-left:8px;">
      <div style="font-size:17px;font-weight:800;color:{INK};">{name}</div>
      <div style="font-size:11px;color:{MUTED};">Home Assistant &middot; {tariff_name}</div>
    </td>
    <td align="right" valign="middle">
      <div style="font-size:20px;font-weight:800;color:{INK};letter-spacing:.5px;">{loc.t("r_title")}</div>
      <div style="font-size:11px;color:{LABEL_INK};font-weight:700;">{loc.t("r_running" if running else "r_estimate")}</div>
    </td>
  </tr></table>
</td></tr>
<tr><td style="padding:6px 15px 0;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{info_top}</tr></table>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{info_bottom}</tr></table>
  {meter_check}
</td></tr>
<tr><td style="padding:14px 18px 0;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
    <tr><td style="padding:4px 8px;color:{MUTED};font-size:11px;">{loc.t("r_item")}</td><td align="right" style="padding:4px 8px;color:{MUTED};font-size:11px;">{loc.t("r_detail")}</td><td align="right" style="padding:4px 8px;color:{MUTED};font-size:11px;">{loc.t("r_amount")} ({escape(data.get("currency") or sym)})</td></tr>
    {"".join(rows)}
  </table>
</td></tr>
<tr><td style="padding:12px 18px 0;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{TOTAL_BG};border:2px solid {TOTAL_LINE};border-radius:8px;">
    <tr><td style="padding:12px 14px;font-size:13px;font-weight:800;color:{INK};">{loc.t("r_bill_so_far" if running else "r_to_pay")}<div style="font-size:11px;font-weight:400;color:{MUTED};">{period}</div></td>
    <td align="right" style="padding:12px 14px;font-size:26px;font-weight:800;color:{INK};white-space:nowrap;">{loc.money(bill["total"])}</td></tr>
  </table>
  {compare}
  {forecast}
</td></tr>
<tr><td style="padding:0 18px;">
  {_history(snap.get("history") or [], loc)}
  {_daily(snap, tiers, loc)}
</td></tr>
<tr><td style="padding:16px 18px 18px;">
  <div style="border-top:1px solid {LINE};padding-top:10px;font-size:10px;color:{MUTED};">
    {loc.t("r_footer").replace("Powerbill Forecast", f"Powerbill Forecast {escape(version)}".strip(), 1)}
  </div>
</td></tr>
</table></td></tr></table></body></html>"""

    lines = [
        subject,
        f"{loc.raw('r_period').capitalize()} {month:%m/%Y} · {loc.raw('r_reading').capitalize()} {read_at} · {period}",
        f"{loc.raw('r_consumption').capitalize()}: {loc.num(bill['kwh'], 2)} kWh ({loc.raw('tier')} {bill['current_tier']}/{n})",
        f"{loc.raw('r_energy')}: {loc.amount(bill['energy'])}",
        *(f"  {loc.num(kwh, 2)} kWh x {loc.rate(rate)} = {loc.amount(cost)}" for _, kwh, rate, cost in detail_rows),
        *(f"{loc.raw(key)}{suffix}: {loc.amount(value or 0)}" for key, _, value, _, suffix in charges),
        f"{loc.raw('r_total')}: {loc.money(bill['total'], html=False)}",
        f"{loc.raw('r_utility')}: {loc.num(snap['utility_kwh'], 2)} kWh, Home Assistant {loc.num(snap['ha_kwh'], 2)} kWh"
        if snap.get("utility_kwh") is not None and snap.get("ha_kwh")
        else "",
        f"{loc.raw('r_history')}: " + ", ".join(f"{h['date']} {loc.num(h['kwh'], 0)} kWh" for h in (snap.get("history") or [])[:6])
        if snap.get("history")
        else "",
    ]
    return {
        "subject": subject,
        "html": html,
        "text": "\n".join(line for line in lines if line),
        "cycle_start": snap["cycle_start"],
        "cycle_end": snap["cycle_end"],
        "kwh": bill["kwh"],
        "total": bill["total"],
        "currency": data.get("currency"),
        "closed_at": snap.get("closed_at"),
        "language": loc.code,
    }
