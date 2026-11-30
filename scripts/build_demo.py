"""Build the static, read-only demo of the CarbonVerify web app into docs/ (served by GitHub Pages).

How it works
  1. Imports the real FastAPI app and calls every read-only endpoint in-process (TestClient),
     saving each JSON response under docs/api/... - so the demo shows the app's genuine outputs.
  2. Copies app/static into docs/, makes every path relative (Pages serves the site under /<repo>/),
     and swaps the SPA's api() client for one that reads those JSON snapshots.
  3. Actions that need the Python model at request time (predict, upload, re-verify) show a
     "run it locally" message instead.

Usage:  python scripts/build_demo.py          (run after `python run_pipeline.py`; ~1-2 min)
The app source in app/ is never modified.
"""
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

DOCS = ROOT / "docs"
MARKER = DOCS / ".demo-build"
REPO_URL = "https://github.com/chetanyaajain/CarbonVerify"
DEPTHS = ["Topsoil 0-30 cm", "Subsoil 30-100 cm", "Deep >100 cm", "all"]
METRICS = ["observed", "predicted", "uncertainty"]
TEMPLATES = ["prediction.csv", "demo-honest-project.csv", "demo-suspicious-project.csv"]


def slug(s: str) -> str:
    """Must match slug() in the JS shim below."""
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")


def replace(text: str, old: str, new: str, count: int, where: str) -> str:
    """Replace exactly `count` occurrences, so a changed source file fails the build loudly."""
    found = text.count(old)
    if found != count:
        raise SystemExit(f"[build_demo] expected {count}x {old!r} in {where}, found {found}")
    return text.replace(old, new)


# ---------------------------------------------------------------- JS shim (replaces api() in app.js)
API_ORIGINAL = """export async function api(path, opts = {}) {
  const res = await fetch(path, opts);"""

API_DEMO = """// Static demo (GitHub Pages): the API responses were snapshotted by scripts/build_demo.py.
export const DEMO = true;
const DEMO_POSTS = { "/api/ledger/tamper-demo": "api/ledger/tamper-demo.json" };
const slug = (s) => String(s).replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
function demoUrl(path) {
  if (DEMO_POSTS[path]) return DEMO_POSTS[path];
  const [p, q] = path.split("?");
  let f = decodeURIComponent(p).replace(/^\\//, "");
  if (q) { const s = new URLSearchParams(q); f += `/${slug(s.get("depth"))}__${s.get("metric")}`; }
  return `${f}.json`;
}
export async function api(path, opts = {}) {
  const method = (opts.method || "GET").toUpperCase();
  if (method !== "GET" && !DEMO_POSTS[path]) {
    throw new Error("This is the read-only web demo. Predictions, uploads and re-verification run the Python model - clone the repo and run `python serve.py` to try them.");
  }
  const res = await fetch(demoUrl(path));"""


def snapshot(client: TestClient) -> int:
    def save(rel: str, resp, binary=False):
        if resp.status_code != 200:
            raise SystemExit(f"[build_demo] {rel}: HTTP {resp.status_code} {resp.text[:200]}")
        out = DOCS / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if binary:
            out.write_bytes(resp.content)
        else:  # compact JSON keeps the site small
            out.write_text(json.dumps(resp.json(), separators=(",", ":")), encoding="utf-8")

    n = 0
    for ep in ("overview", "samples", "spectral", "model", "pipeline", "projects", "ledger"):
        save(f"api/{ep}.json", client.get(f"/api/{ep}")); n += 1
    for d in DEPTHS:
        for m in METRICS:
            save(f"api/map/surface/{slug(d)}__{m}.json", client.get("/api/map/surface", params={"depth": d, "metric": m})); n += 1
    for sid in [r[0] for r in client.get("/api/samples").json()["rows"]]:
        save(f"api/samples/{sid}.json", client.get(f"/api/samples/{sid}")); n += 1
    for p in client.get("/api/projects").json():
        save(f"api/projects/{p['project_id']}.json", client.get(f"/api/projects/{p['project_id']}")); n += 1
    for e in client.get("/api/ledger").json()["entries"]:
        save(f"api/ledger/{e['idx']}.json", client.get(f"/api/ledger/{e['idx']}")); n += 1
    save("api/ledger/tamper-demo.json", client.post("/api/ledger/tamper-demo")); n += 1  # read-only: edits a temp copy
    for t in TEMPLATES:
        save(f"api/templates/{t}", client.get(f"/api/templates/{t}"), binary=True); n += 1
    return n


