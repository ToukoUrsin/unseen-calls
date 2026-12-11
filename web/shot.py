import os, time
from playwright.sync_api import sync_playwright
URL = os.environ.get("URL", "https://hk-sentry-2026-12-02.fly.dev/")
if URL == "local":
    import subprocess, sys
    subprocess.Popen([sys.executable, "-m", "http.server", "8765"], cwd="static", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1); URL = "http://127.0.0.1:8765/" + os.environ.get("Q", "")
LIVE = os.environ.get("LIVE", "")
os.makedirs("shots", exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, m in [(1440, 900, False), (390, 844, True)]:
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1 if w > 1000 else 2, is_mobile=m)
        t0 = time.time(); pg.goto(URL); pg.wait_for_selector(".row"); print(w, "rows visible after", round(time.time() - t0, 2), "s", flush=True)
        pg.wait_for_timeout(1200)
        pg.screenshot(path=f"shots/w{w}.png", full_page=True); pg.screenshot(path=f"shots/w{w}-fold.png")
        if LIVE and w == 1440:
            pg.select_option("#task", LIVE); pg.wait_for_timeout(500); pg.click("#go")
            for k in range(1, 5):
                pg.wait_for_timeout(5000); pg.screenshot(path=f"shots/live{k}.png")
            pg.wait_for_function("document.getElementById('go-msg').textContent.includes('finished in')", timeout=240000)
            pg.wait_for_timeout(500)
            bars = pg.locator(".bar"); 
            if bars.count(): bars.nth(bars.count() - 1).click(); pg.wait_for_timeout(300)
            pg.screenshot(path="shots/live-done.png", full_page=True)
    b.close()
