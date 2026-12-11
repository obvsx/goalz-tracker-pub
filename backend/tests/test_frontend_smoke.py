"""Browser smoke tests. The server runs on the *test* database, seeded here, so
the tests never touch the real one: a hand-made product (no kit approval) and a
product imported from a kit snapshot (signed)."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

from app.config import settings  # noqa: E402

PORT = 8011
BASE_URL = f"http://localhost:{PORT}"
BACKEND = Path(__file__).resolve().parent.parent


def _wait_for_health(timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    last_err = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/api/health", timeout=1) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError) as err:
            last_err = err
        time.sleep(0.2)
    raise RuntimeError(f"server did not become healthy in time: {last_err}")


def _seed() -> dict:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db import Base
    from app.models import ArchGoal, Metric, MetricQuarter, Product

    engine = create_engine(settings.test_database_url, future=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    p = Product(name="Handmade", cpo_name="A. Example", sort_order=1)
    s.add(p)
    s.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="Growth", sort_order=0)
    s.add(g)
    s.flush()
    for name, w, t, r in (("Sales", "60", "100", "90"), ("Churn", "40", "10", "10")):
        m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name=name, direction="higher_better",
                   include_in_semaforo=True)
        s.add(m)
        s.flush()
        for q in (1, 2, 3):
            s.add(MetricQuarter(metric_id=m.id, quarter=q, weight=Decimal(w), target_value=Decimal(t),
                                result_value=Decimal(r)))
    s.commit()
    handmade = p.id
    s.close()
    engine.dispose()
    return {"handmade": handmade}


def _import_kit() -> int:
    fixture = BACKEND / "tests" / "fixtures" / "signed.snapshot.json"
    boundary = "----goalzsmoke"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"Test_2026.snapshot.json\"\r\n"
            f"Content-Type: application/json\r\n\r\n").encode() + fixture.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{BASE_URL}/api/import/analyze", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    books = json.loads(urllib.request.urlopen(req, timeout=10).read())["books"]
    decision = {"group_key": books[0]["group_key"], "action": "create", "year": 2026, "name": "KitProduct"}
    req = urllib.request.Request(f"{BASE_URL}/api/import/apply",
                                 data=json.dumps({"books": books, "decisions": [decision]}).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=10).read())["books"][0]["product_id"]


def _post_file(path: str, filename: str, content_type: str, payload: bytes) -> dict:
    boundary = "----goalzsmoke"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n").encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{BASE_URL}{path}", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    return json.loads(urllib.request.urlopen(req, timeout=10).read())


def _import_export() -> int:
    """A fictional goals-system export: one KR, not approved, imported with the tick."""
    from tests.export_helpers import export_row, export_xlsx
    xlsx = export_xlsx([export_row(product="ExportProduct", status="нет согласования",
                                   goal_descr="Why this goal")])
    books = _post_file("/api/import/analyze", "export.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", xlsx)["books"]
    decision = {"group_key": books[0]["group_key"], "action": "create", "year": 2026,
                "name": "ExportProduct", "accept_draft": True}
    req = urllib.request.Request(f"{BASE_URL}/api/import/apply",
                                 data=json.dumps({"books": books, "decisions": [decision]}).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=10).read())["books"][0]["product_id"]


@pytest.fixture(scope="module")
def server():
    ids = _seed()
    env = dict(os.environ, DATABASE_URL=settings.test_database_url)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)],
                            cwd=BACKEND, env=env)
    try:
        _wait_for_health()
        ids["kit"] = _import_kit()
        ids["export"] = _import_export()
        yield BASE_URL, ids
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_inline_edit_updates_score(server, browser):
    base, ids = server
    page = browser.new_page()
    page.goto(f"{base}/product/{ids['handmade']}/2026?period=Q2")
    # #weighted is a static placeholder present before data loads; wait for
    # the first result cell (rendered only after the dashboard fetch resolves)
    # so we don't race the async load().
    page.wait_for_selector(".result-cell")
    cell = page.query_selector(".result-cell")
    original_val = cell.get_attribute("data-val") or ""
    before = page.inner_text("#weighted")
    edit_value = "123" if original_val in ("", "0") else "0"
    cell.click()
    page.fill(".result-input", edit_value)
    page.keyboard.press("Enter")
    page.wait_for_timeout(700)
    assert before != page.inner_text("#weighted")
    page.close()


def test_old_urls_land_on_new_pages(server, browser):
    base, ids = server
    page = browser.new_page()
    page.goto(f"{base}/?product={ids['handmade']}&year=2026&quarter=3")
    page.wait_for_selector(".result-cell")
    assert page.url.endswith(f"/product/{ids['handmade']}/2026?period=Q3")
    assert page.get_attribute('#quarters button[aria-pressed="true"]', "aria-pressed") == "true"
    assert page.inner_text('#quarters button[aria-pressed="true"]').startswith("Q3")
    page.goto(f"{base}/status")
    page.wait_for_selector("#rows tr")
    assert page.url == f"{base}/"
    page.goto(f"{base}/timeline")
    page.wait_for_selector("#fy-timeline:not([hidden]) #tl-rows tr")
    assert "period=FY" in page.url
    page.close()


def test_no_draft_marks_without_kit_and_marks_with_kit(server, browser):
    base, ids = server
    page = browser.new_page()
    page.goto(f"{base}/product/{ids['handmade']}/2026?period=Q1")
    page.wait_for_selector(".result-cell")
    tabs = page.inner_text("#quarters")
    assert "DRAFT" not in tabs and "✓" not in tabs
    assert page.is_hidden("#partial")  # every result is in
    assert page.is_hidden("#approval")
    page.goto(f"{base}/product/{ids['kit']}/2026?period=Q1")
    page.wait_for_selector(".result-cell")
    page.wait_for_function("document.querySelector('#quarters').innerText.includes('✓')")
    assert "Approved goals version 1 (P1) · ✓ signed 14.02.2026" in page.inner_text("#approval")
    assert "default rules" in page.inner_text("#rules-note")
    # a percent like the kit, not a 0–1 ratio; a no-break space keeps "%" on the figure's line
    assert page.inner_text("#weighted").endswith("\u00a0%")
    # the fixture's Q1 has 4 of 5 results: a note instead of a band that missing results would paint
    assert "4 of 5 results entered" in page.inner_text("#partial")
    assert "sema-none" in page.get_attribute("#semaforo-kr-mark >> xpath=..", "class")
    # Goals tab: the approved version, and no pointer to kit files a viewer does not have
    page.click('#tabs [data-tab="goals"]')
    assert "Approved version P1" in page.inner_text("#goals-tab")
    goals_text = page.inner_text("#goals-tab").lower()  # .score-label is upper-case
    assert "approved version only" in goals_text and ".html" not in goals_text  # no files a viewer lacks
    page.reload()
    page.wait_for_selector("#goals-tab:not([hidden])")  # the tab survives a refresh
    page.close()


def test_data_menu_by_keyboard_and_edit_keeps_the_period(server, browser):
    base, ids = server
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(f"{base}/product/{ids['handmade']}/2026?period=Q3")
    page.wait_for_selector(".result-cell")
    page.focus("#data-menu-btn")
    page.keyboard.press("Enter")
    assert page.is_visible("#data-menu")
    assert page.evaluate("document.activeElement.textContent") == "Import"
    page.keyboard.press("Escape")
    assert page.is_hidden("#data-menu")
    assert page.evaluate("document.activeElement.id") == "data-menu-btn"
    # the bar wraps at 1280px without hiding the period tabs
    assert page.is_visible("#quarters button >> nth=4")
    page.click("#data-menu-btn")
    page.click('#data-menu a:has-text("Edit values")')
    page.wait_for_load_state("networkidle")
    assert page.evaluate("localStorage.getItem('goalz.quarter')") == "3"
    assert page.evaluate(f"localStorage.getItem('goalz.productId')") == str(ids["handmade"])
    assert "/edit" in page.url and "period=" not in page.url
    page.close()


def test_export_product_shows_draft_and_source_details(server, browser):
    base, ids = server
    page = browser.new_page()
    page.goto(f"{base}/product/{ids['export']}/2026?period=Q1")
    page.wait_for_selector(".result-cell")
    assert "DRAFT — goals not approved in the goals system" in page.inner_text("#approval")
    page.wait_for_function("document.querySelector('#quarters').innerText.includes('DRAFT')")
    page.click(".info-btn")
    pop = page.inner_text(".popover")
    assert "Baseline: 29,00" in pop
    assert "Fact date: 31.03.2026" in pop
    assert "KR type: metric" in pop
    assert "Why this goal" in pop
    page.close()


def _api(path: str, payload: dict) -> dict:
    req = urllib.request.Request(f"{BASE_URL}{path}", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=10).read())


def test_import_page_suggests_and_remembers(server, browser):
    from tests.export_helpers import export_row, export_xlsx
    base, _ids = server
    xmime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    # A remembered mapping for "Аудио" (target 30), and a product with a similar name.
    first = _post_file("/api/import/analyze", "e.xlsx", xmime,
                       export_xlsx([export_row(product="Аудио", target="30")]))["books"]
    remembered = _api("/api/admin/product", {"name": "Remembered", "cpo_name": "X", "sort_order": 9})["id"]
    _api("/api/import/apply", {"books": first, "decisions": [{
        "group_key": "Аудио", "action": "map", "product_id": remembered, "year": 2026}]})
    _api("/api/admin/product", {"name": "Кошелёк", "cpo_name": "Y", "sort_order": 10})

    xlsx = export_xlsx([
        export_row(product="Аудио", target="32"),
        export_row(product="Кошелек", kr_id="9101"),
        export_row(product="Музыка", kr_id="9201", status="нет согласования"),
    ])
    page = browser.new_page()
    page.goto(f"{base}/import")
    page.set_input_files("#file", files=[{"name": "export.xlsx", "mimeType": xmime, "buffer": xlsx}])
    page.wait_for_selector("#books tr[data-key='Аудио']")

    def row(key):
        return page.locator(f"#books tr[data-key='{key}']")

    assert "you chose this before" in row("Аудио").inner_text()
    assert "similar name, confirm" in row("Кошелек").inner_text()
    assert row("Кошелек").locator("select.act").input_value() == "create"
    page.click("#bulk-map")
    assert row("Кошелек").locator("select.act").input_value() == "create"
    assert row("Музыка").locator("input.accept-draft").count() == 1
    assert "DRAFT" in row("Музыка").inner_text()

    row("Музыка").locator("input.newname").fill("Музыка Х")
    row("Музыка").locator("input.newname").dispatch_event("change")
    page.reload()
    page.wait_for_selector("#books tr[data-key='Музыка']")
    assert row("Музыка").locator("input.newname").input_value() == "Музыка Х"

    row("Музыка").locator("input.accept-draft").check()
    page.click("#to-review")
    page.wait_for_selector("#review-section:not([hidden]) del.tc")
    page.reload()
    page.wait_for_selector("#review-section:not([hidden]) del.tc")  # the step survives a refresh
    page.click("#apply")
    page.wait_for_selector("#result-section:not([hidden]) a.go-dash")
    hrefs = page.eval_on_selector_all("a.go-dash", "els => els.map(e => e.getAttribute('href'))")
    assert f"/product/{remembered}/2026" in hrefs
    assert "Технический" not in page.content()
    page.close()


def test_import_page_keeps_scroll_position(server, browser):
    from tests.export_helpers import export_row, export_xlsx
    base, _ids = server
    xmime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    xlsx = export_xlsx([export_row(product=f"Группа {i}", kr_id=str(500 + i)) for i in range(12)])
    page = browser.new_page(viewport={"width": 1200, "height": 400})
    page.goto(f"{base}/import")
    page.set_input_files("#file", files=[{"name": "export.xlsx", "mimeType": xmime, "buffer": xlsx}])
    page.wait_for_selector("#books tr[data-key='Группа 11']")
    page.evaluate("window.scrollTo(0, 300)")
    page.wait_for_timeout(400)
    page.reload()
    page.wait_for_selector("#books tr[data-key='Группа 11']")
    page.wait_for_function("Math.abs(window.scrollY - 300) < 5", timeout=3000)
    page.close()


def test_portfolio_remembers_the_picked_quarter(server, browser):
    """Review A8: the quarter picked with the arrows survives a refresh."""
    base, _ = server
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(f"{base}/")
    page.wait_for_selector("#rows tr")
    first = page.text_content("#period")
    page.click("#q-dec")
    page.wait_for_function(f"document.getElementById('period').textContent !== {first!r}")
    picked = page.text_content("#period")
    page.reload()
    page.wait_for_selector("#rows tr")
    page.wait_for_function(f"document.getElementById('period').textContent === {picked!r}")
    page.close()


def test_open_submetrics_stay_open_after_refresh(server, browser):
    """Review A11: an opened ▸ sub-metric row is kept across a refresh."""
    import json as _json
    import urllib.request
    base, ids = server
    with urllib.request.urlopen(f"{base}/api/dashboard?product_id={ids['handmade']}&year=2026&quarter=3") as r:
        mid = next(m["id"] for g in _json.loads(r.read())["groups"] for m in g["metrics"] if m["name"] == "Churn")
    req = urllib.request.Request(f"{base}/api/metric/{mid}/has-submetrics", method="PUT",
                                 data=b'{"has_submetrics": true}', headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(f"{base}/product/{ids['handmade']}/2026?period=Q3")
    page.wait_for_selector(".sub-toggle")
    page.click(".sub-toggle")
    page.wait_for_selector('.sub-toggle[aria-expanded="true"]')
    page.reload()
    page.wait_for_selector('.sub-toggle[aria-expanded="true"]', timeout=5000)
    page.close()


def test_open_popover_stays_open_after_refresh(server, browser):
    """An opened (i) popover comes back after a refresh; closing it is remembered too."""
    base, ids = server
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(f"{base}/product/{ids['handmade']}/2026?period=Q3")
    page.wait_for_selector(".info-btn")
    page.click(".info-btn")
    page.wait_for_selector(".popover")
    title = page.inner_text(".popover h4")
    page.reload()
    page.wait_for_selector(".popover", timeout=5000)
    assert page.inner_text(".popover h4") == title
    page.keyboard.press("Escape")
    page.wait_for_selector(".popover", state="detached")
    page.reload()
    page.wait_for_selector(".info-btn")
    page.wait_for_timeout(500)
    assert page.query_selector(".popover") is None
    page.close()


@pytest.fixture(scope="module")
def demo_path_server(server):
    """A second server with GOALZ_BASE_PATH=/demo on the same test database."""
    port = PORT + 2
    env = dict(os.environ, DATABASE_URL=settings.test_database_url, GOALZ_BASE_PATH="/demo")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                            cwd=BACKEND, env=env)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(f"http://localhost:{port}/api/health", timeout=1).read()
                break
            except (urllib.error.URLError, OSError):
                time.sleep(0.2)
        yield f"http://localhost:{port}", server[1]
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_app_works_under_demo_path(demo_path_server, browser):
    """Like nginx's `location /demo/ { proxy_pass http://app/; }`: every request under
    https://site.test/demo/ goes to the app with /demo stripped; anything else is a 404."""
    app_url, ids = demo_path_server
    page = browser.new_page()
    outside = []

    def proxy(route):
        url = route.request.url
        if not url.startswith("http://site.test/demo/"):
            outside.append(url)
            return route.fulfill(status=404, body="outside /demo")
        resp = page.request.fetch(app_url + url[len("http://site.test/demo"):], method=route.request.method,
                                  headers=route.request.headers, data=route.request.post_data_buffer,
                                  max_redirects=0)
        headers = dict(resp.headers)
        if "location" in headers and headers["location"].startswith("/"):
            headers["location"] = "http://site.test" + headers["location"]
        route.fulfill(status=resp.status, headers=headers, body=resp.body())

    page.route("http://site.test/**", proxy)
    page.goto("http://site.test/demo/")
    page.wait_for_selector("a[href*='/demo/product/']")
    page.goto(f"http://site.test/demo/product/{ids['handmade']}/2026?period=Q2")
    page.wait_for_selector(".result-cell")
    page.goto("http://site.test/demo/edit")
    page.wait_for_selector("#rows tr")
    assert outside == [], outside
    page.close()
