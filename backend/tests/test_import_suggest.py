"""Product suggestions on the Import page, with their reason (fictional data)."""
from app.models import Product
from tests.export_helpers import export_row, export_xlsx


def _analyze(client, rows):
    resp = client.post("/api/import/analyze", files={"file": (
        "export.xlsx", export_xlsx(rows),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _book(body, group_key):
    return next(b for b in body["books"] if b["group_key"] == group_key)


def _product(db, name, cpo="Кто-то К."):
    p = Product(name=name, cpo_name=cpo, sort_order=1)
    db.add(p)
    db.commit()
    return p


def _apply_map(client, book, product_id):
    resp = client.post("/api/import/apply", json={"books": [book], "decisions": [{
        "group_key": book["group_key"], "action": "map", "product_id": product_id,
        "year": book["year"], "accept_draft": True}]})
    assert resp.status_code == 200, resp.text


def test_remembered_beats_name(client, db):
    chosen = _product(db, "Выбранный")
    _product(db, "Аудио")
    book = _book(_analyze(client, [export_row(product="Аудио")]), "Аудио")
    _apply_map(client, book, chosen.id)
    s = _book(_analyze(client, [export_row(product="Аудио")]), "Аудио")["suggestion"]
    assert s["basis"] == "remembered"
    assert s["product_id"] == chosen.id


def test_equal_product_name(client, db):
    p = _product(db, "Аудио")
    s = _book(_analyze(client, [export_row(product="аудио ")]), "аудио")["suggestion"]
    assert (s["basis"], s["product_id"]) == ("name", p.id)


def test_person_group_matches_cpo(client, db):
    p = _product(db, "Доставка", cpo="Тестов Т.")
    s = _book(_analyze(client, [export_row(product="")]), "Тестов Т.")["suggestion"]
    assert (s["basis"], s["product_id"]) == ("cpo", p.id)


def test_similar_name_not_preselected(client, db):
    p = _product(db, "Кошелёк")
    s = _book(_analyze(client, [export_row(product="Кошелек")]), "Кошелек")["suggestion"]
    assert s["basis"] == "similar"
    assert s["product_id"] is None
    assert (s["candidate_id"], s["candidate_name"]) == (p.id, "Кошелёк")


def test_nothing_matches(client, db):
    _product(db, "Совсем другое")
    s = _book(_analyze(client, [export_row(product="Аудио")]), "Аудио")["suggestion"]
    assert s == {"product_id": None, "basis": None, "candidate_id": None,
                 "candidate_name": None}


def test_mapping_survives_product_rename(client, db):
    p = _product(db, "Аудио")
    book = _book(_analyze(client, [export_row(product="Аудио")]), "Аудио")
    _apply_map(client, book, p.id)
    resp = client.put(f"/api/admin/product/{p.id}",
                      json={"name": "Audio (renamed)", "cpo_name": "Кто-то К.", "sort_order": 1})
    assert resp.status_code == 200, resp.text
    s = _book(_analyze(client, [export_row(product="Аудио")]), "Аудио")["suggestion"]
    assert (s["basis"], s["product_id"]) == ("remembered", p.id)


def test_long_group_key_remembered(client, db):
    p = _product(db, "Длинный")
    long_name = "Продукт " + "х" * 142
    book = _book(_analyze(client, [export_row(product=long_name)]), long_name)
    _apply_map(client, book, p.id)
    s = _book(_analyze(client, [export_row(product=long_name)]), long_name)["suggestion"]
    assert (s["basis"], s["product_id"]) == ("remembered", p.id)


def test_one_persons_products_are_remembered_separately(client, db):
    # One person (one participant code) owns two products: mapping the first one
    # must not make the second "remembered" onto the same product.
    p = _product(db, "Первый")
    book = _book(_analyze(client, [export_row(product="Аудио")]), "Аудио")
    _apply_map(client, book, p.id)
    s = _book(_analyze(client, [export_row(product="Кино", kr_id="2")]), "Кино")["suggestion"]
    assert s["basis"] != "remembered"
    assert s["product_id"] is None


def test_person_group_remembered_by_code_after_name_change(client, db):
    p = _product(db, "Доставка")
    book = _book(_analyze(client, [export_row(person="Тестов Т.", kr_owner="Тестов Т.")]), "Тестов Т.")
    _apply_map(client, book, p.id)
    s = _book(_analyze(client, [export_row(person="Тестова Т.", kr_owner="Тестова Т.")]),
              "Тестова Т.")["suggestion"]
    assert (s["basis"], s["product_id"]) == ("remembered", p.id)
