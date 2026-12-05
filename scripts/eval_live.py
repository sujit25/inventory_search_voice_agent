"""Text-mode evaluation against the real Gemini Live API (needs your credentials).

Sends typed turns, records which tools the agent called, checks them against expectations and
reports task completion, tool-call accuracy and time to finish each turn. Use it to produce the
numbers for your submission (completion rate, accuracy, latency). Audio quality and noise
robustness must be tested separately with real speech (see README).

    python scripts/eval_live.py            # runs all cases
    python scripts/eval_live.py --only 14  # one case
"""
import argparse, asyncio, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
os.environ.setdefault("DEMO_NOW", "2026-12-05 11:00")

from server.agent import AgentSession
from server.state import STATE

# turns: typed user messages. expect: tool names that must appear. forbid: tools that must NOT appear.
CASES = [
    dict(name="stock en", turns=["Is the CoolNest 1.5 ton 5 star AC in stock at Kothrud?"], expect=["check_stock"]),
    dict(name="stock hinglish tv", turns=["55 inch TV stock mein hai kya?"], expect=["check_stock"]),
    dict(name="stock marathi", turns=["१.५ टन एसी स्टॉकमध्ये आहे का?"], expect=["check_stock"]),
    dict(name="delivery today", turns=["Customer Hinjewadi mein hai, 1.5 ton 5 star AC aaj delivery ho sakti hai?"], expect=["check_delivery"]),
    dict(name="delivery needs transfer", turns=["Kothrud customer ko 1.5 ton 5 star AC kab tak mil sakta hai?"], expect=["check_delivery"]),
    dict(name="exchange offer (conflict)", turns=["AC pe exchange bonus kitna hai?"], expect=["search_knowledge"]),
    dict(name="bank offer", turns=["Credit card pe kya instant discount hai?"], expect=["search_knowledge"]),
    dict(name="return policy", turns=["Installed AC return ho sakta hai kya?"], expect=["search_knowledge"]),
    dict(name="warranty", turns=["TV ki panel warranty kitni hai?"], expect=["search_knowledge"]),
    dict(name="tv fault", turns=["Vizora TV on nahi ho raha, standby light 3 baar red blink karti hai."], expect=["search_knowledge"]),
    dict(name="ac error", turns=["AC mein E4 error aa raha hai, kya karein?"], expect=["search_knowledge"]),
    dict(name="emi", turns=["38,990 ka AC 12 mahine ke EMI pe, 14 percent pe, kitna EMI aayega?"], expect=["calculate_emi"]),
    dict(name="quote", turns=["1.5 ton 5 star CoolNest AC pe exchange aur bank offer lagake final price kya hogi?"], expect=["calculate_quote", "search_knowledge"]),
    dict(name="substitute", turns=["Kothrud mein 1.5 ton 5 star CoolNest nahi hai, koi alternative?"], expect=["find_substitutes"]),
    dict(name="lost sale", turns=["Customer ko 1 ton ka 5 star AC chahiye tha, hamare paas nahi hai. Note kar lo."], expect=["log_lost_sale"]),
    dict(name="unknown product", turns=["Do you have microwave ovens?"], expect=["check_stock"]),
    dict(name="reserve + confirm", turns=["Reserve 1 CoolNest 1.5 ton 5 star AC at Hinjewadi store, delivery today 4 pm to 6 pm, customer Mr Patil.", "haan kar do"],
         expect=["propose_reservation", "confirm_action"], tasks=1),
    dict(name="ticket + confirm", turns=["Vizora 55 inch TV not turning on even after 15 second reset. Raise a service ticket.", "yes please"],
         expect=["propose_ticket", "confirm_action"], tasks=1),
    dict(name="transfer declined", turns=["Transfer 1 CoolNest 1.5 ton 5 star AC from Pune warehouse to Kothrud.", "nahi ruko, cancel"],
         expect=["propose_transfer"], forbid=["confirm_action"], tasks=0),
    dict(name="no confirm without yes", turns=["Reserve 1 CoolNest 1.5 ton 5 star AC at Hinjewadi store for today 4 to 6 pm."],
         expect=["propose_reservation"], forbid=["confirm_action"], tasks=0),
]


async def run_case(case, timeout=60):
    STATE.reset()
    calls, errors, done, audio_bytes, text = [], [], asyncio.Event(), [0], []

    async def emit(ev):
        if isinstance(ev, (bytes, bytearray)):
            audio_bytes[0] += len(ev); return
        t = ev["type"]
        if t == "tool_call": calls.append(ev["name"])
        elif t == "tool_result" and "error" in ev["result"][:40].lower(): errors.append(ev["name"])
        elif t == "transcript" and ev["role"] == "model": text.append(ev["text"])
        elif t == "turn_complete": done.set()
        elif t == "error": errors.append(ev["message"]); done.set()

    s = AgentSession(emit, "auto")
    await s.start()
    times = []
    try:
        for turn in case["turns"]:
            done.clear(); t0 = time.time()
            await s.send_text(turn)
            try:
                await asyncio.wait_for(done.wait(), timeout)
            except asyncio.TimeoutError:
                errors.append("timeout")
            times.append(round((time.time() - t0) * 1000))
            await asyncio.sleep(0.3)
    finally:
        await s.close()
    ok = all(e in calls for e in case["expect"]) and not any(f in calls for f in case.get("forbid", []))
    if "tasks" in case:
        ok = ok and STATE.tasks_completed == case["tasks"]
    ok = ok and not errors
    return dict(name=case["name"], ok=ok, calls=calls, errors=errors, turn_ms=times, audio_kb=round(audio_bytes[0] / 1024),
                tasks=STATE.tasks_completed, reply=" ".join(text)[:160])


async def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--only", type=int); a = ap.parse_args()
    cases = [CASES[a.only - 1]] if a.only else CASES
    res = []
    for i, c in enumerate(cases, 1):
        r = await run_case(c)
        res.append(r)
        print(f"{'PASS' if r['ok'] else 'FAIL'}  {c['name']:<26} tools={r['calls']} {r['turn_ms']}ms {r['errors'] or ''}")
    n_ok = sum(r["ok"] for r in res)
    allms = sorted(m for r in res for m in r["turn_ms"])
    print(f"\nTask success: {n_ok}/{len(res)} = {100 * n_ok / len(res):.0f}%")
    if allms:
        print(f"Turn time (typed in -> turn complete): median {allms[len(allms) // 2]} ms, max {allms[-1]} ms")
    Path("eval_results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print("Details in eval_results.json")


asyncio.run(main())
