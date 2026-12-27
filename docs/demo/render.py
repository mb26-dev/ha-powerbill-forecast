"""Render the README screenshots of the card and the report with demo data (run by the screenshots workflow)."""

import asyncio
import importlib.util
import json
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
CARD = (ROOT / "custom_components/powerbill_forecast/frontend/powerbill-forecast-card.js").read_text(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from demo_data import DEMO  # noqa: E402

_spec = importlib.util.spec_from_file_location("report", ROOT / "custom_components/powerbill_forecast/report.py")
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)

OUT = Path(os.environ.get("OUT", ROOT / "docs/images"))
OUT.mkdir(parents=True, exist_ok=True)

NEW = {"show_tip": False, "show_appliances": False, "show_check": False, "show_history": False, "show_solar": False, "show_alert": False}
LESS = {"show_stairs": False, "show_daily": False, "show_breakdown": False, "show_extras": False, "show_tip": False, "show_check": False, "show_history": False, "show_chips": False}
SHORT = {"show_breakdown": False, **NEW}
# file, width of one card, [(demo data, language, card options)], bill details open
SHOTS = [
    ("card.png", 460, [("top_tier", "en", NEW)], True),
    ("themes.png", 400, [("top_tier", "en", SHORT), ("japan", "ja", {"theme": "gold", **SHORT}), ("quebec", "fr", {"theme": "light", **SHORT}), ("germany", "de", {"theme": "ocean", **SHORT})], False),
    ("card_savings.png", 420, [("top_tier", "en", {"theme": "gold", "show_stairs": False, "show_daily": False, "show_breakdown": False, "show_extras": False, "show_solar": False, "show_alert": False}), ("germany", "de", {"show_stairs": False, "show_daily": False, "show_breakdown": False, "show_extras": False, "show_solar": False, "show_alert": False})], False),
    ("card_solar.png", 420, [("top_tier", "en", {"theme": "gold", **LESS}), ("germany", "de", {"theme": "light", **LESS})], False),
    ("card_mobile.png", 390, [("tier_two", "en", NEW)], False),
    ("card_tou.png", 390, [("ontario", "en", {"theme": "ocean", "show_daily": False, **NEW})], True),
    ("card_steps.png", 390, [("taiwan", "en", {"theme": "gold", **SHORT})], False),
    ("card_compact.png", 390, [("tier_two", "en", {"theme": "light", "compact": True})], False),
]

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="background:#0d1117;margin:0;padding:16px;font-family:Roboto,'Noto Sans','Noto Sans CJK JP','Noto Sans Thai',Arial,sans-serif">
<script>customElements.define('ha-card', class extends HTMLElement {});</script>
<script>%CARD%</script>
<div id="wrap" style="display:inline-flex;gap:16px;align-items:flex-start"></div>
<script>
const demo = %DEMO%;
for (const [key, language, options] of %CARDS%) {
  const c = document.createElement('powerbill-forecast-card');
  c.style.width = '%WIDTH%px';
  c.setConfig({ entity: 'sensor.demo', animate: false, _now: demo.cards[key].updated, ...options });
  c.hass = { locale: { language }, states: { 'sensor.demo': { attributes: { card_data: demo.cards[key] } } } };
  document.getElementById('wrap').appendChild(c);
  const details = c.shadowRoot.querySelector('details');
  if (%OPEN% && details) details.open = true;
}
</script></body></html>"""


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROME") or None, args=["--no-sandbox"])
        for name, width, cards, open_details in SHOTS:
            page = await browser.new_page(
                viewport={"width": (width + 16) * len(cards) + 32, "height": 900}, device_scale_factor=2 if len(cards) == 1 else 1.5, timezone_id="Asia/Bangkok"
            )
            page.on("pageerror", lambda err: (_ for _ in ()).throw(SystemExit(f"card error: {err}")))
            html = (
                PAGE.replace("%CARD%", CARD)
                .replace("%WIDTH%", str(width))
                .replace("%DEMO%", json.dumps(DEMO))
                .replace("%CARDS%", json.dumps(cards))
                .replace("%OPEN%", "true" if open_details else "false")
            )
            await page.set_content(html)
            await page.wait_for_timeout(1200)
            await page.locator("#wrap").screenshot(path=str(OUT / name))
            print("rendered", name)
        for name, language in (("report.png", "en"), ("report_de.png", "de")):
            mail = report.build_report(DEMO["cards"]["top_tier"], "previous", "", language)["html"]
            page = await browser.new_page(viewport={"width": 680, "height": 900}, device_scale_factor=2)
            await page.set_content(mail)
            await page.wait_for_timeout(500)
            await page.screenshot(path=str(OUT / name), full_page=True)
            print("rendered", name)
        await browser.close()


asyncio.run(main())
