"""The app behind a proxy at /demo: pages carry the base path in links and in window.GOALZ_BASE,
redirects keep it. The proxy strips /demo before the request reaches the app."""
import pytest

import app.main as main


@pytest.fixture
def demo_base(monkeypatch):
    monkeypatch.setattr(main, "BASE", "/demo")
    main._pages.clear()
    yield
    main._pages.clear()


def test_page_carries_the_base(client, demo_base):
    text = client.get("/").text
    assert 'window.GOALZ_BASE = "/demo";' in text
    assert 'href="/demo/static/styles.css' in text and 'src="/demo/static/api.js' in text
    assert 'href="/static' not in text and 'src="/static' not in text


def test_redirect_keeps_the_base(client, demo_base):
    r = client.get("/timeline?product=3&year=2026", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/demo/product/3/2026?period=FY"
    r = client.get("/?product=3&year=2026&quarter=2", follow_redirects=False)
    assert r.headers["location"] == "/demo/product/3/2026?period=Q2"


def test_no_base_locally(client):
    main._pages.clear()
    text = client.get("/edit").text
    assert 'window.GOALZ_BASE = "";' in text and 'src="/static/editing.js' in text
