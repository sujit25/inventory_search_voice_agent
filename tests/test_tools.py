import asyncio, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DEMO_NOW"] = "2026-12-05 11:00"

from server import tools
from server.state import STATE
from server.tools import dispatch, is_affirmative


class Ctx:
    def __init__(self, text=""):
        self.text, self.events, self.sources = text, [], []
    def add_sources(self, s): self.sources += s
    def emit_nowait(self, e): self.events.append(e)
    def user_text_since(self, ts): return self.text


def run(name, args, ctx=None):
    return asyncio.run(dispatch(ctx or Ctx(), name, args))[0]


def setup_function(_):
    STATE.reset()


def test_stock_ac_15():
    r = run("check_stock", {"product": "1.5 ton ac"})
    skus = {p["sku"] for p in r["products"]}
    assert "CN-AC15-5S" in skus and "CN-AC15-3S" in skus and "CN-AC10-3S" not in skus
    p = next(p for p in r["products"] if p["sku"] == "CN-AC15-5S")
    assert p["location_codes"]["PUN-KOT"] == 0 and p["location_codes"]["PUN-HIN"] == 2


def test_stock_tv_and_unknown():
    assert run("check_stock", {"product": "55 inch tv"})["products"][0]["sku"] == "VZ-TV55-4K"
    assert run("check_stock", {"product": "microwave oven"})["found"] is False


def test_no_cost_or_margin_leak():
    blob = str(run("check_stock", {"product": "ac"})) + str(run("find_substitutes", {"sku": "CN-AC15-5S"}))
    assert "cost" not in blob.lower().replace("no-cost", "") and "margin" not in blob.lower()


def test_substitutes():
    r = run("find_substitutes", {"sku": "CN-AC15-5S", "area": "Kothrud"})
    assert r["substitutes"] and all("price" in s for s in r["substitutes"])


def test_delivery_same_day_before_cutoff():
    r = run("check_delivery", {"sku": "CN-AC15-5S", "area": "Hinjewadi", "qty": 1})
    assert r["options"][0]["earliest"] == "2026-12-05" and not r["options"][0]["requires_transfer"]


def test_delivery_requires_transfer():
    r = run("check_delivery", {"sku": "CN-AC15-5S", "area": "Kothrud", "qty": 1})
    assert r["options"][0]["requires_transfer"] and r["options"][0]["earliest"] == "2026-12-06"


def test_delivery_after_cutoff_is_next_day(monkeypatch=None):
    os.environ["DEMO_NOW"] = "2026-12-05 15:00"
    try:
        r = run("check_delivery", {"sku": "CN-AC15-5S", "area": "Hinjewadi"})
        assert r["options"][0]["earliest"] == "2026-12-06"
    finally:
        os.environ["DEMO_NOW"] = "2026-12-05 11:00"


def test_emi_math():
    r = run("calculate_emi", {"principal": 100000, "months": 24, "annual_rate_percent": 12})
    assert r["monthly_emi"] == 4707
    z = run("calculate_emi", {"principal": 36000, "months": 6, "annual_rate_percent": 0})
    assert z["monthly_emi"] == 6000 and z["total_interest"] == 0


def test_quote():
    r = run("calculate_quote", {"sku": "CN-AC15-5S", "qty": 1, "discounts": [
        {"label": "Exchange", "amount": 5000}, {"label": "Bank", "amount": 3000}]})
    assert r["net_payable"] == 30990


def test_search_prefers_current_and_flags_conflict():
    r = run("search_knowledge", {"query": "AC exchange bonus"})
    statuses = {x["source_id"]: x["status"] for x in r["results"]}
    assert statuses.get("CIR-2026-12-01") == "current"
    assert statuses.get("CIR-2026-11-01") in ("superseded", "expired")
    assert r["conflict_warning"]
    assert "5,000" in next(x for x in r["results"] if x["source_id"] == "CIR-2026-12-01")["text"]


