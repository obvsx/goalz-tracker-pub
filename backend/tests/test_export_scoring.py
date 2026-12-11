"""Scoring and display of goals-system export fields (fictional data)."""
from decimal import Decimal

from app import scoring
from tests.export_helpers import export_row, export_xlsx

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _import(client, rows, name="Аудио", accept_draft=True):
    resp = client.post("/api/import/analyze",
                       files={"file": ("export.xlsx", export_xlsx(rows), XLSX)})
    assert resp.status_code == 200, resp.text
    books = resp.json()["books"]
    decisions = [{"group_key": b["group_key"], "action": "create", "year": 2026,
                  "name": name, "accept_draft": accept_draft} for b in books]
    resp = client.post("/api/import/apply", json={"books": books, "decisions": decisions})
    assert resp.status_code == 200, resp.text
    return resp.json()["books"][0]["product_id"]


def _dash(client, pid, quarter=1):
    resp = client.get(f"/api/dashboard?product_id={pid}&year=2026&quarter={quarter}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def _metric(body):
    return body["groups"][0]["metrics"][0]


def _binary(result):
    return scoring.MetricScoreInput(weight=Decimal(50), target=None, result=result,
                                    direction="higher_better", cap=None, floor=None,
                                    include_in_semaforo=True, formula="binary")


def test_binary_one_is_100_zero_is_0_blank_is_0():
    assert scoring.attainment(_binary(Decimal(1))) == Decimal("1")
    assert scoring.attainment(_binary(Decimal(0))) == Decimal("0")
    assert scoring.attainment(_binary(None)) == Decimal("0")


def test_binary_kr_scores_from_its_fact(client, db):
    pid = _import(client, [export_row(kr_type="бинарный", target="", fact="1", start="")])
    assert _metric(_dash(client, pid))["attainment"] == 1.0


def test_kpi_metric_scores_with_points(client, db):
    pid = _import(client, [export_row(kr_type="KPI", target="32", fact="36", kpi_min="20",
                                      kpi_min_progress="50", kpi_max="40",
                                      kpi_max_progress="120")])
    assert _metric(_dash(client, pid))["attainment"] == 1.1


def _import_file(client, xlsx, name):
    resp = client.post("/api/import/analyze", files={"file": ("export.xlsx", xlsx, XLSX)})
    assert resp.status_code == 200, resp.text
    books = resp.json()["books"]
    decisions = [{"group_key": b["group_key"], "action": "create", "year": 2026,
                  "name": name, "accept_draft": True} for b in books]
    resp = client.post("/api/import/apply", json={"books": books, "decisions": decisions})
    assert resp.status_code == 200, resp.text
    return resp.json()["books"][0]["product_id"]


def test_export_approval_does_not_change_the_headline(client, db):
    # One scored KR and one weighted KR without a target: the plain-import headline
    # skips the unscoreable one. A file with the status column must score the same.
    rows = [export_row(fact="35", wq1="50"),
            export_row(kr="Без цели", kr_id="2", target="", fact="", wq1="50", goal="Другая",
                       goal_no="200")]
    with_status = _dash(client, _import_file(client, export_xlsx(rows), "A"))
    without = _dash(client, _import_file(client, export_xlsx(rows, drop=("status",)), "B"))
    assert with_status["approval"]["source"] == "export" and without["approval"] is None
    assert with_status["weighted_result"] == without["weighted_result"]


def test_export_approval_payload(client, db):
    pid = _import(client, [export_row(status="нет согласования", period="Q1"),
                           export_row(status="нет согласования", period="Q2", kr_id="9002")])
    a = _dash(client, pid)["approval"]
    assert a["source"] == "export"
    assert a["period"]["draft"] is True
    assert set(a["periods"]) == {"Q1", "Q2"}


def test_dashboard_payload_has_new_fields(client, db):
    pid = _import(client, [export_row(kr_type="метрический", goal_descr="Зачем",
                                      goal_progress_manual="120", fact_date="31.03.2026")])
    body = _dash(client, pid)
    goal, m = body["groups"][0], _metric(body)
    assert (goal["description"], goal["source_progress"]) == ("Зачем", 120.0)
    assert (m["kr_type"], m["start_value"], m["result_date"]) == ("metric", 29.0, "2026-03-31")
