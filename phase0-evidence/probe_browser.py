"""Phase 0 probe: headless Chromium can launch and screenshot a local page (dashboard verification path)."""
import asyncio
from playwright.async_api import async_playwright

HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
body{background:#0b1220;color:#e6edf7;font-family:system-ui;padding:32px}
.card{background:#111c2e;border:1px solid #1e3a5f;border-radius:12px;padding:20px;max-width:520px}
h1{color:#38bdf8;font-size:20px;margin:0 0 8px}p{color:#94a3b8;font-size:13px}
</style></head><body><div class="card"><h1>TRACE OSINT - headless render probe</h1>
<p>If this box is visible in the screenshot, the dashboard can be visually verified in later phases.</p></div></body></html>"""

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 900, "height": 420})
        await pg.set_content(HTML)
        await pg.screenshot(path="probe_browser.png")
        print("title:", await pg.title(), "| screenshot: probe_browser.png")
        await b.close()

asyncio.run(main())
