import subprocess, sys, time, os
from playwright.sync_api import sync_playwright
srv = subprocess.Popen([sys.executable, "-m", "http.server", "8765"], cwd="static", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
os.makedirs("shots", exist_ok=True)
q = os.environ.get("Q", "")
click = os.environ.get("CLICK", "")
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h, m in [(1440, 900, False), (390, 844, True)]:
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1 if w > 1000 else 2, is_mobile=m)
        t0 = time.time(); pg.goto("http://127.0.0.1:8765/" + q); pg.wait_for_selector(".row"); print(w, "rows visible after", round(time.time() - t0, 2), "s")
        pg.wait_for_timeout(1200)
        if click:
            pg.locator(".bar").nth(int(click)).click(); pg.wait_for_timeout(300)
        pg.screenshot(path=f"shots/w{w}.png", full_page=True)
        pg.screenshot(path=f"shots/w{w}-fold.png")
    b.close()
srv.terminate()
