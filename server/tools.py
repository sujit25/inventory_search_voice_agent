"""Agent tools. All numbers (stock, EMI, totals) are computed here in code, never by the model.

Write actions are two-step: propose_* creates a pending action with a read-back summary, and
confirm_action executes it only after the associate has confirmed (spoken yes or the on-screen button).
"""
import asyncio, re, time
from datetime import timedelta
from .data import AREA_TO_STORE, SAME_CITY, SYNONYMS, DELIVERY_SLOTS, SAME_DAY_CUTOFF, demo_now
from . import db
from .state import STATE
from .search import search_knowledge



class _Products:
    def __iter__(self): return iter(db.products())

class _BySku:
    def get(self, sku, default=None): return db.product(sku) or default
    def __getitem__(self, sku):
        p = db.product(sku)
        if p is None: raise KeyError(sku)
        return p
    def __contains__(self, sku): return db.product(sku) is not None

class _Locations:
    def __iter__(self): return iter(db.locations())
    def __getitem__(self, k): return db.locations()[k]
    def __contains__(self, k): return k in db.locations()

PRODUCTS, BY_SKU, LOCATIONS = _Products(), _BySku(), _Locations()
PUBLIC_FIELDS = ("sku", "name", "category", "price", "mrp")  # never cost or margin

# ---------------------------------------------------------------- helpers

def _tokens(s):
    return re.findall(r"[a-z0-9.]+", s.lower().replace("-", " "))


def _match_products(query):
    q = [t.strip(".") for t in _tokens(query) if t.strip(".")]
    if not q:
        return []
    scored = []
    for p in PRODUCTS:
        hay = set(_tokens(p["name"])) | set(SYNONYMS.get(p["category"], [])) | set(_tokens(p["sku"]))
        for key in ("capacity", "size", "litres", "kg", "stars"):
            if key in p:
                hay.add(str(p[key]).rstrip("0").rstrip(".") if "." in str(p[key]) else str(p[key]))
        hit = sum(1 for t in q if t in hay)
        useful = [t for t in q if t not in ("ton", "inch", "star", "kg", "l", "litre", "litres")]
        if useful and all(t in hay for t in useful):
            scored.append((hit / len(q), p))
    scored.sort(key=lambda x: -x[0])
    return [p for _, p in scored]


def _loc_view(sku):
    return {loc: STATE.available(sku, loc) for loc in db.locations()}


def _fmt_money(n):
    return f"Rs {n:,.0f}"


def _store_for_area(area):
    if not area:
        return None
    a = area.lower()
    for k, v in AREA_TO_STORE.items():
        if k in a:
            return v
    if a in LOCATIONS:
        return a
    return None


# ---------------------------------------------------------------- read tools

def search_knowledge_tool(ctx, query, source_type=None):
    r = search_knowledge(query, demo_now().date(), source_type)
    ctx.add_sources(r["results"])
    return r


def check_stock(ctx, product, location=None):
    items = _match_products(product)[:4]
    if not items:
        return dict(found=False, message="No matching product in the catalogue.")
    out = []
    for p in items:
        v = _loc_view(p["sku"])
        out.append(dict({k: p[k] for k in PUBLIC_FIELDS}, available_by_location={
            LOCATIONS[l]["name"]: n for l, n in v.items()}, location_codes=v))
    return dict(found=True, products=out)


def find_substitutes(ctx, sku, area=None):
    p = BY_SKU.get(sku)
    if not p:
        return dict(error="Unknown SKU")
    home = _store_for_area(area)
    cands = []
    for q in PRODUCTS:
        if q["sku"] == sku or q["category"] != p["category"]:
            continue
        v = _loc_view(q["sku"])
        if sum(v.values()) <= 0:
            continue
        gap = abs(q["price"] - p["price"]) / p["price"]
        diffs = []
        for key, label in (("capacity", "tonnage"), ("stars", "star rating"), ("size", "screen inches"),
                           ("litres", "litres"), ("kg", "kg")):
            if key in p and p[key] != q[key]:
                diffs.append(f"{label}: {q[key]} instead of {p[key]}")
        diffs.append(f"price {_fmt_money(q['price'])} ({'+' if q['price'] >= p['price'] else '-'}"
                     f"{_fmt_money(abs(q['price'] - p['price']))} vs requested)")
        cands.append((gap + (0 if (home and v.get(home, 0) > 0) else 0.15), dict(
            sku=q["sku"], name=q["name"], price=q["price"], differences=diffs,
            in_stock_at_home_store=bool(home and v.get(home, 0) > 0),
            available_by_location={LOCATIONS[l]["name"]: n for l, n in v.items()})))
    cands.sort(key=lambda x: x[0])
    return dict(requested=p["name"], substitutes=[c for _, c in cands[:3]])


