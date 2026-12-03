# Architecture

Switchboard is two services and a database:

- **Frontend** (Next.js 16, React, Tailwind): the public website at `/`, the product at `/app`, and a same-origin proxy at `/api/*` that is the only way to reach the backend.
- **Backend** (FastAPI, SQLAlchemy, Pydantic): accounts, agents, the agent engine, integrations, the data feed.
- **Database**: PostgreSQL in Docker, SQLite for local development.

## At a glance

```mermaid
flowchart LR
    U([Browser]) -->|"/ and /app"| FE[Next.js frontend]
    BI([Power BI / Tableau]) -->|"/api/feed (feed key)"| FE
    FE -->|"same-origin /api proxy<br/>allowlisted paths"| BE[FastAPI backend]
    BE --> ENG[Agent engine]
    ENG <-->|tool use| LLM[Claude API<br/>or demo model]
    ENG -->|"only enabled tools<br/>writes need approval"| INT[Built-in integrations]
    ENG -->|"same rules"| MCP[MCP servers]
    INT --> EXT[(Tripletex · Fiken · HubSpot<br/>GitHub · Slack · REST APIs …)]
    MCP --> ANY[(Any MCP service:<br/>email, docs, tickets, databases …)]
    BE --> DB[(PostgreSQL / SQLite<br/>encrypted tokens and run logs)]
    BE -.->|"approval needed"| NOTE([Slack · Discord · ntfy · webhook])
```

## Components

```mermaid
flowchart TB
    subgraph Client
        B([Browser])
        BI([Power BI · Tableau · Excel])
    end

    subgraph Frontend["Frontend (Next.js)"]
        WEB["/ website"]
        APP["/app product UI"]
        PROXY["/api/* proxy<br/>path allowlist · body cap · timeout"]
    end

    subgraph Backend["Backend (FastAPI)"]
        AUTH["auth.py<br/>sessions · roles · CSRF · audit"]
        ROUTES["routes.py<br/>agents · runs · integrations"]
        MCPAPI["mcp.py<br/>MCP servers"]
        FEED["feed.py<br/>OData + CSV"]
        ENGINE["runtime/engine.py<br/>agent loop"]
        TOOLS["tools/*<br/>one module per integration"]
        MCPC["mcp/*<br/>MCP client + tool snapshots"]
        CORE["core/*<br/>crypto · ssrf · redact · notify · retention"]
    end

    DB[("Database<br/>encrypted tokens + run logs")]
    LLM["Claude API<br/>(or scripted demo model)"]
    EXT[("External systems")]
    MCPS[("MCP servers")]

    B --> WEB & APP
    APP --> PROXY
    BI --> PROXY
    PROXY --> AUTH --> ROUTES
    AUTH --> MCPAPI --> MCPC
    PROXY --> FEED
    ROUTES --> ENGINE
    ENGINE <--> LLM
    ENGINE --> TOOLS --> EXT
    ENGINE --> MCPC --> MCPS
    FEED --> TOOLS
    ROUTES & FEED & AUTH --> DB
    TOOLS -. uses .-> CORE
```

## Backend modules