def test_search_tickets_and_manuals():
    r = run("search_knowledge", {"query": "tv not turning on red light blinks", "source_type": "manuals"})
    assert r["results"][0]["source_id"] == "MAN-TV-01"
    t = run("search_knowledge", {"query": "55 inch TV no power", "source_type": "tickets"})
    assert any("T-1021" in x["section"] for x in t["results"])


def test_reservation_needs_confirmation():
    ctx = Ctx(text="")  # no spoken yes
    r = run("propose_reservation", {"sku": "CN-AC15-5S", "qty": 1, "location_code": "PUN-HIN",
                                    "delivery_date": "2026-12-05", "delivery_slot": "4 pm - 6 pm"}, ctx)
    assert r["status"] == "pending_confirmation"
    t0 = time.time()
    c = run("confirm_action", {"action_id": r["action_id"]}, ctx)
    assert c["status"] == "not_confirmed" and time.time() - t0 < 4
    assert STATE.available("CN-AC15-5S", "PUN-HIN") == 2  # nothing executed


def test_reservation_confirmed_by_voice():
    ctx = Ctx(text="haan kar do")
    r = run("propose_reservation", {"sku": "CN-AC15-5S", "qty": 1, "location_code": "PUN-HIN",
                                    "delivery_date": "2026-12-05", "delivery_slot": "4 pm - 6 pm"}, ctx)
    c = run("confirm_action", {"action_id": r["action_id"]}, ctx)
    assert c.get("done") and STATE.available("CN-AC15-5S", "PUN-HIN") == 1
    assert STATE.tasks_completed == 1 and STATE.reservations


def test_no_overbooking():
    ctx = Ctx(text="yes")
    args = {"sku": "CN-AC15-5S", "qty": 2, "location_code": "PUN-HIN", "delivery_date": "2026-12-05", "delivery_slot": "x"}
    a = run("propose_reservation", args, ctx)
    b = run("propose_reservation", args, ctx)
    assert run("confirm_action", {"action_id": a["action_id"]}, ctx).get("done")
    assert "error" in run("confirm_action", {"action_id": b["action_id"]}, ctx)
    assert "error" in run("propose_reservation", {**args, "qty": 3}, ctx)


def test_ticket_transfer_lost_sale():
    ctx = Ctx(text="ho")
    t = run("propose_ticket", {"category": "product_fault", "description": "TV no power, red LED x3", "sku": "VZ-TV55-4K"}, ctx)
    assert run("confirm_action", {"action_id": t["action_id"]}, ctx).get("done") and STATE.tickets
    x = run("propose_transfer", {"sku": "CN-AC15-5S", "qty": 1, "from_location": "WH-PUN", "to_store": "PUN-KOT"}, ctx)
    assert run("confirm_action", {"action_id": x["action_id"]}, ctx).get("done") and STATE.transfers
    before = STATE.dashboard()["lost_sales_total"]
    run("log_lost_sale", {"description": "1.0 ton 5 star AC", "reason": "no_model"}, ctx)
    assert STATE.dashboard()["lost_sales_total"] == before + 1


def test_cancel():
    ctx = Ctx(text="yes")
    r = run("propose_ticket", {"category": "other", "description": "x"}, ctx)
    run("cancel_action", {"action_id": r["action_id"]}, ctx)
    assert "error" in run("confirm_action", {"action_id": r["action_id"]}, ctx)


def test_affirmation_detection():
    for yes in ["haan kar do", "Yes", "ठीक है", "हो, करा", "ok book it", "हाँ"]:
        assert is_affirmative(yes), yes
    for no in ["nahi ruko", "no cancel", "", "hello", "nako", "okay wait", "know"]:
        assert not is_affirmative(no), no


def test_tool_errors_do_not_raise():
    assert "error" in run("check_delivery", {"sku": "NOPE", "area": "Kothrud"})
    assert "error" in run("not_a_tool", {})
    assert "error" in run("check_stock", {"wrong_arg": 1})
