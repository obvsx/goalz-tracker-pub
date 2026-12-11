"""Regression tests for the review of 2026-12-10 (docs/review-2026-12-10.md). Fictional data only."""
from decimal import Decimal

from app import scoring
from app.dashboard import build_dashboard
from app.models import ArchGoal, Metric, MetricQuarter, Product


def _thirds(db):
    p = Product(name="Thirds", cpo_name="X", sort_order=1)
    db.add(p); db.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="Growth", sort_order=1)
    db.add(g); db.flush()
    for i, (target, result) in enumerate(((3, 2), (3, 3), (3, 3)), start=1):
        m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="M%d" % i,
                   direction="higher_better", sort_order=i)
        m.quarters.append(MetricQuarter(quarter=3, weight=Decimal("33.33"),
                                        target_value=Decimal(target), result_value=Decimal(result)))
        db.add(m)
    db.flush()
    return p


def test_scores_keep_four_decimals(db):
    """B5: the app sends 4 decimals (the page shows "88,89 %"), not a 2-decimal ratio."""
    out = build_dashboard(db, _thirds(db).id, 2026, 3)
    assert out.weighted_result == 0.8889  # (33.33·0.6667 + 33.33 + 33.33) / 99.99
    assert 0.6667 in [m.attainment for m in out.groups[0].metrics]
    assert out.groups[0].subtotal == 0.8889


def test_weights_in_thirds_are_valid(db):
    """B5: 33.33 × 3 = 99.99 is a full 100 %, no red "Σ weight 99,99%"."""
    out = build_dashboard(db, _thirds(db).id, 2026, 3)
    assert out.weight_sum == 99.99
    assert out.weights_valid is True
    mk = lambda w: scoring.MetricScoreInput(weight=Decimal(w), target=None, result=None, direction="higher_better",
                                               cap=None, floor=None, include_in_semaforo=True)  # noqa: E731
    assert scoring.weights_valid([mk("60"), mk("39.9")]) is False


# --------------------------------------------------------------------- import

import json  # noqa: E402

from sqlalchemy import select  # noqa: E402

from tests.kit_helpers import analyze, decide, fixture, import_snapshot  # noqa: E402


def test_draft_flags_flipped_in_the_browser_are_refused(client, db):
    """B14: approval flags come from the server's analysis, not from the browser's copy."""
    body = analyze(client, "draft.snapshot.json").json()
    book = body["books"][0]
    book["approval"]["approved"] = True
    book["approval"]["draft"] = False
    for p in book["approval"]["periods"].values():
        p["draft"] = False
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book)]})
    assert resp.status_code == 400, resp.text
    assert db.scalars(select(Product)).all() == []
    # an edited number is refused the same way, on preview too
    body = analyze(client, "signed.snapshot.json").json()
    body["books"][0]["goals"][0]["name"] = "Changed in the browser"
    resp = client.post("/api/import/preview", json={"books": body["books"], "decisions": [decide(body["books"][0])]})
    assert resp.status_code == 400


def test_renamed_objective_leaves_no_ghost(client, db):
    """B13: renaming an objective in the workbook renames it in the app; no empty objective is left."""
    first = import_snapshot(client, "signed.snapshot.json")
    snap = fixture("signed.snapshot.json")
    for it in snap["items"]:
        if it["item_id"] == "G01":
            it["name"] = "One, renamed"
    body = analyze(client, "renamed.snapshot.json", payload=json.dumps(snap).encode()).json()
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [
        decide(book, "map", product_id=first["product_id"])]})
    assert resp.status_code == 200, resp.text
    goals = db.scalars(select(ArchGoal).where(ArchGoal.product_id == first["product_id"])).all()
    names = sorted(g.name for g in goals)
    assert names == ["One, renamed", "Two"], names
    for g in goals:
        assert db.scalars(select(Metric).where(Metric.arch_goal_id == g.id)).first() is not None


# --------------------------------------------------------------------- due rule

from datetime import date  # noqa: E402

from app.models import ProductYear  # noqa: E402
from app.routers.status import results_due, results_light  # noqa: E402


def test_one_due_rule_quarter_end_plus_days(db):
    """B6: before quarter end + results_due_days the app says "not due until", like the kit."""
    p = _thirds(db)
    metrics = db.scalars(select(Metric).where(Metric.product_id == p.id)).all()
    for m in metrics:
        for q in m.quarters:
            q.result_value = None
    db.flush()
    due = results_due(2026, 3, 30)
    assert due == date(2026, 10, 30)
    light = results_light(metrics, 3, due, date(2026, 10, 15))
    assert (light["state"], light["note"]) == ("none", "not due until 30.10.2026")
    assert results_light(metrics, 3, due, date(2026, 10, 31))["state"] == "missing"
    assert results_due(2026, 3, None) == date(2026, 9, 30)