| Module | Responsibility |
|---|---|
| `app/main.py` | App factory, security headers, CORS, hourly retention job |
| `app/config.py` | Settings from environment variables (see [development.md](development.md#configuration)) |
| `app/db.py` | Models, encrypted column types, schema check |
| `app/api/auth.py` | Sign-in, sessions, invites, members, roles, audit log, the `current` / `require(role)` dependencies and CSRF guard |
| `app/api/routes.py` | Agents, runs, approvals, integrations and connections; builds a `ToolContext` per call |
| `app/api/feed.py` | Feed keys, OData v4 service, CSV export, 10-minute cache per organisation |
| `app/api/mcp.py` | Add, refresh and remove MCP servers |
| `app/mcp/` | `client.py` (MCP over Streamable HTTP), `tools.py` (tool snapshots, naming, poisoning check), `catalog.py` (built-in + MCP tools per organisation), `oauth.py` (sign-in: discovery, registration, PKCE, tokens) |
| `app/runtime/engine.py` | The agent loop (below) |
| `app/llm/` | `anthropic_llm.py` (Claude tool use), `demo_llm.py` (scripted, keyword-driven stand-in) |
| `app/tools/` | `base.py` (Tool, Integration, ToolContext, shared schema helpers, token cache) and one module per integration, registered in `registry.py` |
| `app/core/` | `crypto.py` (Fernet), `passwords.py` (scrypt, tokens), `ssrf.py`, `redact.py`, `notify.py` (approval notifications), `ratelimit.py`, `retention.py` |

## A run, from message to answer

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as Frontend
    participant API as Backend API
    participant E as Engine
    participant M as Model
    participant T as Integration
    actor Approver

    User->>UI: "Create customer Nye AS in Tripletex"
    UI->>API: POST /api/agents/{id}/runs
    API->>E: start(run) in background
    API-->>UI: 202 run id (UI polls)
    E->>M: system rules + agent instructions + enabled tools only
    M-->>E: tool_use tripletex_create_customer {name: "Nye AS"}
    E->>E: allowlist ✓ · schema ✓ · writes = true
    E-->>API: status = awaiting_approval (pending call saved)
    UI->>Approver: approval card with the exact input
    Approver->>API: POST /api/runs/{id}/decisions {approve}
    API->>E: resume(decisions, decided_by)
    E->>T: call API (fixed host, timeout, no redirects)
    T-->>E: result
    E->>E: redact secrets · cap size · injection screen · wrap as untrusted
    E->>M: tool_result
    M-->>E: final answer
    E-->>API: status = completed
```

### Run states

```mermaid
stateDiagram-v2
    [*] --> running
    running --> awaiting_approval: write tool (not auto-approved, or run is tainted)
    awaiting_approval --> running: approve / reject
    awaiting_approval --> cancelled: cancel
    running --> completed: model answers
    running --> failed: error · step limit · timeout
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

### The agent loop in detail

For every `tool_use` block the model returns, the engine:

1. **Checks the allowlist.** The tool must be enabled on this agent; the model cannot call anything else, even by name.
2. **Validates the input** with the tool's Pydantic model (patterns, lengths, enums) before any network call.
3. **Decides whether to pause.** A tool marked `writes=True` pauses the run unless the agent auto-approves it *and* the run is not tainted. Rejected calls go back to the model as "rejected, do not retry".
4. **Executes** through the integration, which only receives its own credentials via `ToolContext`.
5. **Cleans the output:** secrets redacted (patterns and the connection's own values), size capped, screened for instruction-like text (which taints the run and switches auto-approval off), then wrapped as `<tool_output trust="untrusted">`.

Limits on every run: model calls (`max_steps`), wall-clock time, output tokens, tool output size, and runs per minute per user.

## Data model

```mermaid
erDiagram
    ORGANIZATION ||--o{ MEMBERSHIP : has
    USER ||--o{ MEMBERSHIP : has
    USER ||--o{ SESSION : "signs in with"
    ORGANIZATION ||--o{ INVITE : issues
    ORGANIZATION ||--o{ AGENT : owns
    ORGANIZATION ||--o{ CONNECTION : owns
    ORGANIZATION ||--o{ RUN : owns
    ORGANIZATION ||--o{ FEED_KEY : owns
    ORGANIZATION ||--o{ MCP_SERVER : connects
    MCP_SERVER ||--o{ OAUTH_STATE : "pending sign-ins"
    ORGANIZATION ||--o{ AUDIT_EVENT : records
    AGENT ||--o{ RUN : runs

    ORGANIZATION {
        string id PK
        string name
        int retention_days
        text notify_url "encrypted"
        string notify_format
    }
    USER {
        string id PK
        string email
        string password_hash "scrypt"
    }
    MEMBERSHIP {
        string org_id FK
        string user_id FK
        string role "admin, approver or member"
    }
    SESSION {
        string token_hash PK "sha256"
        datetime expires_at
    }
    INVITE {
        string token_hash "sha256"
        string role
        datetime expires_at
    }
    AGENT {
        string org_id FK
        string name
        text instructions
        string model
        json tools
        json auto_approve
        int max_steps
    }
    CONNECTION {
        string org_id FK
        string integration_id
        text credentials_enc "Fernet"
        json config
        json hints
    }
    RUN {
        string org_id FK
        string agent_id FK
        string status
        text input "encrypted"
        text messages "encrypted"
        text steps "encrypted"
        text pending "encrypted"
    }
    FEED_KEY {
        string org_id FK
        string key_hash "sha256"
        string prefix
        datetime last_used_at
    }
    MCP_SERVER {
        string org_id FK
        string name
        string slug "tool name prefix"
        string url
        text auth_header "encrypted"
        string auth_mode "header or oauth"
        text oauth "encrypted tokens"
        string status "ready or needs_auth"
        json tools "snapshot"
    }
    OAUTH_STATE {
        string state_hash "sha256"
        string user_id "who started it"
        text verifier "encrypted PKCE"
        datetime expires_at
    }
    AUDIT_EVENT {
        string org_id FK
        string actor
        string action
        string target
        datetime created_at
    }
```

Every row that belongs to a company carries `org_id`, and every query filters on the caller's organisation. An ID from another organisation answers 404.

## Integrations

An integration is one Python module exporting an `Integration`: its credential and config fields, its tools, an optional `verify` (used by "Test connection") and optional `feeds` (tables for Power BI and Tableau).

```mermaid
classDiagram
    class Integration {
        +str id
        +str name
        +str category
        +list credential_fields
        +list config_fields
        +list tools
        +dict feeds
        +verify(ctx) str
    }
    class Tool {
        +str name
        +str description
        +BaseModel input_model
        +bool writes
        +fn(ctx, input)
    }
    class ToolContext {
        +dict credentials
        +dict config
        +client(base_url, headers)
        +save_credentials(new)
        +credential_key(keys) str
    }
    Integration "1" *-- "many" Tool
    Tool ..> ToolContext : receives
```

Systems whose tokens expire (Tripletex sessions, PowerOffice, Visma, Unimicro) cache access tokens in memory per credential set. Visma's refresh token rotates on every use, so the integration saves the new one through `save_credentials`, which re-encrypts it into the connection. See [integrations.md](integrations.md) to add your own.

## MCP servers

MCP (Model Context Protocol) is an open standard for giving AI agents tools. An admin adds a server's URL; Switchboard asks it which tools it has and stores that list. The tools then show up next to the built-in ones, named `mcp_<server>__<tool>`, and go through the same engine: allowlist per agent, argument size limit, approval for anything that isn't marked read-only, untrusted-output wrapping and redaction.

```mermaid
sequenceDiagram
    actor Admin
    actor Approver
    participant SB as Switchboard
    participant S as MCP server
    Admin->>SB: Add server (URL + optional key)
    SB->>S: initialize · tools/list
    S-->>SB: tools with descriptions and schemas
    SB->>SB: snapshot, flag suspicious descriptions
    Note over SB: Later, during a run
    SB->>SB: model calls mcp_helpdesk__create_ticket
    SB->>SB: not read-only → wait for approval
    Approver->>SB: Approve
    SB->>S: initialize · tools/call create_ticket
    S-->>SB: result
    SB->>SB: wrap as untrusted, redact secrets
```

Each call opens its own short MCP session, so nothing is shared between runs or organisations. Servers that use sign-in get their token through OAuth first; that flow has its own diagram in [mcp.md](mcp.md#signing-in-oauth), along with the safety rules.

## The data feed

`/api/feed/odata` serves the OData v4 JSON format with an XML `$metadata` document, which Power BI, Tableau Desktop and Excel read natively. `/api/feed/csv/<Table>.csv` serves the same rows as files for Tableau Prep. Rows from every connected system are mapped into one schema (`Customers`, `Invoices`, `Deals`) with a `Source` column; `Runs` and `Approvals` come from Switchboard's own database. Details: [data-feed.md](data-feed.md).

## Design decisions

| Decision | Why |
|---|---|
| **Approval lives in the engine, not the prompt** | A model can be talked out of a rule; it cannot be talked out of code that never sends the request. |
| **A frontend proxy is the only door to the backend** | The browser never learns the backend address, can only reach allowlisted paths, and the backend is not published in Docker. |
| **Cookies plus a required header for CSRF** | `SameSite=Lax` blocks most cross-site requests; the `X-Requested-With` header blocks the rest, because a cross-site form cannot set it. |
| **Encrypt run logs, not just tokens** | Run logs contain whatever the agent read: customer names, invoices, tickets. |
| **Tool inputs are Pydantic models** | One definition gives Claude its JSON schema and validates every call before it leaves the server. |
| **OData for BI** | The one format Power BI, Tableau Desktop and Excel all connect to without plugins. CSV covers Tableau Prep. |
| **Demo data is never mixed with real data** | The demo ledger only feeds the BI tables while no real accounting or CRM system is connected. |
| **A scripted demo model instead of a fake AI** | Lets the product be tried without an API key, and is labelled `[Demo model]` everywhere so nobody mistakes it for real analysis. |
| **MCP instead of more hand-written integrations** | One standard opens thousands of services; the engine's approval and safety rules apply to every one of them. |
| **Snapshot MCP tool lists** | A server can't change a tool's description after an admin trusted it ("rug pull"); refreshing is explicit and audited. |
| **Remote MCP servers only** | Local (stdio) servers would mean running arbitrary programs on the server. |
| **Read-only for systems we couldn't verify** | PowerOffice, Visma and Unimicro need partner access; reading wrong data is recoverable, writing it is not. |
