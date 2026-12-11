"""Portfolio → product · year → Data: routes and redirects from old URLs."""


def test_portfolio_is_the_root(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert 'data-page="portfolio"' in resp.text


def test_product_page(client):
    resp = client.get("/product/7/2026?tab=goals&period=Q3")
    assert resp.status_code == 200
    assert 'data-page="product"' in resp.text
    assert client.get("/product").status_code == 200


def test_old_urls_redirect(client):
    r = client.get("/?product=7&year=2026&quarter=3", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (307, "/product/7/2026?period=Q3")
    r = client.get("/?product=7&year=2026&quarter=0", follow_redirects=False)
    assert r.headers["location"] == "/product/7/2026?period=FY"
    r = client.get("/status", follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (307, "/")
    r = client.get("/timeline", follow_redirects=False)
    assert r.headers["location"] == "/product?period=FY"
    r = client.get("/timeline?product=3&year=2025", follow_redirects=False)
    assert r.headers["location"] == "/product/3/2025?period=FY"


def test_every_page_has_the_bar_and_no_link_rows(client):
    for path in ("/", "/product/1/2026", "/edit", "/admin", "/import", "/evaluate"):
        text = client.get(path).text
        assert 'id="app-bar"' in text, path
        assert "page-nav" not in text, path
        assert "/static/shell.js" in text, path
