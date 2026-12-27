"""Security and robustness tests of the dashboard card in a real browser. Run: python tests/test_card.py

Every text of the bill data and of the card configuration is replaced by markup that would run code;
nothing of it may become an element. A positive control proves that the test itself works.
"""

import asyncio
import copy
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs" / "demo"))
from demo_data import DEMO  # noqa: E402

CARD = (ROOT / "custom_components/powerbill_forecast/frontend/powerbill-forecast-card.js").read_text(encoding="utf-8")
ATTACK = "\"'><img src=x onerror=window.__hit=1><script>window.__hit=1</script></style></svg>`${1}"
LANGUAGES = ["en", "de", "es", "fr", "it", "ja", "nl", "pl", "pt-BR", "th", "sv", "xx-invalid-language-tag"]


def poison(value, numbers: bool):
    if isinstance(value, dict):
        return {k: poison(v, numbers) for k, v in value.items()}
    if isinstance(value, list):
        return [poison(v, numbers) for v in value]
    if isinstance(value, str) or (numbers and isinstance(value, (int, float)) and not isinstance(value, bool)) or value is None:
        return ATTACK
    return value


def without(value, key):
    data = copy.deepcopy(value)
    data[key] = None
    return data


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROME") or None, args=["--no-sandbox"])
        page = await browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.set_content("<html><body></body></html>")
        await page.add_script_tag(content="customElements.define('ha-card', class extends HTMLElement {});")
        await page.add_script_tag(content=CARD)
        show = """async ([data, config, language]) => {
            window.__hit = 0;
            document.body.innerHTML = '';
            const c = document.createElement('powerbill-forecast-card');
            c.setConfig({ entity: 'sensor.demo', animate: false, ...config });
            c.hass = { locale: { language }, states: { 'sensor.demo': { attributes: { card_data: data } } } };
            document.body.appendChild(c);
            const d = c.shadowRoot.querySelector('details'); if (d) d.open = true;
            await new Promise((r) => setTimeout(r, 40));
            const root = c.shadowRoot;
            return { hit: window.__hit, bad: root.querySelectorAll('img,script,iframe').length, styles: root.querySelectorAll('style').length,
                     handlers: [...root.querySelectorAll('*')].filter((e) => [...e.attributes].some((a) => a.name.startsWith('on'))).length,
                     text: root.textContent.length, wide: root.querySelector('.pb').scrollWidth - root.querySelector('.pb').clientWidth,
                     odd: /undefined|NaN|\\{\\w+\\}/.test([...root.querySelectorAll('.pb *')].map((e) => [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.data).join('')).join(' ')) };
        }"""
        checked = 0
        for name, data in DEMO["cards"].items():
            for numbers in (False, True):
                bad = poison(data, numbers)
                keep = {**bad, "cycle_start": data["cycle_start"], "cycle_end": data["cycle_end"], "daily": data["daily"]}
                for variant in (bad, keep):
                    r = await page.evaluate(show, [variant, {"title": ATTACK, "theme": ATTACK, "language": ATTACK}, "en"])
                    assert (r["hit"], r["bad"], r["handlers"], r["styles"]) == (0, 0, 0, 1), (name, numbers, r)
                    checked += 1
            for language in LANGUAGES:
                await page.set_viewport_size({"width": 376, "height": 900})
                r = await page.evaluate(show, [data, {}, language])
                assert not r["odd"], (name, language)
                assert r["text"] > 900 and r["wide"] <= 0, (name, language, r)
                checked += 1
            for key in ("bills", "tariff_check", "appliances", "tip", "solar_check", "unusual", "previous_total", "last_year", "budget", "co2", "solar", "plan", "recent_daily", "days_to_next_tier", "decimals", "currency"):
                r = await page.evaluate(show, [without(data, key), {}, "en"])
                assert not r["odd"], (name, key)
                checked += 1
        for broken in (None, {}, {"bill": {}}, [], {"tiers": []}):
            await page.evaluate("""(data) => { const c = document.createElement('powerbill-forecast-card'); c.setConfig({ entity: 'sensor.demo' });
                c.hass = { states: { 'sensor.demo': { attributes: { card_data: data } } } }; document.body.appendChild(c); }""", broken)
        # positive control: the same text as raw markup does run
        await page.evaluate("(t) => { window.__hit = 0; document.body.innerHTML = t; }", ATTACK)
        await page.wait_for_timeout(300)
        assert await page.evaluate("window.__hit") == 1, "the attack string does not work - the test proves nothing"
        assert not errors, errors
        await browser.close()
        print(f"ok card: {checked} views checked")


asyncio.run(main())
