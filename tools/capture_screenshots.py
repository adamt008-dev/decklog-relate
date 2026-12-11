r"""Capture README screenshots from the running app on a fresh copy of the judge store.

    .venv\Scripts\python tools\capture_screenshots.py
"""
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from decklog.auth import demo_password  # noqa: E402
from decklog.demo import fresh_copy  # noqa: E402
from decklog.server import DEMO_CREDENTIALS, JUDGE_STORE, create_app  # noqa: E402

OUT = ROOT / "docs" / "img"
PASSWORD = demo_password(DEMO_CREDENTIALS)


def sign_in(page, uid):
    page.wait_for_selector(f'[data-uid="{uid}"]')   # demo sign-in: pick the persona, then the shared demo password
    page.click(f'[data-uid="{uid}"]')
    page.fill("#pw", PASSWORD)
    page.click("#signin-submit")
    page.wait_for_selector("text=Ships (5)")


with tempfile.TemporaryDirectory() as d:
    app = create_app(fresh_copy(JUDGE_STORE, Path(d) / "shots.rl"), Path(d) / "data", demo_login=True)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    with sync_playwright() as p:
        for channel in ("msedge", "chrome", None):
            try:
                b = p.chromium.launch(channel=channel) if channel else p.chromium.launch()
                break
            except Exception:
                continue
        phone = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, service_workers="block")
        pg = phone.new_page()
        pg.goto(base); sign_in(pg, "tech-malik")
        pg.screenshot(path=str(OUT / "home-phone.png"))
        pg.click("text=MV Harbor Light"); pg.wait_for_selector("text=Related observations elsewhere"); pg.wait_for_timeout(400)
        pg.screenshot(path=str(OUT / "harbor-light-brief-phone.png"))
        pg.goto(base + "/#/source/CS-07?from=loc-harbor-light"); pg.wait_for_selector(".related-card .path"); pg.wait_for_timeout(300)
        pg.screenshot(path=str(OUT / "related-path-phone.png"), full_page=True)  # the whole path card, not just the first screen
        pg.goto(base + "/#/loc/loc-alder-ridge"); pg.wait_for_selector("text=PC-03"); pg.wait_for_timeout(300)
        pg.screenshot(path=str(OUT / "alder-ridge-brief-phone.png"))
        desk = b.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1, service_workers="block")
        dp = desk.new_page()
        dp.goto(base); sign_in(dp, "rev-ines")
        dp.goto(base + "/#/review"); dp.wait_for_selector("text=Would replace HL-04"); dp.wait_for_timeout(300)
        dp.screenshot(path=str(OUT / "review-queue-desktop.png"))
        b.close()
    srv.should_exit = True
    time.sleep(0.5)
    app.state.store.close()
print("screenshots in", OUT)
