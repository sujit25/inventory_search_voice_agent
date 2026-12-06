# Sahayak system architecture

Staff talk to the floor app, Gemini Live handles the speech, and the tools read and change stock through one backend API and database. Managers edit the same stock on the inventory page, so a change is what the next voice question reads. Nothing is written until the associate says yes or taps Confirm.

```mermaid
flowchart LR
  subgraph Browser["Browser"]
    direction TB
    Floor["Floor app<br/>Mic, speaker, chat"]
    Dash["Manager dashboard<br/>Lost sales, response time"]
    Inv["Inventory page<br/>Edit stock, add items"]
  end

  subgraph Server["Server on Cloud Run"]
    direction TB
    GW["FastAPI gateway<br/>WebSocket audio relay<br/>Dashboard and pages"]
    Agent["Agent session<br/>Live bridge, latency"]
    Tools["Tools<br/>12 tools, confirmation gate"]
    API["Backend API<br/>REST /api/v1, stock checks"]
  end

  subgraph Google["Google services"]
    direction TB
    Live["Gemini Live API<br/>Speech in and out, tool calls"]
    GE["Gemini Enterprise<br/>Document search"]
  end

  subgraph Data["Your data"]
    DB[("SQLite database<br/>Stock, orders, tickets")]
  end

  Floor <-->|WebSocket audio| GW
  Dash --> GW
  Inv --> GW
  GW --> Agent
  Agent <-->|audio and tool calls| Live
  Agent --> Tools
  Tools --> API
  Tools -->|document search| GE
  API --> DB
  GW --> API

  classDef browser fill:#ffffff,stroke:#555,color:#111
  classDef server fill:#dbeafe,stroke:#2563eb,color:#111
  classDef google fill:#dcfce7,stroke:#16a34a,color:#111
  classDef data fill:#fef9c3,stroke:#ca8a04,color:#111
  class Floor,Dash,Inv browser
  class GW,Agent,Tools,API server
  class Live,GE google
  class DB data
```

**Colours:** white = browser pages, blue = server, green = Google services, yellow = your data (stock, orders, tickets, lost sales).

## Components

| Component | Role |
|---|---|
| Floor app | Mic in, speaker out, transcripts and tool activity for the associate |
| Manager dashboard | Lost sales and response time |
| Inventory page | Managers edit stock and add items; the next voice question reads the change |
| FastAPI gateway | WebSocket audio relay, serves the pages and dashboard |
| Agent session | Bridges the browser to Gemini Live and measures latency |
| Tools | 12 tools; any write goes through the confirmation gate |
| Backend API | REST `/api/v1`, stock checks, the single path to the database |
| Gemini Live API | Speech in and out, decides tool calls |
| Gemini Enterprise | Document search over offers, policies, manuals |
| SQLite database | Stock, orders, tickets, lost sales |

See the README ("How it works") for the tool list and event names.