def check_delivery(ctx, sku, area, qty=1):
    p = BY_SKU.get(sku)
    home = _store_for_area(area)
    if not p or not home:
        return dict(error="Need a valid sku and a served area: Kothrud, Hinjewadi or Nashik.")
    now = demo_now()
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    v = _loc_view(sku)
    opts = []
    if v[home] >= qty:
        if now.time() < SAME_DAY_CUTOFF:
            opts.append(dict(source=LOCATIONS[home]["name"], source_code=home, requires_transfer=False,
                             earliest=str(today), slots=DELIVERY_SLOTS[1:], note="Same-day if booked before 2 pm"))
        opts.append(dict(source=LOCATIONS[home]["name"], source_code=home, requires_transfer=False,
                         earliest=str(tomorrow), slots=DELIVERY_SLOTS))
    else:
        for loc, n in v.items():
            if loc == home or n < qty:
                continue
            same_city = SAME_CITY[loc] == SAME_CITY[home]
            days = 1 if same_city else 2
            opts.append(dict(source=LOCATIONS[loc]["name"], source_code=loc, requires_transfer=True,
                             earliest=str(now.date() + timedelta(days=days + (0 if same_city else 0))),
                             slots=DELIVERY_SLOTS[:3],
                             note=f"Needs stock moved to {LOCATIONS[home]['name']}; about {days} working day(s)"))
    opts.sort(key=lambda o: o["earliest"])
    return dict(product=p["name"], area=area, now=now.strftime("%Y-%m-%d %H:%M"), qty=qty,
                options=opts[:3], policy="Same-day delivery needs booking before 2 pm.")


def calculate_emi(ctx, principal, months, annual_rate_percent, processing_fee=0):
    principal, months = float(principal), int(months)
    r = float(annual_rate_percent) / 1200
    emi = principal / months if r == 0 else principal * r * (1 + r) ** months / ((1 + r) ** months - 1)
    total = emi * months
    return dict(monthly_emi=round(emi), total_payable=round(total + processing_fee),
                total_interest=round(total - principal), processing_fee=processing_fee,
                months=months, annual_rate_percent=annual_rate_percent)


def calculate_quote(ctx, sku, qty=1, discounts=None):
    p = BY_SKU.get(sku)
    if not p:
        return dict(error="Unknown SKU")
    discounts = discounts or []
    gross = p["price"] * qty
    total_disc = sum(max(0, float(d.get("amount", 0))) for d in discounts)
    return dict(product=p["name"], qty=qty, unit_price=p["price"], gross=gross,
                discounts=discounts, total_discount=total_disc, net_payable=max(0, gross - total_disc))


# ---------------------------------------------------------------- write tools (two-step)

def _pending(ctx, kind, params, summary):
    with STATE.lock:
        aid = STATE.new_id("ACT")
        STATE.pending[aid] = dict(id=aid, kind=kind, params=params, summary=summary,
                                  created=time.time(), status="pending")
    ctx.emit_nowait(dict(type="pending_action", id=aid, kind=kind, summary=summary))
    return dict(action_id=aid, status="pending_confirmation", read_back=summary,
                instruction="Read this summary aloud, then ask the associate to confirm. Do NOT call "
                            "confirm_action until they say yes.")


def propose_reservation(ctx, sku, qty, location_code, delivery_date, delivery_slot, customer_name=""):
    p = BY_SKU.get(sku)
    if not p or location_code not in LOCATIONS:
        return dict(error="Unknown sku or location")
    if STATE.available(sku, location_code) < qty:
        return dict(error=f"Only {STATE.available(sku, location_code)} available at {LOCATIONS[location_code]['name']}")
    s = (f"Reserve {qty} x {p['name']} at {LOCATIONS[location_code]['name']}, {_fmt_money(p['price'])} each, "
         f"delivery {delivery_date}, {delivery_slot}" + (f", for {customer_name}" if customer_name else ""))
    return _pending(ctx, "reservation", dict(sku=sku, qty=qty, location=location_code,
                                            date=delivery_date, slot=delivery_slot, customer=customer_name), s)


def propose_transfer(ctx, sku, qty, from_location, to_store):
    p = BY_SKU.get(sku)
    if not p or from_location not in LOCATIONS or to_store not in LOCATIONS:
        return dict(error="Unknown sku or location")
    if STATE.available(sku, from_location) < qty:
        return dict(error=f"Only {STATE.available(sku, from_location)} available at {LOCATIONS[from_location]['name']}")
    s = f"Transfer {qty} x {p['name']} from {LOCATIONS[from_location]['name']} to {LOCATIONS[to_store]['name']}"
    return _pending(ctx, "transfer", dict(sku=sku, qty=qty, frm=from_location, to=to_store), s)


