import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient
from server.main import app
from server.state import STATE

c = TestClient(app)


def setup_function(_):
    STATE.reset()


def test_catalogue_hides_cost():
    ps = c.get("/api/v1/products").json()
    assert len(ps) == 13 and all("cost" not in p for p in ps)
    assert c.get("/api/v1/products/CN-AC15-5S").json()["price"] == 38990
    assert c.get("/api/v1/products/NOPE").status_code == 404


def test_stock_reserve_and_oversell():
    assert c.get("/api/v1/stock/CN-AC15-5S").json()["available"]["PUN-HIN"] == 2
    body = dict(sku="CN-AC15-5S", qty=2, location="PUN-HIN", delivery_date="2026-12-05", delivery_slot="4 pm - 6 pm")
    assert c.post("/api/v1/reservations", json=body).status_code == 201
    assert c.get("/api/v1/stock/CN-AC15-5S").json()["available"]["PUN-HIN"] == 0
    assert c.post("/api/v1/reservations", json=body).status_code == 409   # cannot oversell
    assert len(c.get("/api/v1/reservations").json()) == 1


def test_ticket_transfer_lost_sale():
    assert c.post("/api/v1/tickets", json=dict(category="repair", description="TV red light")).status_code == 201
    assert c.post("/api/v1/transfers", json=dict(sku="CN-AC15-5S", qty=1, from_location="WH-PUN", to_location="PUN-KOT")).status_code == 201
    assert c.post("/api/v1/lost-sales", json=dict(sku="X", reason="no_model")).status_code == 201
    assert len(c.get("/api/v1/tickets").json()) == 1


def test_api_key_when_configured(monkeypatch):
    monkeypatch.setenv("BACKEND_API_KEY", "k")
    assert c.get("/api/v1/products").status_code == 401
    assert c.get("/api/v1/products", headers={"X-API-Key": "k"}).status_code == 200


def test_data_persists_in_db_not_memory():
    from server import db
    c.post("/api/v1/tickets", json=dict(category="repair", description="x"))
    assert db.conn().execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 1


def test_inventory_update_then_voice_tool_sees_it():
    import asyncio
    from server.tools import dispatch
    class Ctx:
        def add_sources(self, s): pass
        def emit_nowait(self, e): pass
        def user_text_since(self, t): return ""
    assert c.put("/api/v1/stock/CN-AC15-5S/PUN-KOT", json=dict(on_hand=4)).status_code == 200
    r = asyncio.run(dispatch(Ctx(), "check_stock", {"product": "1.5 ton 5 star ac"}))[0]
    p = next(x for x in r["products"] if x["sku"] == "CN-AC15-5S")
    assert p["location_codes"]["PUN-KOT"] == 4


def test_cannot_drop_below_reserved_and_new_product():
    body = dict(sku="CN-AC15-5S", qty=2, location="PUN-HIN", delivery_date="d", delivery_slot="s")
    c.post("/api/v1/reservations", json=body)
    assert c.put("/api/v1/stock/CN-AC15-5S/PUN-HIN", json=dict(on_hand=1)).status_code == 409
    n = dict(sku="cn-ac10-5s", name="CoolNest 1.0 Ton 5-Star Inverter Split AC", category="ac", price=34990, mrp=47990,
             attrs=dict(capacity=1.0, stars=5))
    assert c.post("/api/v1/products", json=n).status_code == 201
    assert c.post("/api/v1/products", json=n).status_code == 409
    assert c.put("/api/v1/stock/CN-AC10-5S/PUN-KOT", json=dict(on_hand=3)).status_code == 200
    assert c.get("/inventory").status_code == 200
