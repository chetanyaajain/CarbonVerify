"""Browser end-to-end tests: a live server (isolated data) driven through Microsoft Edge with Playwright.

Every test fails if the page throws a JavaScript error or logs a console error (external map-tile /
font network failures are ignored so the suite also runs offline)."""
import re
import socket
import threading
import time

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from conftest import EXPECTED_VERDICTS, _isolate  # noqa: E402

pytestmark = pytest.mark.e2e
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    import uvicorn
    mp = pytest.MonkeyPatch()
    _isolate(mp, tmp_path_factory.mktemp("e2e"))
    import app.main as main
    srv = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=PORT, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield BASE
    srv.should_exit = True
    th.join(5)
    mp.undo()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="msedge", headless=True)
        yield b
        b.close()


@pytest.fixture
def page(server, browser):
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000})
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    pg.on("console", lambda m: m.type == "error" and not re.search(r"Failed to load resource|arcgisonline|fonts\.g", m.text)
          and errors.append(f"console: {m.text}"))
    pg.set_default_timeout(20000)
    yield pg
    # settle any pending (download-triggered) navigation first: Playwright 1.47's driver crashes
    # if a page is disposed while such a navigation is still uncommitted
    pg.goto("about:blank")
    ctx.close()
    assert not errors, errors


def goto(page, route):
    page.goto(f"{BASE}/#/{route}")
    page.wait_for_selector(".loading", state="detached")


# ------------------------------------------------------------------ every page renders
@pytest.mark.parametrize("route,heading", [
    ("", "Automated Carbon Credit Verification"), ("lab", "Spectral Lab"), ("model", "Model Lab"),
    ("verify", "Carbon credit verification"), ("verify/new", "Verify a carbon-credit claim"),
    ("ledger", "Audit ledger"), ("pipeline", "Data pipeline"), ("about", "Methodology"),
])
def test_pages_render(page, route, heading):
    goto(page, route)
    expect(page.locator("h1")).to_contain_text(heading)
    assert page.locator("canvas").count() >= (0 if route in ("verify", "verify/new", "ledger", "about") else 2)


def test_overview_kpis_and_navigation(page):
    goto(page, "")
    expect(page.locator(".stat .value").first).to_have_text("1,202")
    page.click(".nav a[data-nav='Model Lab']")
    expect(page).to_have_url(re.compile(r"#/model$"))
    expect(page.locator(".nav a.active")).to_have_text("Model Lab")


def test_map_layers_metric_and_sample_drawer(page):
    goto(page, "map")
    page.wait_for_selector(".leaflet-container")
    expect(page.locator("#map-stats")).to_contain_text("samples shown")
    page.click("#metric button[data-v='uncertainty']")
    expect(page.locator("#legend-title")).to_contain_text("interval width")
    page.select_option("#depth", "all")
    expect(page.locator("#map-stats")).to_contain_text("1,202 samples shown")
    page.click(".toggle[data-layer='surface']")
    expect(page.locator(".toggle[data-layer='surface'] .switch")).not_to_have_class(re.compile(r"\bon\b"))
    box = page.locator("#map").bounding_box()
    # project markers are DOM elements - clicking one navigates to its report
    page.locator(".leaflet-marker-icon").first.click()
    expect(page).to_have_url(re.compile(r"#/verify/CV-2024-\d{3}$"))
    assert box["width"] > 800


def test_lab_sample_search_and_batch_upload(page, tmp_path, server):
    goto(page, "lab")
    page.fill("#q", "S11580")
    page.click("[data-id='S11580']")
    expect(page.locator("#result h2")).to_have_text("S11580")
    page.click("#spec-mode button[data-m='snv']")
    import urllib.request
    f = tmp_path / "pred.csv"
    f.write_bytes(urllib.request.urlopen(f"{server}/api/templates/prediction.csv").read())
    page.set_input_files("#dz input[type=file]", str(f))
    expect(page.locator("#result table tbody tr")).to_have_count(15)
    # Capture the generated file in-page instead of letting the browser download it: real downloads
    # crash Playwright's driver (1.47/1.48) on context close with Edge. This still exercises the app's
    # own download code path (CSV building, blob URL, filename).
    page.evaluate("""() => {
        const orig = HTMLAnchorElement.prototype.click;
        HTMLAnchorElement.prototype.click = function () {
            if (!this.download) return orig.call(this);
            window.__dl = { name: this.download };
            fetch(this.href).then((r) => r.text()).then((t) => { window.__dl.text = t; });
        };
    }""")
    page.click("#dl")
    page.wait_for_function("window.__dl && window.__dl.text")
    dl = page.evaluate("window.__dl")
    lines = dl["text"].strip().splitlines()
    assert dl["name"] == "carbonverify_predictions.csv"
    assert lines[0].startswith("sample_id,soc_pct") and len(lines) == 16