def test_import_stores_results_due_days(client, db):
    res = import_snapshot(client, "signed.snapshot.json")
    row = db.scalars(select(ProductYear).where(ProductYear.product_id == res["product_id"])).one()
    want = fixture("signed.snapshot.json")["deadlines"].get("results_due_days")
    assert row.results_due_days == (int(want) if want else None)


# --------------------------------------------------------------------- goal workbook upload

import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

from app import kit_workbook  # noqa: E402


def _kit_workbook_bytes(signed: str) -> bytes:
    """A fictional goal workbook built by the kit's own demo builders."""
    kit = kit_workbook.kit_dir()
    with tempfile.TemporaryDirectory() as tmp:
        path = f"{tmp}/Nova_2026.xlsx"
        code = ("import sys; sys.path.insert(0, %r); from demo import single_workbook; "
                "single_workbook(%r, product='Nova', signed=%r)" % (kit, path, signed))
        subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True)
        with open(path, "rb") as f:
            return f.read()


def test_goal_workbook_upload_goes_through_the_snapshot_flow(client, db):
    """Owner decision (b): the Import page takes the goal workbook .xlsx; the kit exports it (draft)."""
    payload = _kit_workbook_bytes("no")
    assert kit_workbook.is_kit_workbook(payload)
    resp = client.post("/api/import/analyze", files={
        "file": ("Nova_2026.xlsx", payload,
                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    book = body["books"][0]
    assert book["kind"] == "kit" and book["suggested_name"] == "Nova"
    assert any("goal workbook Nova_2026.xlsx" in w for w in book["warnings"])
    # a draft: refused without the tick, imported with it
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book)]})
    assert resp.status_code == 422
    resp = client.post("/api/import/apply", json={"books": body["books"],
                                                  "decisions": [decide(book, accept_draft=True)]})
    assert resp.status_code == 200, resp.text
    pid = resp.json()["books"][0]["product_id"]
    names = sorted(m.name for m in db.scalars(select(Metric).where(Metric.product_id == pid)))
    assert names == ["MAU", "Sales"]


def test_signed_goal_workbook_imports_without_tick(client, db):
    payload = _kit_workbook_bytes("yes")
    body = client.post("/api/import/analyze", files={"file": ("Nova_2026.xlsx", payload, "application/octet-stream")}).json()
    book = body["books"][0]
    assert book["approval"]["approved"] is True
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book)]})
    assert resp.status_code == 200, resp.text


def test_plain_xlsx_is_not_a_kit_workbook():
    assert kit_workbook.is_kit_workbook(b"not a zip") is False


# --------------------------------------------------------------------- round two

from app.routers.status import default_goals_year  # noqa: E402


def test_home_shows_this_years_approval_until_next_year_exists(client, db):
    """B22: after importing an approved 2026 snapshot in December 2026, the home page shows 2026 goals."""
    import_snapshot(client, "signed.snapshot.json")
    assert default_goals_year(db, date(2026, 12, 10)) == 2026
    p = db.scalars(select(Product)).first()
    g = ArchGoal(product_id=p.id, year=2027, name="Next", sort_order=0)
    db.add(g); db.flush()
    db.add(Metric(product_id=p.id, arch_goal_id=g.id, year=2027, name="M", direction="higher_better"))
    db.flush()
    assert default_goals_year(db, date(2026, 12, 10)) == 2027


def _afisha_bytes() -> bytes:
    """The kit demo's Афиша: P1 signed, a later P2 submitted but not signed."""
    kit = kit_workbook.kit_dir()
    with tempfile.TemporaryDirectory() as tmp:
        path = f"{tmp}/Афиша_2026.xlsx"
        code = "import sys; sys.path.insert(0, %r); from demo import afisha; afisha(%r)" % (kit, path)
        subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True)
        with open(path, "rb") as f:
            return f.read()


def test_upload_prefers_the_signed_version_over_a_later_draft(client, db):
    """Review A1: the upload used to always export --draft, so a signed P1 lost to an unsigned P2."""
    body = client.post("/api/import/analyze", files={"file": ("Афиша_2026.xlsx", _afisha_bytes(),
                                                              "application/octet-stream")}).json()
    book = body["books"][0]
    assert book["approval"]["approved"] is True
    assert book["approval"]["plan"] == "P1"


