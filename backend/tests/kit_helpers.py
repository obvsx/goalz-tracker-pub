"""Shared helpers for the goal-workbook snapshot tests. Fixtures are written by
the kit's own export (tests/fixtures/make_fixtures.py)."""
from __future__ import annotations

import json
import os

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture_bytes(name: str) -> bytes:
    with open(os.path.join(FIXTURES, name), "rb") as f:
        return f.read()


def fixture(name: str) -> dict:
    return json.loads(fixture_bytes(name))


def analyze(client, name: str = "signed.snapshot.json", payload: bytes | None = None):
    resp = client.post("/api/import/analyze", files={
        "file": (name, payload if payload is not None else fixture_bytes(name), "application/json")})
    return resp


def decide(book: dict, action: str = "create", **kw) -> dict:
    return {"group_key": book["group_key"], "action": action, "year": book["year"], **kw}


def import_snapshot(client, fixture_name: str, action: str = "create", **kw) -> dict:
    """analyze → apply in one go; returns the apply result for the one book."""
    resp = analyze(client, fixture_name)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    book = body["books"][0]
    if action == "map" and "product_id" not in kw:
        kw["product_id"] = book["suggestion"]["product_id"]
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book, action, **kw)]})
    assert resp.status_code == 200, resp.text
    return resp.json()["books"][0]


def preview_snapshot(client, fixture_name: str, action: str = "map", **kw) -> dict:
    body = analyze(client, fixture_name).json()
    book = body["books"][0]
    if action == "map" and "product_id" not in kw:
        kw["product_id"] = book["suggestion"]["product_id"]
    resp = client.post("/api/import/preview", json={"books": body["books"], "decisions": [decide(book, action, **kw)]})
    assert resp.status_code == 200, resp.text
    return resp.json()["books"][0]


def dashboard(client, product_id: int, year: int, quarter: int) -> dict:
    resp = client.get(f"/api/dashboard?product_id={product_id}&year={year}&quarter={quarter}")
    assert resp.status_code == 200, resp.text
    return resp.json()
