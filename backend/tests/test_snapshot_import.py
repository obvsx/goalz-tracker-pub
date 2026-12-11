"""Reading kit snapshots on the import page (analyze)."""
import json

import pytest

from app.models import Product, ProductSourceKey
from app.snapshot_import import SnapshotError, parse_snapshot
from tests.kit_helpers import analyze, fixture, fixture_bytes


def test_signed_snapshot_becomes_one_book():
    books = parse_snapshot(fixture_bytes("signed.snapshot.json"))
    assert len(books) == 1
    b = books[0]
    assert (b["kind"], b["source_key"], b["suggested_name"], b["year"]) == ("kit", "kit:Test", "Test", 2026)
    assert b["approval"]["approved"] is True
    assert b["approval"]["plan"] == "P1"
    assert b["approval"]["signed_date"] == "2026-02-14"
    assert b["approval"]["periods"]["Q1"]["draft"] is False
    assert sorted(b["periods"]) == [0, 1, 2]
    assert [g["name"] for g in b["goals"]] == ["One", "Two"]
    kr = b["goals"][0]["metrics"][0]
    assert kr["source_item_id"] == "G01.KR1"
    assert kr["periods"]["1"]["weight"] == "20"
    assert kr["periods"]["1"]["result"] == "9"
    assert b["weight_sums"]["1"] == "100"
    assert b["rules"] == {}


def test_numbers_stay_strings_end_to_end():
    b = parse_snapshot(fixture_bytes("rules.snapshot.json"))[0]
    for g in b["goals"]:
        for m in g["metrics"]:
            for values in m["periods"].values():
                for v in values.values():
                    assert v is None or isinstance(v, str)


def test_version_mismatch_is_422(client, db):
    snap = fixture("signed.snapshot.json")
    snap["version"] = 2
    resp = analyze(client, "x.snapshot.json", json.dumps(snap).encode())
    assert resp.status_code == 422
    assert resp.json()["detail"] == "Snapshot format version 2 is not supported by this app (expected 1)."


def test_floats_are_422(client, db):
    text = fixture_bytes("signed.snapshot.json").decode().replace('"weight": "20"', '"weight": 20.0', 1)
    resp = analyze(client, "x.snapshot.json", text.encode())
    assert resp.status_code == 422
    assert "must be strings" in resp.json()["detail"]
    with pytest.raises(SnapshotError):
        parse_snapshot(text.encode())


def test_not_a_snapshot_is_422(client, db):
    resp = analyze(client, "x.json", b'{"hello": "world"}')
    assert resp.status_code == 422
    assert "goal workbook snapshot" in resp.json()["detail"]


def test_draft_snapshot_is_not_approved():
    b = parse_snapshot(fixture_bytes("draft.snapshot.json"))[0]
    assert b["approval"]["approved"] is False
    assert b["approval"]["draft"] is True
    assert b["approval"]["periods"]["Q1"]["draft"] is True
    assert any(w.startswith("DRAFT") for w in b["warnings"])


def test_correction_is_named_not_imported():
    b = parse_snapshot(fixture_bytes("rules.snapshot.json"))[0]
    assert "1 correction ×0,9 for Q1 will not be applied; scores will differ from the kit page." in b["warnings"]
    names = [m["source_item_id"] for g in b["goals"] for m in g["metrics"]]
    assert "C01" not in names
    groups = {g["name"]: g for g in b["goals"]}
    assert groups["RUN"]["is_run"] is True
    mon = groups["MONITORING"]["metrics"][0]
    assert mon["include_in_semaforo"] is False
    assert mon["periods"]["1"]["weight"] == "0"


def test_known_kit_key_maps_without_asking(client, db):
    p = Product(name="Something else", cpo_name="", sort_order=1)
    db.add(p)
    db.flush()
    db.add(ProductSourceKey(product_id=p.id, source_key="kit:Test", label="Test"))
    db.commit()
    resp = analyze(client)
    assert resp.status_code == 200, resp.text
    assert resp.json()["books"][0]["suggestion"] == {"product_id": p.id, "basis": "remembered", "candidate_id": None, "candidate_name": None}
