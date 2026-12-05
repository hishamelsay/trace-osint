import sys
from playwright.sync_api import sync_playwright
base, a, b, c = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
pages = [("/", "list"), ("/investigations/new", "create"),
         (f"/investigations/{a}", "detail"), (f"/investigations/{c}/live", "live"),
         (f"/investigations/{a}/diff/{b}", "diff")]
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1400, "height": 1000})
    for path, name in pages:
        response = page.goto(base + path, wait_until="load")
        page.screenshot(path=f"/downloads/screen-{name}.png", full_page=True)
        print(name, response.status if response else "?", page.title())
    browser.close()