def test_model_leaderboard_toggle(page):
    goto(page, "model")
    first = page.locator("#lb tbody tr").first.inner_text()
    page.click("#scheme button[data-s='spatial']")
    expect(page.locator("#lb tbody tr")).to_have_count(7)
    assert page.locator("#lb tbody tr").first.inner_text() != first


def test_registry_filters(page):
    goto(page, "verify")
    expect(page.locator("tr[data-id]")).to_have_count(11)
    page.click("#vf button[data-v='REJECTED']")
    expect(page.locator("tr[data-id]")).to_have_count(2)
    page.click("#vf button[data-v='']")
    page.fill("#q", "Valley Green")   # developer of CV-2024-007
    expect(page.locator("tr[data-id]")).to_have_count(1)
    page.click("tr[data-id]")
    expect(page).to_have_url(re.compile(r"#/verify/CV-2024-007$"))


@pytest.mark.parametrize("pid", sorted(EXPECTED_VERDICTS))
def test_project_report_shows_expected_verdict(page, pid):
    goto(page, f"verify/{pid}")
    expect(page.locator(".verdict .v-title")).to_have_text(EXPECTED_VERDICTS[pid].title())
    expect(page.locator(".check")).to_have_count(11)
    page.wait_for_selector("#pmap .leaflet-interactive")
    page.click("details summary")
    expect(page.locator(".truth")).to_be_visible()


def test_rerun_appends_ledger_block_and_certificate(page):
    goto(page, "verify/CV-2024-002")
    rows = page.locator("text=Ledger history").locator("xpath=ancestor::div[contains(@class,'card')]").locator("tbody tr")
    n = rows.count()
    page.click("#rerun")
    expect(page.locator(".toast")).to_contain_text("new block appended")
    expect(rows).to_have_count(n + 1)
    page.click("a:has-text('Certificate')")
    expect(page.locator(".cert h1")).to_have_text("Soil Carbon Verification Statement")
    expect(page.locator(".cert-seal")).to_contain_text("VERIFIED")


@pytest.mark.parametrize("demo,verdict", [("honest", "Verified"), ("suspicious", "Flagged")])
def test_submit_project_through_the_form(page, demo, verdict):
    goto(page, "verify/new")
    page.click(f"[data-demo='{demo}']")
    expect(page.locator("#dz-title")).to_contain_text(".csv")
    page.click("#go")
    expect(page).to_have_url(re.compile(r"#/verify/USR-\d{8}-\d{3}$"), timeout=60000)
    expect(page.locator(".verdict .v-title")).to_have_text(verdict)


def test_form_requires_file(page):
    goto(page, "verify/new")
    page.fill("[name=name]", "x"); page.fill("[name=area_ha]", "10"); page.fill("[name=baseline_year]", "2010")
    page.fill("[name=monitoring_year]", "2015"); page.fill("[name=claimed_credits_tco2e]", "5")
    page.click("#go")
    expect(page.locator(".toast.err")).to_contain_text("attach")


def test_ledger_integrity_and_tamper_demo(page):
    goto(page, "ledger")
    expect(page.locator("#integrity .v-title")).to_have_text("Chain intact")
    page.click("#tamper")
    expect(page.locator("#demo")).to_contain_text("Detected")
    expect(page.locator("#demo")).to_contain_text("Still intact")


def test_dark_mode_persists(page):
    goto(page, "")
    page.click("#theme-btn")
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    page.reload()
    page.wait_for_selector(".hero")
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
    assert bg == "rgb(13, 16, 14)"


def test_unknown_project_shows_error_state(browser, server):
    # own context: the router deliberately logs the 404 to the console here
    ctx = browser.new_context()
    pg = ctx.new_page()
    pg.goto(f"{server}/#/verify/DOES-NOT-EXIST")
    expect(pg.locator(".content")).to_contain_text("Something went wrong")
    expect(pg.locator(".content")).to_contain_text("Unknown project")
    ctx.close()


def test_mobile_layout(browser, server):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
    pg = ctx.new_page()
    pg.goto(f"{server}/#/verify")
    pg.wait_for_selector("tr[data-id]")
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390     # no horizontal page scroll
    assert not pg.locator(".sidebar").is_visible() or pg.locator(".sidebar").bounding_box()["x"] < -100
    pg.click(".menu-btn")
    expect(pg.locator(".sidebar")).to_have_class(re.compile("open"))
    pg.click(".nav a[data-nav='Audit Ledger']")
    expect(pg.locator("h1")).to_have_text("Audit ledger")
    ctx.close()


@pytest.mark.parametrize("route", ["", "map", "lab", "model", "verify", "verify/CV-2024-001", "verify/new", "ledger", "pipeline", "about"])
def test_no_horizontal_overflow_on_phones(browser, server, route):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
    pg = ctx.new_page()
    pg.goto(f"{server}/#/{route}")
    pg.wait_for_selector(".loading", state="detached")
    pg.wait_for_timeout(800)
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390, route
    ctx.close()