def test_portfolio_goals_light_accepts_weights_in_thirds():
    """Review A3: 33.33 × 3 = 99.99 is green on the dashboard, so it is green on the portfolio too."""
    from app.routers.status import _checks_light
    metrics = []
    for i in range(3):
        m = Metric(id=i + 1, name="M%d" % i, direction="higher_better")
        m.quarters.append(MetricQuarter(quarter=1, weight=Decimal("33.33"), target_value=Decimal(3)))
        metrics.append(m)
    assert _checks_light(metrics)["light"] == "green"


def test_kit_book_relabelled_plain_is_refused(client, db):
    """Review A4: sending kind "plain" used to skip the seal and the draft tick."""
    body = analyze(client, "draft.snapshot.json").json()
    body["books"][0]["kind"] = "plain"
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(body["books"][0])]})
    assert resp.status_code == 400, resp.text
    assert db.scalars(select(Product)).all() == []


def test_dashboard_rounds_half_up_like_the_kit():
    """Review A5: round(float) gave 0.9361 where the kit's half-up gives 0.9362."""
    from app.dashboard import round4
    assert round4(Decimal("0.93615")) == 0.9362
    assert round4(Decimal("1.00005")) == 1.0001
    assert round4(None) is None


def test_snapshot_with_too_long_texts_imports(client, db):
    """Review A6: a long unit, plan id or a bad signed date in a snapshot used to crash apply (500); texts are kept whole."""
    snap = fixture("signed.snapshot.json")
    kr = next(it for it in snap["items"] if it["kind"] == "kr")
    kr["unit"] = "очень длинная единица измерения " * 3
    snap["plan"]["iteration_id"] = "P" * 30
    snap["plan"]["signed_date"] = "14 февраля 2026 года"
    body = analyze(client, "long.snapshot.json", payload=json.dumps(snap).encode()).json()
    book = body["books"][0]
    resp = client.post("/api/import/apply", json={"books": body["books"], "decisions": [decide(book)]})
    assert resp.status_code == 200, resp.text
    assert kr["unit"].strip() in {m.unit for m in db.scalars(select(Metric))}  # kept whole
    row = db.scalars(select(ProductYear)).one()
    assert row.plan_iteration == "P" * 30 and row.signed_date is None  # a non-date is not a date


def test_full_year_agreed_attainment_is_manual_and_can_be_cleared(client, db):
    """Review A7: an annual agreed attainment showed as "Calculated" and could not be edited."""
    p = _thirds(db)
    m = db.scalars(select(Metric).where(Metric.product_id == p.id)).first()
    m.year_weight, m.year_target, m.year_result = Decimal(100), Decimal(10), Decimal(5)
    m.year_manual_attainment = Decimal("0.9")
    db.commit()
    row = lambda: next(r for g in client.get(f"/api/dashboard?product_id={p.id}&year=2026&quarter=0").json()["groups"]  # noqa: E731
                       for r in g["metrics"] if r["id"] == m.id)
    assert row()["attainment_manual"] is True and row()["attainment"] == 0.9
    resp = client.put(f"/api/metric/{m.id}/year-manual-attainment", json={"value": 0.75})
    assert resp.status_code == 200
    assert row()["attainment"] == 0.75
    client.put(f"/api/metric/{m.id}/year-manual-attainment", json={"value": None})
    assert row()["attainment_manual"] is False and row()["attainment"] == 0.5


def test_portfolio_period_shift_keeps_this_years_goals(client, db):
    """Review A8 (B22 again): moving to another quarter forced goals_year = year + 1, so this
    year's goals vanished when next year had none. Without goals_year the server decides."""
    p = Product(name="Solo", cpo_name="X", sort_order=1)
    db.add(p); db.flush()
    db.add(ProductYear(product_id=p.id, year=2025, source="kit", approved=True, plan_iteration="P1"))
    db.commit()
    assert client.get("/api/status?year=2025&quarter=2").json()["goals_year"] == 2025
    db.add(ProductYear(product_id=p.id, year=2026, source="kit", approved=True, plan_iteration="P1"))
    db.commit()
    assert client.get("/api/status?year=2025&quarter=2").json()["goals_year"] == 2026


def test_snapshot_with_nan_is_refused_cleanly(client, db):
    """Deferred minor: "NaN" in a snapshot number became Decimal('NaN') and crashed later (500)."""
    snap = fixture("signed.snapshot.json")
    kr = next(it for it in snap["items"] if it["kind"] == "kr")
    next(iter(kr["periods"].values()))["target"] = "NaN"
    resp = analyze(client, "nan.snapshot.json", payload=json.dumps(snap).encode())
    assert resp.status_code == 422, resp.text
    assert "Not a number" in resp.text
