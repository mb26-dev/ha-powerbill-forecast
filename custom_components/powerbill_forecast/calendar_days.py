"""Public holidays for time-of-use tariffs: on a holiday the prices of a Sunday apply."""

from __future__ import annotations

import re
from datetime import date

_CODE = re.compile(r"[A-Z]{2}(-[A-Z0-9]{1,5})?")

# official tariff rules: categories, observed substitute days, and days that count as normal days
_RULES: dict[str, dict] = {
    # PEA/MEA: regular public holidays; no substitute or one-off special days, Royal Ploughing Day is a normal day
    "TH": {"language": "en_US", "observed": False, "skip": ("bridge", "special", "cremation", "ploughing", "(in lieu)")},
    # Ontario Energy Board: ten holidays, moved to the next weekday when they fall on a weekend
    "CA-ON": {"language": "en_US", "categories": ("public", "optional"), "skip": ("easter monday", "remembrance")},
}


def holiday_dates(code: str, years: range) -> frozenset[date]:
    """All holidays of a country ('TH') or region ('DE-BY'). Reads files: call it in the executor.

    Raises ValueError when the country or region is unknown.
    """
    if not code:
        return frozenset()
    code = code.strip().upper()
    if not _CODE.fullmatch(code):
        raise ValueError("unknown country")
    import holidays  # noqa: PLC0415 - large package, only loaded when a tariff needs it

    country, _, region = code.partition("-")
    rule = dict(_RULES.get(code, {}))
    skip = rule.pop("skip", ())
    try:
        found = holidays.country_holidays(country, subdiv=region or None, years=years, **rule)
    except NotImplementedError as err:
        raise ValueError("unknown country") from err
    return frozenset(day for day, name in found.items() if not any(s in name.lower() for s in skip))
