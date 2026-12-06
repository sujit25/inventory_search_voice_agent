# Sahayak - voice assistant for retail store floor staff

Real-time voice-to-voice agent (Gemini Live API) for electronics store associates. They speak Hindi, Marathi, English or a mix. The agent searches offers, policies, manuals, past tickets and staff chats, checks stock and delivery, calculates EMI and prices in code, and completes actions (reserve stock, transfer stock, raise a ticket) only after a spoken or on-screen confirmation. Missed demand is logged for the manager.

All data is synthetic. Brand names (LG, Samsung, Sony, Whirlpool) are real so staff can relate, but the models, prices, stock and documents are made up and not real LG, Samsung, Sony or Whirlpool data.

## What is tested and what is not

| Part | Status |
|---|---|
| Tools (stock, delivery, EMI, quote, search, reserve/transfer/ticket, confirmation gate) | Unit-tested (`pytest`, 27 tests pass, including the REST API) |
| Server bridge and WebSocket flow | Tested with a scripted fake Live session |
| Live config shape (model, tools, VAD, transcription) | Validated against the installed SDK types |
| Real Gemini Live session, voice quality, Hinglish/Marathi accuracy, noise, latency | **Not tested here (no credentials or network). You must run it.** |
| Browser mic capture and playback | **Not tested here.** Needs a real browser with a mic |
| Gemini Enterprise search (`server/enterprise_search.py`) | **Not tested.** Local search is the default fallback |
| Camera "show product" | **Not tested** |

## Backend: database and APIs

Business data lives in a SQLite database (`data/store.db`), created and seeded automatically on first start. No installation is needed. It holds locations, products (including internal cost, never returned), stock with reserved counts, reservations, transfers, tickets and lost sales. `python scripts/seed_db.py` recreates it; the dashboard's Reset button does the same.