def propose_ticket(ctx, category, description, sku="", priority="normal"):
    s = f"Raise a {priority} {category} ticket: {description}" + (f" (product {BY_SKU[sku]['name']})" if sku in BY_SKU else "")
    return _pending(ctx, "ticket", dict(category=category, description=description, sku=sku, priority=priority), s)


def log_lost_sale(ctx, description, reason, sku="", qty=1):
    """Low-risk, no confirmation needed: records demand the store could not meet."""
    lid = db.add_lost_sale(sku or description, reason, qty, description)
    ctx.emit_nowait(dict(type="action_done", kind="lost_sale", summary=f"Lost sale logged: {description} ({reason})", id=lid))
    return dict(logged=True, id=lid)


def _execute(a):
    k, p = a["kind"], a["params"]
    with STATE.lock:
        if k == "reservation":
            rid = db.create_reservation(p["sku"], p["qty"], p["location"], p["date"], p["slot"], p["customer"])
            return dict(done=True, reference=rid) if rid else dict(error="Stock changed; no longer available")
        if k == "transfer":
            tid = db.create_transfer(p["sku"], p["qty"], p["frm"], p["to"])
            return dict(done=True, reference=tid) if tid else dict(error="Stock changed; no longer available")
        if k == "ticket":
            return dict(done=True, reference=db.create_ticket(p["category"], p["description"], p["sku"], p["priority"]))
    return dict(error="Unknown action kind")


YES = ["haan", "han", "haa", "ha", "ho", "hoy", "yes", "yeah", "yep", "ok", "okay", "theek", "thik", "sahi", "kar do",
       "karo", "book", "confirm", "go ahead", "होय", "हो", "हाँ", "हां", "ठीक", "बरोबर", "करा", "कर दो", "सही"]
NO = ["nahi", "nahin", "nako", "no", "cancel", "ruko", "wait", "mat", "stop", "नहीं", "नको", "रुको", "थांब", "रद्द"]


def _has(text, tokens):
    t = text.lower()
    for w in tokens:
        if w.isascii():
            if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t):
                return True
        elif w in t:
            return True
    return False


def is_affirmative(text):
    return _has(text, YES) and not _has(text, NO)


async def confirm_action(ctx, action_id):
    a = STATE.pending.get(action_id)
    if not a or a["status"] != "pending":
        return dict(error="No such pending action")
    # Safety gate: wait briefly for the user's transcribed reply, require an affirmative after the proposal.
    ok = False
    for _ in range(8):
        if is_affirmative(ctx.user_text_since(a["created"])):
            ok = True
            break
        await asyncio.sleep(0.25)
    if not ok:
        return dict(status="not_confirmed",
                    message="The associate has not clearly confirmed. Ask again; do not execute.")
    return execute_pending(ctx, action_id, via="voice")


def execute_pending(ctx, action_id, via):
    with STATE.lock:
        a = STATE.pending.get(action_id)
        if not a or a["status"] != "pending":
            return dict(error="No such pending action")
        res = _execute(a)
        if res.get("done"):
            a["status"] = "done"
            STATE.tasks_completed += 1
    if res.get("done"):
        ctx.emit_nowait(dict(type="action_done", kind=a["kind"], id=action_id,
                             summary=f"{a['summary']} - ref {res['reference']} (confirmed by {via})"))
    return res


def cancel_action(ctx, action_id):
    with STATE.lock:
        a = STATE.pending.get(action_id)
        if a and a["status"] == "pending":
            a["status"] = "cancelled"
    ctx.emit_nowait(dict(type="action_cancelled", id=action_id))
    return dict(cancelled=True)


# ---------------------------------------------------------------- declarations for Gemini

def _obj(props, required):
    return dict(type="OBJECT", properties=props, required=required)

S = lambda d: dict(type="STRING", description=d)
N = lambda d: dict(type="NUMBER", description=d)
I = lambda d: dict(type="INTEGER", description=d)

