"""Server bridge test with a scripted fake Gemini Live session (no network, no API key)."""
import asyncio, os, sys, json
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["DEMO_NOW"] = "2026-12-05 11:00"
os.environ["GEMINI_API_KEY"] = "fake"

from fastapi.testclient import TestClient
from server import agent as agent_mod
from server.main import app
from server.state import STATE


class FakeSession:
    """Plays a scripted conversation: on text input, call a tool, then speak."""
    def __init__(self, script):
        self.script, self.q, self.tool_responses, self.sent = script, asyncio.Queue(), [], []

    async def send_realtime_input(self, **kw):
        self.sent.append(kw)
        if "text" in kw and not kw["text"].startswith("[UI]"):
            await self.q.put(kw["text"])

    async def send_tool_response(self, function_responses):
        self.tool_responses.append(function_responses)
        await self.q.put("__tool_done__")

    async def receive(self):
        item = await self.q.get()
        if item == "__tool_done__":
            yield NS(tool_call=None, go_away=None, server_content=NS(
                interrupted=False, input_transcription=None, output_transcription=NS(text="Haan, stock hai."),
                model_turn=NS(parts=[NS(inline_data=NS(data=b"\x01\x00" * 2400))]), turn_complete=True))
            return
        name, args = self.script[item]
        yield NS(tool_call=NS(function_calls=[NS(id="c1", name=name, args=args)]), go_away=None, server_content=None)


class FakeCM:
    def __init__(self, s): self.s = s
    async def __aenter__(self): return self.s
    async def __aexit__(self, *a): return False


def install(monkeypatch_target, script):
    fake = FakeSession(script)
    class C:
        def __init__(self): self.aio = NS(live=NS(connect=lambda model, config: FakeCM(fake)))
    monkeypatch_target.setattr(agent_mod.genai, "Client", C)
    return fake


import pytest

@pytest.fixture(autouse=True)
def _reset():
    STATE.reset()


def collect(ws, until, limit=30):
    events, audio = [], 0
    for _ in range(limit):
        m = ws.receive()
        if m.get("bytes") is not None:
            audio += len(m["bytes"]); continue
        ev = json.loads(m["text"]); events.append(ev)
        if ev["type"] == until: break
    return events, audio


def test_text_turn_with_tool_and_audio(monkeypatch):
    install(monkeypatch, {"1.5 ton AC stock?": ("check_stock", {"product": "1.5 ton ac"})})
    c = TestClient(app)
    with c.websocket_connect("/ws?mode=auto") as ws:
        assert json.loads(ws.receive_text())["type"] == "ready"
        ws.send_text(json.dumps({"type": "text", "text": "1.5 ton AC stock?"}))
        events, audio = collect(ws, "turn_complete")
    types_ = [e["type"] for e in events]
    assert "tool_call" in types_ and "tool_result" in types_ and "latency" in types_
    tr = next(e for e in events if e["type"] == "tool_result")
    assert tr["name"] == "check_stock" and "CN-AC15-5S" in tr["result"]
    assert audio == 4800 and STATE.latencies_ms and STATE.audio_out_s > 0


def test_button_confirm_executes_reservation(monkeypatch):
    args = dict(sku="CN-AC15-5S", qty=1, location_code="PUN-HIN", delivery_date="2026-12-05", delivery_slot="4 pm - 6 pm")
    install(monkeypatch, {"reserve": ("propose_reservation", args)})
    c = TestClient(app)
    with c.websocket_connect("/ws") as ws:
        ws.receive_text()
        ws.send_text(json.dumps({"type": "text", "text": "reserve"}))
        events, _ = collect(ws, "turn_complete")
        pa = next(e for e in events if e["type"] == "pending_action")
        assert STATE.reservations == []  # nothing happens before confirmation
        ws.send_text(json.dumps({"type": "ui_confirm", "id": pa["id"], "ok": True}))
        events2, _ = collect(ws, "action_done")
    assert STATE.reservations and STATE.tasks_completed == 1
    assert STATE.available("CN-AC15-5S", "PUN-HIN") == 1


def test_audio_chunk_forwarded_and_ptt(monkeypatch):
    fake = install(monkeypatch, {})
    c = TestClient(app)
    with c.websocket_connect("/ws?mode=ptt") as ws:
        ws.receive_text()
        ws.send_text(json.dumps({"type": "ptt", "state": "start"}))
        ws.send_bytes(b"\x10\x00" * 640)
        ws.send_text(json.dumps({"type": "ptt", "state": "end"}))
        ws.send_text(json.dumps({"type": "text", "text": "x"}))  # sync point (handled in order)
    kinds = [k for d in fake.sent for k in d]
    assert "activity_start" in kinds and "audio" in kinds and "activity_end" in kinds
    assert STATE.audio_in_s > 0


def test_dashboard_and_health():
    c = TestClient(app)
    d = c.get("/api/dashboard").json()
    assert d["lost_sales_total"] > 0 and d["top_missed"]
    assert c.get("/api/health").json()["ok"]
    assert c.get("/").status_code == 200 and c.get("/static/app.js").status_code == 200