A REST API over the same database is mounted at `/api/v1` (Swagger UI at http://localhost:8000/docs): `GET /products`, `/products/{sku}`, `/stock/{sku}`, `/locations`, and `POST/GET /reservations`, `/transfers`, `/tickets`, `/lost-sales`. Reservations and transfers check stock inside the database and return 409 if it would oversell. Set `BACKEND_API_KEY` to require an `X-API-Key` header.

Inventory page: open http://localhost:8000/inventory (also linked from the dashboard). Store managers can set on-hand units per location, and add a new product. Saves go straight to the database, so the next voice question ("Kothrud mein 1.5 ton AC hai?") sees the change. Stock cannot be set below units already reserved. Note: demo step 5 relies on "1 ton 5-star AC" not existing; if you add it, pick another missing item for that step.

The voice agent's tools call the database layer (`server/db.py`) in the same process, so a spoken "reserve" really writes a row that the API and dashboard show. To use Postgres or Cloud SQL, or to call a separate real backend, replace `server/db.py`; nothing else depends on SQLite. The data is synthetic, and no connection to a real POS or inventory system is built.

## Run locally

```bash
cd retail-voice-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add GEMINI_API_KEY, or the Vertex AI settings for Google Cloud credits
python -m pytest tests -q   # should pass without any credentials
uvicorn server.main:app --port 8000
```

Open http://localhost:8000 in Chrome (localhost allows the microphone). Click Connect, then the mic.
Use a headset: speaker audio picked up by the mic can make the agent hear itself.

Credentials: an AI Studio key works with `GEMINI_API_KEY`. If your $100 is Google Cloud credit, use the Vertex AI variables in `.env.example` and check that your region offers the Live model. The model ID is in `GEMINI_LIVE_MODEL` (default `gemini-3.8-live`; confirm in Google's docs, as IDs change).

## First thing to do: text-mode check against the real API

```bash
python scripts/eval_live.py
```

Runs 20 typed cases (English, Hinglish, Marathi), checks that the agent calls the right tools, that nothing is executed without a "yes", and prints task success and turn times. Fix prompt or tool problems here before testing voice. Results go to `eval_results.json`.

## Demo script (about 90 seconds)

1. "Yeh 1.5 ton AC stock mein hai? Customer Kothrud mein hai, aaj delivery chahiye." (out of stock at Kothrud, in Hinjewadi and warehouse)
2. Interrupt while it answers: "Ruko, exchange offer bhi batao." (December circular: Rs 5,000; the older chat says 3,000, and the agent should flag the conflict)
3. "Hinjewadi se reserve kar do, 4 se 6 ka slot." The agent reads back and waits. Say "haan". Show the activity log and dashboard.
4. "Display TV on nahi ho raha, red light teen baar blink kar rahi hai." (manual plus past ticket T-1021, then ticket after confirmation)
5. "Customer ko 1 ton ka 5 star AC chahiye tha, nahi hai." (lost sale shown on the Manager dashboard)

Reset between takes with the dashboard's "Reset demo data" button.

## Noise and robustness testing (do this before recording)

- Prefer a headset or close mic. Try **Push to talk** (hold Space) in loud conditions.
- Record 20-30 commands in Hinglish and Marathi-English. Play background noise (shop sounds, TV dialogue, nearby talking) from a second device at low, medium and high volume.
- Per condition, note: understood correctly (yes/no), correct tool (yes/no), time to first audio.
- Keep the failures and show how read-back caught them. Tune `VAD_SILENCE_MS` (600 default) if it cuts you off or waits too long.

## Metrics

The Manager dashboard shows latency p50/p95 (end of speech to first audio, which includes the end-of-speech wait), tasks completed, lost sales and an estimated audio cost per completed task. Audio prices in `server/state.py` are list prices from third-party pages; verify on Google's pricing page. Open-mic mode streams audio continuously, so Push to talk is cheaper.

## Gemini Enterprise

By default the agent searches local copies of the documents in `data/docs`. To use Gemini Enterprise search: create a Gemini Enterprise app, upload the files in `data/docs` to a data store, set `GOOGLE_CLOUD_PROJECT` and `GEMINI_ENTERPRISE_ENGINE_ID` in `.env`, `pip install google-cloud-discoveryengine`, and restart. If the call fails the server falls back to local search and the Sources panel shows which backend answered. The adapter is untested, so check it early. Document dates and validity (status current, superseded, expired) must be present as metadata for the stale-offer handling to work with it.

Registering the agent inside Gemini Enterprise (ADK on Agent Runtime) is not built. If your submission claims it, build and show it separately.

## Deploy (optional)

```bash
gcloud run deploy sahayak --source . --region asia-south1 --allow-unauthenticated \
  --timeout 3600 --session-affinity --set-env-vars GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=YOUR_PROJECT,GOOGLE_CLOUD_LOCATION=us-central1
```

Browsers only allow the mic on HTTPS or localhost; Cloud Run provides HTTPS. The SQLite file lives in the container, so it resets on each new revision and needs a single instance; for durable data use Cloud SQL by replacing `server/db.py`.

## How it works (reference)

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the system architecture diagram.

```
Browser (mic 16 kHz PCM, speaker 24 kHz, UI)
   |  WebSocket /ws  (binary audio + JSON events)
FastAPI server  --  AgentSession  --  Gemini Live API (audio in/out, transcripts, tool calls)
                         |
                         +-- tools.py: search, stock, delivery, EMI, quote, propose/confirm actions
                         +-- search.py (local BM25) or enterprise_search.py (Gemini Enterprise)
                         +-- state.py: stock holds, reservations, tickets, lost sales, metrics
```

**One turn:** the associate speaks; audio streams to Gemini Live; Gemini transcribes, decides on a tool call; the server runs the tool in code and returns the result; Gemini speaks the answer. The UI shows transcripts, each tool call with its time, sources with status (current, superseded, expired) and the first-audio latency.

**Tools**

| Tool | Purpose | Changes data |
|---|---|---|
| `search_knowledge` | Offers, policies, manuals, past tickets, staff chats, with source and status | No |
| `check_stock` | Price and stock per store and warehouse | No |
| `find_substitutes` | Closest in-stock alternatives and differences | No |
| `check_delivery` | Same-day, next-day or transfer options and slots | No |
| `calculate_emi`, `calculate_quote` | Exact money maths | No |
| `propose_reservation`, `propose_transfer`, `propose_ticket` | Create a pending action with a read-back | Pending only |
| `confirm_action` | Execute, only after spoken yes or Confirm button | Yes |
| `cancel_action` | Drop a pending action | No |
| `log_lost_sale` | Record unmet demand for the manager | Yes (low risk, no confirmation) |

**Events sent to the browser:** `ready`, `transcript`, `interrupted`, `tool_call`, `tool_result`, `latency`, `pending_action`, `action_done`, `action_cancelled`, `turn_complete`, `notice`, `error`, plus raw audio bytes.

**Configuration:** see `.env.example`. Business rules (delivery cut-off 2 pm, slots, stores) are in `server/data.py`; the agent's behaviour rules are in `server/prompt.py`.

**Changing the data:** edit or add Markdown files in `data/docs` (front matter: id, type, title, date, valid_from, valid_to, supersedes) and products or stock in `server/data.py`. Restart the server.

**Validation material:** `docs/SAMPLE_CONVERSATIONS.md` (expected dialogues and noise-test lines) and `scripts/eval_live.py` (20 typed cases against the real API).

## Layout

```
server/  main.py (FastAPI + WebSocket)  agent.py (Live session bridge)  tools.py (all tools, confirmation gate)
         search.py / enterprise_search.py  prompt.py  data.py  state.py
web/     index.html  app.js  worklet.js
data/docs/  offers, policy, manuals, tickets, chats (synthetic)
tests/   test_tools.py  test_bridge.py
scripts/ eval_live.py
docs/    ARCHITECTURE.md  SAMPLE_CONVERSATIONS.md
```

## Safety design

- Writes are two-step: `propose_*` creates a pending action; `confirm_action` runs only if the associate's transcribed reply after the proposal is affirmative, or they press Confirm. A "no" cancels.
- EMI, totals, stock and delivery are calculated in code, never by the model.
- Cost and margin are not in any tool output.
- Expired or superseded offers are labelled in search results; the prompt tells the agent to quote only current official circulars and to mention conflicts.
- No personal data, payments or real systems are involved.

## Known limits

- Confirmation by voice relies on the transcript of the reply. Unclear transcription means the agent asks again; the on-screen button always works.
- One session per browser tab; Live sessions have time limits, so reconnect if the notice appears.
- Stock and offers are static sample data; production needs POS/inventory integrations.
