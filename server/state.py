"""In-memory store for reservations, transfers, tickets, lost sales and metrics."""
import threading, time, uuid, statistics
from . import db

COST_IN_PER_MIN = 0.005   # list price, USD per minute of audio in (verify on Google's pricing page)
COST_OUT_PER_MIN = 0.018  # list price, USD per minute of audio out


class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            db.reset()  # business data lives in the SQLite database
            self.pending = {}
            self.latencies_ms, self.tool_ms = [], []
            self.sessions = 0
            self.queries = 0
            self.audio_in_s = 0.0
            self.audio_out_s = 0.0
            self.tool_calls = 0
            self.tool_errors = 0
            self.tasks_completed = 0
            self.recent_questions = []

    def available(self, sku, loc):
        return db.available(sku, loc)

    reservations = property(lambda self: db.list_reservations())
    transfers = property(lambda self: db.list_transfers())
    tickets = property(lambda self: db.list_tickets())
    lost_sales = property(lambda self: [dict(l, seed=bool(l["seed"])) for l in db.list_lost_sales()])

    def new_id(self, prefix):
        return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"

    def add_latency(self, ms):
        with self.lock:
            self.latencies_ms.append(ms)

    def dashboard(self):
        with self.lock:
            lat = sorted(self.latencies_ms)
            def pct(p):
                return round(lat[min(len(lat) - 1, int(len(lat) * p))]) if lat else None
            by_sku = {}
            names = {p["sku"]: p["name"] for p in db.products()}
            for l in self.lost_sales:
                label = names.get(l["sku"], l["sku"])
                by_sku[label] = by_sku.get(label, 0) + l["qty"]
            top_missed = sorted(by_sku.items(), key=lambda x: -x[1])[:5]
            cost = self.audio_in_s / 60 * COST_IN_PER_MIN + self.audio_out_s / 60 * COST_OUT_PER_MIN
            return dict(
                sessions=self.sessions, queries=self.queries, tool_calls=self.tool_calls,
                tool_errors=self.tool_errors, tasks_completed=self.tasks_completed,
                latency_p50_ms=pct(0.5), latency_p95_ms=pct(0.95), latency_count=len(lat),
                lost_sales_total=sum(l["qty"] for l in self.lost_sales),
                lost_sales_live=[l for l in self.lost_sales if not l.get("seed")],
                top_missed=top_missed,
                open_tickets=self.tickets, reservations=self.reservations, transfers=self.transfers,
                recent_questions=self.recent_questions[-8:],
                audio_in_min=round(self.audio_in_s / 60, 2), audio_out_min=round(self.audio_out_s / 60, 2),
                est_audio_cost_usd=round(cost, 4),
                est_cost_per_task_usd=round(cost / self.tasks_completed, 4) if self.tasks_completed else None,
                pricing_note="Audio list prices only; excludes search, hosting and licences. Verify on Google's pricing page.",
            )


STATE = State()
