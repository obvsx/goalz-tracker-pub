"""Bad input gets a clear 4xx, never a 500 (app/limits.py, schemas._Input)."""
import io
import zipfile

import app.limits as limits
from app.models import ArchGoal, Metric, MetricQuarter, Product


def _quarter(db):
    p = Product(name="P", cpo_name="")
    db.add(p); db.flush()
    g = ArchGoal(product_id=p.id, year=2026, name="G")
    db.add(g); db.flush()
    m = Metric(product_id=p.id, arch_goal_id=g.id, year=2026, name="M")
    db.add(m); db.flush()
    q = MetricQuarter(metric_id=m.id, quarter=1)
    db.add(q); db.commit()
    return q.id


def test_nan_and_infinity_are_refused(client, db):
    qid = _quarter(db)
    for bad in ('NaN', 'Infinity'):
        r = client.put(f"/api/quarter/{qid}", content='{"target_value": %s}' % bad,
                       headers={"Content-Type": "application/json"})
        assert r.status_code == 422, (bad, r.text)


def test_too_big_number_is_422(client, db):
    qid = _quarter(db)
    r = client.put(f"/api/quarter/{qid}", json={"target_value": 1e30})
    assert r.status_code == 422 and "out of range" in r.json()["detail"]


def test_missing_parent_is_409(client, db):
    r = client.post("/api/admin/arch-goal", json={"product_id": 999999, "year": 2026, "name": "G"})
    assert r.status_code == 409


def test_huge_id_is_not_500(client, db):
    assert client.get("/api/dashboard?product_id=99999999999&year=2026&quarter=1").status_code in (404, 422)


def test_upload_size_and_zip_bomb(client, db, monkeypatch):
    monkeypatch.setattr(limits, "MAX_UPLOAD", 1000)
    monkeypatch.setattr(limits, "MAX_UNZIPPED", 5000)
    r = client.post("/api/import/analyze", files={"file": ("big.csv", b"x" * 2000, "text/csv")})
    assert r.status_code == 413
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/sheet.xml", "0" * 100000)
    r = client.post("/api/import/analyze", files={"file": ("bomb.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 413 and "unpacks" in r.json()["detail"]
