"""Bridge between one browser client and one Gemini Live API session."""
import asyncio, os, struct, time, math
from typing import Awaitable, Callable, Optional

from google import genai
from google.genai import types

from .prompt import SYSTEM_PROMPT
from .state import STATE
from .tools import DECLARATIONS, dispatch, execute_pending, cancel_action

MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-3.8-live")
VOICE = os.getenv("GEMINI_VOICE", "Kore")
VOICE_RMS = 600  # int16 RMS above this counts as speech for latency measurement

Emit = Callable[[object], Awaitable[None]]


def build_config(mode: str = "auto") -> dict:
    cfg = {
        "response_modalities": ["AUDIO"],
        "system_instruction": SYSTEM_PROMPT,
        "tools": [{"function_declarations": DECLARATIONS}],
        "speech_config": {"voice_config": {"prebuilt_voice_config": {"voice_name": VOICE}}},
        "input_audio_transcription": {},
        "output_audio_transcription": {},
    }
    if mode == "ptt":
        cfg["realtime_input_config"] = {"automatic_activity_detection": {"disabled": True}}
    else:
        cfg["realtime_input_config"] = {"automatic_activity_detection": {
            "disabled": False,
            # lower start sensitivity and slower end detection help in noisy stores
            "start_of_speech_sensitivity": types.StartSensitivity.START_SENSITIVITY_LOW,
            "end_of_speech_sensitivity": types.EndSensitivity.END_SENSITIVITY_LOW,
            "prefix_padding_ms": int(os.getenv("VAD_PREFIX_MS", "40")),
            "silence_duration_ms": int(os.getenv("VAD_SILENCE_MS", "600")),
        }}
    return cfg


def _rms(pcm: bytes) -> float:
    n = len(pcm) // 2
    if n == 0:
        return 0.0
    s = struct.unpack(f"<{n}h", pcm[: n * 2])
    return math.sqrt(sum(x * x for x in s) / n)


class AgentSession:
    """Emits JSON events (dict) and raw PCM (bytes) through `emit`."""

    def __init__(self, emit: Emit, mode: str = "auto"):
        self.emit = emit
        self.mode = mode
        self.client = genai.Client()  # reads GEMINI_API_KEY / GOOGLE_API_KEY or Vertex env vars
        self.session = None
        self._cm = None
        self._task: Optional[asyncio.Task] = None
        self.loop = asyncio.get_event_loop()
        self.user_chunks = []          # (timestamp, text)
        self.sources = []
        self._awaiting_audio = False
        self._last_voice_ts = 0.0
        self._turn_tool_ms = 0
        self._after_tool = False       # True from a tool response until the model speaks again

    # ---- context API used by tools
    def add_sources(self, items):
        self.sources.extend(items)

    def emit_nowait(self, ev):
        self.loop.create_task(self.emit(ev))

    def user_text_since(self, ts):
        return " ".join(t for (c, t) in self.user_chunks if c >= ts - 0.5)

    # ---- lifecycle
    async def start(self):
        self._cm = self.client.aio.live.connect(model=MODEL, config=build_config(self.mode))
        self.session = await self._cm.__aenter__()
        STATE.sessions += 1
        self._task = asyncio.create_task(self._receive_loop())
        await self.emit(dict(type="ready", model=MODEL, mode=self.mode))

    async def close(self):
        if self._task:
            self._task.cancel()
        if self._cm:
            try:
                await self._cm.__aexit__(None, None, None)
            except Exception:
                pass

    # ---- client -> model
    async def send_audio(self, pcm: bytes):
        STATE.audio_in_s += len(pcm) / 32000
        if self.mode == "auto" and _rms(pcm) > VOICE_RMS:
            self._last_voice_ts = time.time()
            self._awaiting_audio = True
        await self.session.send_realtime_input(audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000"))

    async def activity(self, start: bool):
        if start:
            await self.session.send_realtime_input(activity_start=types.ActivityStart())
        else:
            self._last_voice_ts = time.time()
            self._awaiting_audio = True
            await self.session.send_realtime_input(activity_end=types.ActivityEnd())

    async def send_text(self, text: str):
        STATE.queries += 1
        STATE.recent_questions.append(text)
        self.user_chunks.append((time.time(), text))
        self._last_voice_ts = time.time()
        self._awaiting_audio = True
        await self.emit(dict(type="transcript", role="user", text=text, typed=True))
        await self.session.send_realtime_input(text=text)

    async def send_image(self, jpeg: bytes):
        await self.session.send_realtime_input(video=types.Blob(data=jpeg, mime_type="image/jpeg"))

    async def ui_confirm(self, action_id: str, ok: bool):
        if ok:
            res = execute_pending(self, action_id, via="button")
            note = f"[UI] Associate pressed Confirm. Result: {res}"
        else:
            cancel_action(self, action_id)
            note = "[UI] Associate pressed Cancel on the pending action."
        await self.session.send_realtime_input(text=note)

    # ---- model -> client
    async def _receive_loop(self):
        try:
            while True:
                async for resp in self.session.receive():
                    await self._handle(resp)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            await self.emit(dict(type="error", message=f"{type(e).__name__}: {e}"))

    async def _handle(self, resp):
        sc = resp.server_content
        if resp.tool_call:
            await self._run_tools(resp.tool_call.function_calls)
            return
        if getattr(resp, "go_away", None):
            await self.emit(dict(type="notice", message="Session ending soon; reconnect to continue."))
        if sc is None:
            return
        if sc.interrupted:
            self._awaiting_audio = False
            await self.emit(dict(type="interrupted"))
            return
        if sc.input_transcription and sc.input_transcription.text:
            t = sc.input_transcription.text
            self.user_chunks.append((time.time(), t))
            await self.emit(dict(type="transcript", role="user", text=t))
        if sc.output_transcription and sc.output_transcription.text:
            self._after_tool = False
            await self.emit(dict(type="transcript", role="model", text=sc.output_transcription.text))
        if sc.model_turn:
            for part in sc.model_turn.parts or []:
                if part.inline_data and part.inline_data.data:
                    self._after_tool = False
                    data = part.inline_data.data
                    STATE.audio_out_s += len(data) / 48000
                    if self._awaiting_audio:
                        self._awaiting_audio = False
                        ms = round((time.time() - self._last_voice_ts) * 1000)
                        STATE.add_latency(ms)
                        await self.emit(dict(type="latency", ms=ms))
                    await self.emit(data)
        if sc.turn_complete:
            # The Live API closes the tool-calling turn with its own turn_complete before the spoken
            # answer starts. Swallow it so clients (and the eval) don't treat the turn as finished.
            if self._after_tool:
                return
            await self.emit(dict(type="turn_complete"))

    async def _run_tools(self, calls):
        responses = []
        for fc in calls:
            args = dict(fc.args or {})
            await self.emit(dict(type="tool_call", name=fc.name, args=args))
            self.sources = []
            result, ms = await dispatch(self, fc.name, args)
            STATE.tool_ms.append(ms)
            await self.emit(dict(type="tool_result", name=fc.name, ms=ms, result=_brief(result),
                                 sources=[dict(id=s["source_id"], title=s["source_title"], date=s["source_date"],
                                               status=s["status"], section=s["section"]) for s in self.sources]))
            responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response=result))
        self._after_tool = True
        await self.session.send_tool_response(function_responses=responses)


def _brief(result, limit=600):
    s = str(result)
    return s if len(s) <= limit else s[:limit] + " ..."
