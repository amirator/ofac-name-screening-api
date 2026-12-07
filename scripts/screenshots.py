"""Real screenshots of the running service's Swagger UI (Playwright + an installed Chrome).

1. docs_overview.png    - the /docs page with every route
2. docs_screen_try.png  - POST /screen run from Swagger "Try it out" with a damaged SDN name
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
PORT = 8777
KEY = "demo-key"
CHROME = os.environ.get("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "SCREEN_API_KEYS": KEY, "PYTHONPATH": str(ROOT / "src"),
           "SCREEN_AUDIT_LOG": str(ROOT / "logs" / "screenshot_audit.jsonl")}
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "screening.api:app", "--port", str(PORT)], env=env, cwd=ROOT)
    try:
        for _ in range(60):
            try:
                if httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=1).json()["status"] == "ok":
                    break
            except Exception:
                time.sleep(0.5)
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
            page = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=1.5)
            page.goto(f"http://127.0.0.1:{PORT}/docs")
            page.wait_for_selector(".opblock-summary", timeout=20000)
            page.wait_for_timeout(800)
            page.screenshot(path=str(OUT / "docs_overview.png"), full_page=True)

            op = page.locator("#operations-screening-screen_screen_post")
            op.locator(".opblock-summary").click()
            op.locator("button.try-out__btn").click()
            op.locator("input[placeholder='x-api-key']").fill(KEY)
            body = json.dumps({"name": "Banco Nacionl de Cuba", "type": "any", "max_matches": 2}, indent=2)
            op.locator("textarea.body-param__text").fill(body)
            op.locator("button.execute").click()
            op.locator(".responses-wrapper .live-responses-table").wait_for(timeout=20000)
            page.wait_for_timeout(800)
            sy = page.evaluate("window.scrollY")
            top = op.bounding_box()
            live = op.locator(".responses-wrapper .live-responses-table").bounding_box()
            page.screenshot(path=str(OUT / "docs_screen_try.png"), full_page=True,
                            clip={"x": top["x"], "y": top["y"] + sy, "width": top["width"],
                                  "height": live["y"] + live["height"] - top["y"] + 10})
            b.close()
    finally:
        srv.terminate()
        srv.wait(timeout=20)
    print("screenshots in", OUT)


if __name__ == "__main__":
    main()