def build_frontend():
    shutil.copytree(ROOT / "app" / "static", DOCS / "static")

    # index.html: relative asset paths, demo banner, API-docs link -> repo
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
    html = replace(html, '"/static/', '"static/', 5, "index.html")
    html = replace(html, 'href="/docs" target="_blank"', f'href="{REPO_URL}" target="_blank" rel="noopener"', 1, "index.html")
    html = replace(html, "REST API docs</a>", "Source on GitHub</a>", 1, "index.html")
    html = replace(html, "Engine online · v1.0", "Static demo · read-only", 1, "index.html")
    html = replace(html, '<div id="content" class="content"></div>',
                   '<div class="demo-banner">Read-only demo with real outputs from the pipeline. '
                   'Predictions, uploads and re-verification need the Python backend - '
                   f'<a href="{REPO_URL}#quick-start" target="_blank" rel="noopener">run it locally</a>.</div>\n'
                   '      <div id="content" class="content"></div>', 1, "index.html")
    html = replace(html, "</head>", """  <style>
    .demo-banner{margin:12px 24px 0;padding:10px 14px;border-radius:10px;font-size:13px;line-height:1.45;
      background:color-mix(in srgb,var(--brand,#1b6b44) 10%,transparent);color:var(--ink-2,#333);
      border:1px solid color-mix(in srgb,var(--brand,#1b6b44) 30%,transparent)}
    .demo-banner a{color:inherit;font-weight:600}
    @media (max-width:700px){.demo-banner{margin:10px 16px 0}}
  </style>
</head>""", 1, "index.html")
    (DOCS / "index.html").write_text(html, encoding="utf-8")
    (DOCS / "static" / "index.html").unlink()

    js = DOCS / "static" / "js"
    app_js = (js / "app.js").read_text(encoding="utf-8")
    (js / "app.js").write_text(replace(app_js, API_ORIGINAL, API_DEMO, 1, "app.js"), encoding="utf-8")

    lab = (js / "pages" / "lab.js").read_text(encoding="utf-8")
    (js / "pages" / "lab.js").write_text(
        replace(lab, 'href="/api/templates/', 'href="api/templates/', 1, "lab.js"), encoding="utf-8")

    vn = (js / "pages" / "verify_new.js").read_text(encoding="utf-8")
    vn = replace(vn, 'href="/api/templates/', 'href="api/templates/', 1, "verify_new.js")
    vn = replace(vn, "fetch(`/api/templates/", "fetch(`api/templates/", 1, "verify_new.js")
    (js / "pages" / "verify_new.js").write_text(vn, encoding="utf-8")

    # api("/api/...") calls are handled by the shim; links and direct fetches are not.
    absolute = re.compile(r"""(href|src)=["']/(?!/)|fetch\(\s*[`'"]/(?!/)""")
    leftovers = [str(p.relative_to(DOCS)) for p in js.rglob("*.js") if absolute.search(p.read_text(encoding="utf-8"))]
    if leftovers:
        raise SystemExit(f"[build_demo] absolute paths left in: {leftovers}")


def main():
    if DOCS.exists():
        if not MARKER.exists() and any(DOCS.iterdir()):
            raise SystemExit(f"[build_demo] {DOCS} exists and was not created by this script - refusing to delete it")
        shutil.rmtree(DOCS)
    DOCS.mkdir()
    MARKER.write_text("generated by scripts/build_demo.py - safe to delete and rebuild\n")
    build_frontend()
    with TestClient(app) as client:
        n = snapshot(client)
    (DOCS / ".nojekyll").write_text("")
    size = sum(p.stat().st_size for p in DOCS.rglob("*") if p.is_file())
    print(f"[build_demo] {n} API snapshots, {size / 1e6:.1f} MB -> {DOCS}")


if __name__ == "__main__":
    main()
