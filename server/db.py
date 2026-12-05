"""SQLite backend for products, stock and business records (reservations, transfers, tickets, lost sales).

SQLite needs no setup. DATABASE_PATH defaults to data/store.db (created and seeded on first use).
The same functions back both the agent tools and the REST API in api.py. To move to Cloud SQL or
Postgres later, replace this module; the callers only use the functions below.
"""
import json, os, sqlite3, threading, uuid
from pathlib import Path
from . import data

ROOT = Path(__file__).resolve().parent.parent
_lock = threading.RLock()
_conn = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS locations (code TEXT PRIMARY KEY, name TEXT, kind TEXT, area TEXT, city TEXT);
CREATE TABLE IF NOT EXISTS products (sku TEXT PRIMARY KEY, name TEXT, category TEXT, price REAL, mrp REAL,
    cost REAL, attrs TEXT);
CREATE TABLE IF NOT EXISTS stock (sku TEXT, location TEXT, on_hand INTEGER, reserved INTEGER DEFAULT 0,
    PRIMARY KEY (sku, location));
CREATE TABLE IF NOT EXISTS reservations (id TEXT PRIMARY KEY, sku TEXT, qty INTEGER, location TEXT,
    delivery_date TEXT, delivery_slot TEXT, customer TEXT, status TEXT DEFAULT 'active', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS transfers (id TEXT PRIMARY KEY, sku TEXT, qty INTEGER, from_location TEXT,
    to_location TEXT, status TEXT DEFAULT 'requested', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, category TEXT, description TEXT, sku TEXT,
    priority TEXT, status TEXT DEFAULT 'open', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS lost_sales (id TEXT PRIMARY KEY, sku TEXT, reason TEXT, qty INTEGER, note TEXT,
    seed INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""


def _path():
    return os.getenv("DATABASE_PATH", str(ROOT / "data" / "store.db"))


def conn():
    global _conn
    with _lock:
        if _conn is None:
            p = _path()
            if p != ":memory:":
                Path(p).parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(p, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
            if _conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
                seed()
        return _conn


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"


def seed():
    """Load the synthetic catalogue, stock and sample lost sales. Safe to call again via reset()."""
    c = _conn
    with _lock:
        for t in ("locations", "products", "stock", "reservations", "transfers", "tickets", "lost_sales"):
            c.execute(f"DELETE FROM {t}")
        for code, l in data.LOCATIONS.items():
            c.execute("INSERT INTO locations VALUES (?,?,?,?,?)",
                      (code, l["name"], l["kind"], l["area"], data.SAME_CITY[code]))
        base = ("sku", "name", "category", "price", "mrp", "cost")
        for p in data.PRODUCTS:
            attrs = {k: v for k, v in p.items() if k not in base}
            c.execute("INSERT INTO products VALUES (?,?,?,?,?,?,?)",
                      (*[p[k] for k in base], json.dumps(attrs)))
        for sku, locs in data.STOCK.items():
            for loc, n in locs.items():
                c.execute("INSERT INTO stock (sku, location, on_hand) VALUES (?,?,?)", (sku, loc, n))
        for i, (s, r, q) in enumerate(data.SEED_LOST_SALES):
            c.execute("INSERT INTO lost_sales (id, sku, reason, qty, note, seed) VALUES (?,?,?,?,?,1)",
                      (f"LS-S{i}", s, r, q, "sample history"))
        c.commit()


def reset():
    conn()
    seed()


# ---------------------------------------------------------------- catalogue and stock

def _product(row):
    d = dict(row)
    d.update(json.loads(d.pop("attrs") or "{}"))
    return d


def products():
    """All products including internal cost. Never return cost to the model or the API."""
    return [_product(r) for r in conn().execute("SELECT * FROM products ORDER BY sku")]


def product(sku):
    r = conn().execute("SELECT * FROM products WHERE sku=?", (sku,)).fetchone()
    return _product(r) if r else None


def locations():
    return {r["code"]: dict(r) for r in conn().execute("SELECT * FROM locations")}


def available(sku, loc):
    r = conn().execute("SELECT on_hand - reserved AS a FROM stock WHERE sku=? AND location=?", (sku, loc)).fetchone()
    return r["a"] if r else 0


def stock_by_location(sku):
    return {r["location"]: r["a"] for r in conn().execute(
        "SELECT location, on_hand - reserved AS a FROM stock WHERE sku=?", (sku,))}


def _hold(c, sku, loc, qty):
    cur = c.execute("UPDATE stock SET reserved = reserved + ? WHERE sku=? AND location=? AND on_hand - reserved >= ?",
                    (qty, sku, loc, qty))
    return cur.rowcount == 1


# ---------------------------------------------------------------- business records

def create_reservation(sku, qty, location, date, slot, customer=""):
    with _lock:
        c = conn()
        if not _hold(c, sku, location, qty):
            c.rollback()
            return None
        rid = new_id("RSV")
        c.execute("INSERT INTO reservations (id, sku, qty, location, delivery_date, delivery_slot, customer) VALUES (?,?,?,?,?,?,?)",
                  (rid, sku, qty, location, date, slot, customer))
        c.commit()
        return rid


def create_transfer(sku, qty, frm, to):
    with _lock:
        c = conn()
        if not _hold(c, sku, frm, qty):
            c.rollback()
            return None
        tid = new_id("TRF")
        c.execute("INSERT INTO transfers (id, sku, qty, from_location, to_location) VALUES (?,?,?,?,?)",
                  (tid, sku, qty, frm, to))
        c.commit()
        return tid


def create_ticket(category, description, sku="", priority="normal"):
    with _lock:
        tid = new_id("TKT")
        conn().execute("INSERT INTO tickets (id, category, description, sku, priority) VALUES (?,?,?,?,?)",
                       (tid, category, description, sku, priority))
        conn().commit()
        return tid


def add_lost_sale(sku, reason, qty=1, note=""):
    with _lock:
        lid = new_id("LS")
        conn().execute("INSERT INTO lost_sales (id, sku, reason, qty, note) VALUES (?,?,?,?,?)",
                       (lid, sku, reason, qty, note))
        conn().commit()
        return lid


def _rows(table):
    return [dict(r) for r in conn().execute(f"SELECT * FROM {table} ORDER BY created_at, id")]


def list_reservations(): return _rows("reservations")
def list_transfers(): return _rows("transfers")
def list_tickets(): return _rows("tickets")
def list_lost_sales(): return _rows("lost_sales")


# ---------------------------------------------------------------- inventory management

def inventory():
    """Every product with on-hand, reserved and available per location (for the manager page)."""
    c = conn()
    rows = c.execute("SELECT sku, location, on_hand, reserved FROM stock").fetchall()
    by = {}
    for r in rows:
        by.setdefault(r["sku"], {})[r["location"]] = dict(on_hand=r["on_hand"], reserved=r["reserved"],
                                                          available=r["on_hand"] - r["reserved"])
    out = []
    for p in products():
        p.pop("cost", None)
        p["stock"] = by.get(p["sku"], {})
        out.append(p)
    return out


def set_stock(sku, location, on_hand):
    """Set on-hand units. Returns None if below units already reserved, else the new row."""
    with _lock:
        c = conn()
        r = c.execute("SELECT reserved FROM stock WHERE sku=? AND location=?", (sku, location)).fetchone()
        if r and on_hand < r["reserved"]:
            return None
        if r:
            c.execute("UPDATE stock SET on_hand=? WHERE sku=? AND location=?", (on_hand, sku, location))
        else:
            c.execute("INSERT INTO stock (sku, location, on_hand) VALUES (?,?,?)", (sku, location, on_hand))
        c.commit()
        return dict(sku=sku, location=location, on_hand=on_hand, available=on_hand - (r["reserved"] if r else 0))


def add_product(sku, name, category, price, mrp, cost=0, attrs=None):
    with _lock:
        if product(sku):
            return False
        conn().execute("INSERT INTO products VALUES (?,?,?,?,?,?,?)",
                       (sku, name, category, price, mrp, cost, json.dumps(attrs or {})))
        conn().commit()
        return True
