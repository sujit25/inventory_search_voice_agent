import asyncio, base64, json, os
from pathlib import Path

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .state import STATE
from .data import demo_now
from . import agent as agent_mod
from .api import router as backend_router

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="Retail voice assistant")
app.include_router(backend_router)


@app.get("/api/health")
def health():
    has_key = bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
                   or os.getenv("GOOGLE_GENAI_USE_VERTEXAI"))
    return dict(ok=True, model=agent_mod.MODEL, credentials_configured=has_key,
                demo_now=demo_now().isoformat(sep=" "),
                search_backend="gemini-enterprise" if os.getenv("GEMINI_ENTERPRISE_ENGINE_ID") else "local-bm25")


@app.get("/api/dashboard")
def dashboard():
    return STATE.dashboard()


@app.post("/api/reset")
def reset():
    STATE.reset()
    return dict(ok=True)


@app.websocket("/ws")
async def ws(websocket: WebSocket, mode: str = "auto"):
    await websocket.accept()
    mode = "ptt" if mode == "ptt" else "auto"
    send_lock = asyncio.Lock()

    async def emit(ev):
        async with send_lock:
            try:
                if isinstance(ev, (bytes, bytearray)):
                    await websocket.send_bytes(bytes(ev))
                else:
                    await websocket.send_text(json.dumps(ev, default=str))
            except Exception:
                pass

    try:
        sess = agent_mod.AgentSession(emit, mode)
        await sess.start()
    except Exception as e:
        await emit(dict(type="error", message=f"Could not start Gemini Live session: {type(e).__name__}: {e}"))
        await websocket.close()
        return

    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                await sess.send_audio(msg["bytes"])
                continue
            data = json.loads(msg.get("text") or "{}")
            t = data.get("type")
            if t == "ptt":
                await sess.activity(data.get("state") == "start")
            elif t == "text":
                await sess.send_text(data["text"])
            elif t == "image":
                await sess.send_image(base64.b64decode(data["data"]))
            elif t == "ui_confirm":
                await sess.ui_confirm(data["id"], bool(data.get("ok")))
    except WebSocketDisconnect:
        pass
    finally:
        await sess.close()


app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/inventory")
def inventory_page():
    return FileResponse(ROOT / "web" / "inventory.html")
