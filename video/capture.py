"""Capture 4K screenshots of every app state for the showcase video.

Runs the real app in-process on ISOLATED copies of the ledger/upload storage (same mechanism as the
test suite), drives it with Microsoft Edge via Playwright, and records element boxes for highlights.
Output: video/assets/*.png + video/assets/manifest.json
"""
import json
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import pytest  # noqa: E402
import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from conftest import _isolate  # noqa: E402

OUT = ROOT / "video" / "assets"
OUT.mkdir(parents=True, exist_ok=True)
PORT = 8790
BASE = f"http://127.0.0.1:{PORT}"
manifest = {}


def start_server(tmp):
    mp = pytest.MonkeyPatch()
    _isolate(mp, tmp)
    import app.main as main
    srv = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            return srv
        except OSError:
            time.sleep(0.1)


def settle(pg, extra=1.6):
    pg.wait_for_selector(".loading", state="detached", timeout=30000)
    pg.wait_for_load_state("networkidle")
    time.sleep(extra)


def boxes(pg, sels):
    out = {}
    for name, sel in sels.items():
        loc = pg.locator(sel).first
        b = loc.bounding_box()
        if b:
            sy = pg.evaluate("window.scrollY")
            out[name] = [round(b["x"]), round(b["y"] + sy), round(b["width"]), round(b["height"])]
        else:
            print(f"  ! box not found: {name} ({sel})")
    return out


def shot(pg, name, full=False, sels=None):
    pg.evaluate("window.scrollTo(0, 0)")
    time.sleep(0.3)
    path = OUT / f"{name}.png"
    vw, vh = pg.viewport_size["width"], pg.viewport_size["height"]
    h = vh
    if full:
        # grow the viewport to the whole page and let charts finish re-animating; a plain full_page
        # screenshot resizes mid-animation and catches below-the-fold charts blank
        h = pg.evaluate("document.documentElement.scrollHeight")
        pg.set_viewport_size({"width": vw, "height": h})
        time.sleep(1.8)
        h = pg.evaluate("document.documentElement.scrollHeight")
    pg.screenshot(path=str(path))
    manifest[name] = {"file": path.name, "page_w": vw, "page_h": h, "boxes": boxes(pg, sels or {})}
    if full:
        pg.set_viewport_size({"width": vw, "height": vh})
        time.sleep(0.6)
    print(f"  captured {name} ({'full' if full else 'viewport'}, {h}px)")


def main():
    tmp = Path(__file__).resolve().parent / "_tmp_data"
    srv = start_server(tmp)
    tpl = OUT / "_prediction.csv"
    tpl.write_bytes(urllib.request.urlopen(f"{BASE}/api/templates/prediction.csv").read())
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        ctx = b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=2, color_scheme="light")
        pg = ctx.new_page()

        def go(route, extra=1.6):
            pg.goto(f"{BASE}/#/{route}")
            settle(pg, extra)

        go("")
        shot(pg, "overview", full=True, sels={"hero": ".hero", "kpis": ".grid.g5", "claims": "#c-claims",
                                              "outcomes": ".card:has-text('Verification outcomes')", "flow": ".flow"})
        go("map", 5)
        shot(pg, "map", sels={"panel": ".map-panel", "legend": "#legend-ramp"})
        pg.click("#metric button[data-v='uncertainty']")
        time.sleep(4)
        shot(pg, "map_uncertainty", sels={"panel": ".map-panel"})

        go("lab?S44770", 2)
        shot(pg, "lab", full=True, sels={"spectrum": "#result .card", "prediction": "#result .grid.g3",
                                         "signatures": ".card:has-text('Spectral signatures')",
                                         "vip": ".card:has-text('Which wavelengths')"})
        pg.set_input_files("#dz input[type=file]", str(tpl))
        pg.wait_for_selector("#result table tbody tr")
        time.sleep(1.5)
        shot(pg, "lab_batch", sels={"tiles": "#result .grid.g3", "table": "#result table"})

        go("model", 2)
        shot(pg, "model", full=True, sels={"tiles": ".grid.g4", "leaderboard": "#lb", "r2": "#c-r2",
                                           "scatter": "#c-sc", "spark": ".card:has-text('Distributed training')"})
        go("verify")
        shot(pg, "registry", full=True, sels={"tiles": ".grid.g4", "table": "#tbl"})
        go("verify/CV-2024-001", 3)
        shot(pg, "p001", full=True, sels={"verdict": ".verdict", "waterfall": "#wf",
                                          "stats": ".card:has-text('Stock change statistics')",
                                          "pairs": "#c-pairs", "checks": ".card:has-text('Automated checks')"})
        go("verify/CV-2024-007", 3)
        pg.click("details summary")
        time.sleep(0.5)
        shot(pg, "p007", full=True, sels={"verdict": ".verdict", "waterfall": "#wf",
                                          "c08": ".check:has-text('Spectral audit of reported lab SOC')",
                                          "pairs": "#c-pairs", "truth": ".truth"})
        go("verify/CV-2024-006", 3)
        shot(pg, "p006", full=True, sels={"verdict": ".verdict",
                                          "c03": ".check:has-text('Duplicate / recycled spectra')"})
        go("verify/new")
        pg.click("[data-demo='honest']")
        time.sleep(1.2)
        pg.fill("[name=name]", "Pasture Restoration (live demo)")
        shot(pg, "submit_form", sels={"form": "#form", "demos": ".card:has-text('Try a demo submission')"})
        pg.click("#go")
        pg.wait_for_url("**/#/verify/USR-*", timeout=60000)
        settle(pg, 3)
        shot(pg, "submit_result", full=True, sels={"verdict": ".verdict", "waterfall": "#wf"})
        go("certificate/0", 1.5)
        shot(pg, "certificate", full=True, sels={"cert": ".cert", "seal": ".cert-seal"})
        go("ledger")
        shot(pg, "ledger", sels={"integrity": "#integrity", "chain": ".chain"})
        pg.click("#tamper")
        pg.wait_for_selector("#demo .badge")
        time.sleep(1)
        shot(pg, "ledger_tamper", sels={"demo": "#demo", "integrity": "#integrity"})
        go("pipeline", 2)
        shot(pg, "pipeline", full=True, sels={"flow": ".flow", "stages": "#c-stages", "scale": "#c-scale",
                                              "dq": ".card:has-text('Data-quality report')"})
        go("about", 1.5)
        shot(pg, "about", full=True)
        ctx.close()

        dark = b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=2, color_scheme="dark")
        pg = dark.new_page()
        go("verify/CV-2024-003", 3)
        shot(pg, "dark_report")
        go("map", 5)
        shot(pg, "dark_map")
        dark.close()

        phone = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True)
        pg = phone.new_page()
        go("verify/CV-2024-001", 3)
        shot(pg, "phone_report")
        go("", 2)
        shot(pg, "phone_overview")
        phone.close()
        b.close()
    srv.should_exit = True
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"Done: {len(manifest)} captures")


if __name__ == "__main__":
    main()