DECLARATIONS = [
    dict(name="search_knowledge", description="Search offer circulars, return/delivery/warranty policies, product manuals, past service tickets and staff chats. ALWAYS use before quoting any offer, policy or fix. Write the query in English. Results carry source title, date and status.",
         parameters=_obj(dict(query=S("English search query"), source_type=dict(type="STRING", enum=["offers", "policy", "manuals", "tickets", "chats"], description="Optional filter")), ["query"])),
    dict(name="check_stock", description="Check price and live stock for a product at all stores and the warehouse. Product in English, e.g. '1.5 ton AC' or '55 inch tv'.",
         parameters=_obj(dict(product=S("Product description in English")), ["product"])),
    dict(name="find_substitutes", description="Suggest the closest in-stock alternatives when the requested product is unavailable, with differences.",
         parameters=_obj(dict(sku=S("SKU of the requested product"), area=S("Customer area: Kothrud, Hinjewadi or Nashik")), ["sku"])),
    dict(name="check_delivery", description="Delivery options and slots for a product to an area, including transfers from other locations.",
         parameters=_obj(dict(sku=S("SKU"), area=S("Kothrud, Hinjewadi or Nashik"), qty=I("Quantity, default 1")), ["sku", "area"])),
    dict(name="calculate_emi", description="Exact EMI calculation. Use instead of mental arithmetic.",
         parameters=_obj(dict(principal=N("Amount financed in rupees"), months=I("Tenure in months"), annual_rate_percent=N("Annual interest rate percent, 0 for no-cost EMI"), processing_fee=N("Processing fee in rupees")), ["principal", "months", "annual_rate_percent"])),
    dict(name="calculate_quote", description="Exact payable amount after discounts. Use instead of mental arithmetic.",
         parameters=_obj(dict(sku=S("SKU"), qty=I("Quantity"), discounts=dict(type="ARRAY", description="Discounts taken from the current circular", items=_obj(dict(label=S("Offer name"), amount=N("Rupees off")), ["label", "amount"]))), ["sku"])),
    dict(name="propose_reservation", description="Prepare a stock reservation. Creates a PENDING action and returns a read-back. Must be confirmed with confirm_action after the associate says yes.",
         parameters=_obj(dict(sku=S("SKU"), qty=I("Quantity"), location_code=S("PUN-KOT, PUN-HIN, NSK-CRD or WH-PUN"), delivery_date=S("YYYY-MM-DD"), delivery_slot=S("e.g. 4 pm - 6 pm"), customer_name=S("Optional")), ["sku", "qty", "location_code", "delivery_date", "delivery_slot"])),
    dict(name="propose_transfer", description="Prepare an inter-store stock transfer (PENDING until confirmed).",
         parameters=_obj(dict(sku=S("SKU"), qty=I("Quantity"), from_location=S("Source location code"), to_store=S("Destination store code")), ["sku", "qty", "from_location", "to_store"])),
    dict(name="propose_ticket", description="Prepare a service or billing ticket (PENDING until confirmed). Use after suggesting at most one troubleshooting check.",
         parameters=_obj(dict(category=dict(type="STRING", enum=["product_fault", "delivery", "billing", "other"]), description=S("What is wrong, one or two sentences"), sku=S("Optional SKU"), priority=dict(type="STRING", enum=["normal", "high"])), ["category", "description"])),
    dict(name="confirm_action", description="Execute a pending action. Call ONLY after the associate has clearly said yes to your read-back.",
         parameters=_obj(dict(action_id=S("ID returned by a propose_ tool")), ["action_id"])),
    dict(name="cancel_action", description="Cancel a pending action if the associate says no or changes their mind.",
         parameters=_obj(dict(action_id=S("ID returned by a propose_ tool")), ["action_id"])),
    dict(name="log_lost_sale", description="Record that a customer wanted something the store could not provide, so the manager sees the demand. No confirmation needed.",
         parameters=_obj(dict(description=S("What the customer wanted, in English"), reason=dict(type="STRING", enum=["out_of_stock", "no_model", "price", "offer_mismatch", "delivery_time", "other"]), sku=S("SKU if known"), qty=I("Quantity")), ["description", "reason"])),
]

REGISTRY = dict(
    search_knowledge=search_knowledge_tool, check_stock=check_stock, find_substitutes=find_substitutes,
    check_delivery=check_delivery, calculate_emi=calculate_emi, calculate_quote=calculate_quote,
    propose_reservation=propose_reservation, propose_transfer=propose_transfer, propose_ticket=propose_ticket,
    confirm_action=confirm_action, cancel_action=cancel_action, log_lost_sale=log_lost_sale,
)


async def dispatch(ctx, name, args):
    """Run a tool, returning (result_dict, elapsed_ms). Errors are returned to the model, never raised."""
    t0 = time.perf_counter()
    fn = REGISTRY.get(name)
    with STATE.lock:
        STATE.tool_calls += 1
    try:
        if fn is None:
            raise ValueError(f"unknown tool {name}")
        res = fn(ctx, **(args or {}))
        if asyncio.iscoroutine(res):
            res = await res
    except Exception as e:
        with STATE.lock:
            STATE.tool_errors += 1
        res = dict(error=f"{type(e).__name__}: {e}")
    return res, round((time.perf_counter() - t0) * 1000)
