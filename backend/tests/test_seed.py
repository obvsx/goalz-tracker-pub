"""The demo seed: every product but Ember has goals; the home page shows them as complete."""
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

import seed
from app.models import Metric, Product
from app.routers.status import goals_light


def test_seed_gives_products_goals(db, db_engine, monkeypatch):
    monkeypatch.setattr(seed, "engine", db_engine)
    monkeypatch.setattr(seed, "SessionLocal", sessionmaker(bind=db_engine))
    seed.run()
    notes = {}
    for p in db.scalars(select(Product)).all():
        metrics = db.scalars(select(Metric).where(Metric.product_id == p.id, Metric.year == seed.YEAR)).all()
        notes[p.name] = goals_light(metrics)
    assert notes["Ember"]["note"] == "no goals yet"
    assert notes["Slate"]["light"] == "red" and "targets set" in notes["Slate"]["note"]
    others = {n: v for n, v in notes.items() if n not in ("Ember", "Slate")}
    assert len(others) == 13
    assert all(v["light"] == "green" for v in others.values()), others
