# Development

## Run it

**With Docker** (PostgreSQL, backend and frontend; the backend is only reachable through the frontend):

```bash
cp .env.example .env            # set APP_SECRET_KEY: openssl rand -base64 32
docker compose up --build       # http://localhost:3000
```

**Without Docker** (SQLite), in two terminals. Needs Python 3.12+ and Node 22+.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm install
BACKEND_URL=http://localhost:8000 npm run dev     # http://localhost:3000
```

The website is at `/`, the product at `/app`. The first visit to `/app` creates your organisation. Before publishing the website, set your contact address (`CONTACT`) in `frontend/src/app/page.tsx`.

> **Upgrading from a version without accounts?** Delete the old database (`switchboard.db` or the Postgres volume). The backend refuses to start on it, because its data has no owner.

## Configuration

Set in `.env` (Docker) or the environment. Secrets are never sent to the browser.

| Variable | Default | What it does |
|---|---|---|
| `APP_SECRET_KEY` | dev key file | Encrypts tokens and run logs. **Required in production.** Changing it makes stored data unreadable. |
| `ENVIRONMENT` | `development` | `production` turns on secure cookies and requires `SETUP_TOKEN` |
| `SETUP_TOKEN` | — | Needed to create the first organisation (always in production) |
| `SESSION_HOURS` | `12` | How long a sign-in lasts |
| `COOKIE_SECURE` | on in production | Force the cookie's `Secure` flag on or off |
| `RETENTION_DAYS_DEFAULT` | `30` | Run log retention for new organisations (admins can change it) |
| `ANTHROPIC_API_KEY` | — | Use Claude. Without it, the scripted demo model runs. |
| `DEFAULT_MODEL` / `ALLOWED_MODELS` | `claude-sonnet-5-5` | Models agents may use |
| `DATABASE_URL` | `sqlite:///./switchboard.db` | Any SQLAlchemy URL (Docker uses PostgreSQL) |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Only needed if something other than the proxy calls the backend |
| `MAX_STEPS_LIMIT`, `RUN_TIMEOUT_SECONDS`, `MAX_TOOL_OUTPUT_CHARS`, `MAX_OUTPUT_TOKENS`, `RUNS_PER_MINUTE` | see `.env.example` | Limits on every run |
| `BACKEND_URL` | `http://localhost:8000` | Frontend → backend address (server side only) |
| `APP_URL` | `http://localhost:3000` | Public address of the app: links in approval notifications, and the OAuth redirect URL (`APP_URL/api/mcp-oauth/callback`) |
| `MCP_ALLOW_PRIVATE_HOSTS` | `false` | Development only: allow MCP servers on `localhost` or a private network. Ignored when `ENVIRONMENT=production` |
| `MCP_MAX_SERVERS`, `MCP_MAX_TOOLS_PER_SERVER` | `10`, `50` | Limits per organisation and per server |
| `NEXT_PUBLIC_FEED_ORIGIN` | the page's origin | Public address shown for the Power BI feed, if the app sits behind another proxy |

## Checks

```bash
cd backend
ruff check . && ruff format --check . && mypy app && pytest      # 86 tests

cd frontend
npm run lint && npm run typecheck && npm test && npm run build   # 34 tests
```

The same checks run on every push and pull request (`.github/workflows/ci.yml`).

What the tests cover:

- **Agent engine:** approve and reject (rejected calls are never sent), taint switching auto-approval off after an injected GitHub issue, tool allowlisting, argument validation, secret redaction, wrapper integrity, step limits.
- **Network safety:** SSRF including DNS rebinding and redirects, calculator sandboxing.
- **Accounts:** sign-in required everywhere, isolation between two organisations, every role boundary, CSRF, rate limiting, server-side sign-out, last-admin protection, one-time invites, run logs encrypted in the raw database, retention, the production setup token.
- **Accounting and CRM:** each system's sign-in flow (Tripletex sessions, PowerOffice client credentials, Visma refresh-token rotation, a verifiable Unimicro RS256 assertion and refusal of an unknown identity server), field mapping and øre conversion.
- **Data feed:** keys (admin-only, hashed, revocable), a browser session not being enough, organisation isolation, OData metadata and paging, CSV formula neutralisation, one failing source not breaking the rest.
- **Frontend:** components, the theme switch, role-based hiding, the proxy allowlist and header forwarding, no open redirect after sign-in, and that no raw HTML is rendered.

External APIs are simulated with `httpx.MockTransport`; tests never touch the network.

## Project layout

```
backend/
  app/
    main.py            app factory, security headers, retention job
    config.py          settings
    db.py              models and encrypted column types
    seed.py            example agents for new organisations
    api/
      auth.py          sign-in, sessions, roles, members, audit, CSRF
      routes.py        agents, runs, approvals, integrations
      feed.py          Power BI / Tableau feed and feed keys
      mcp.py           add, refresh and remove MCP servers
    runtime/engine.py  the agent loop
    mcp/               MCP client, tool snapshots, tool catalog per organisation
    llm/               Claude and the scripted demo model
    tools/             base.py + one module per integration, registry.py
    core/              crypto, passwords, ssrf, redact, notify, ratelimit, retention
  tests/
frontend/
  src/
    app/
      page.tsx         public website
      app/             the product (/app): agents, runs, integrations, settings
      login/ invite/   sign-in, first-time setup, joining by invite
      api/[...path]/   the same-origin proxy to the backend
    components/        UI; marketing/ for the website demo; ui/ for primitives
    lib/               API client, types, hooks, cable colours
docs/                  this documentation
```

## Conventions

- **Prefer MCP for new systems.** Write a built-in integration only when you need something MCP can't give, such as rows for the BI feed.
- **One integration per file**, registered in `tools/registry.py`. See [integrations.md](integrations.md#writing-your-own-integration).
- **Every tool input is a Pydantic model** with tight limits. If a value can be pattern-checked, it is.
- **Anything that changes data is `writes=True`.** Don't make a tool read-only to dodge approval.
- **Every query filters on `org_id`.** Load rows through the helpers (`_agent`, `_run`, `_conn`) that already do.
- **No secrets in responses, logs or prompts.** Return hints, not values.
- **Tests for every new route and integration**, using `MockTransport`, never the network.
- The UI is in English; colours and spacing come from the tokens in `frontend/src/app/globals.css` (light and dark).

## Limitations

- **Not yet tested against live services** (MCP is tested against a real server built with the official Python SDK; not yet against Claude, Tripletex, Fiken, PowerOffice, Visma, Unimicro, HubSpot, GitHub, Slack, Open-Meteo) and not yet opened in Power BI or Tableau themselves. Everything follows the public API docs and is tested against simulated responses; verify with real accounts.
- PowerOffice, Visma and Unimicro need partner keys, and their field names vary between versions, so they are read-only and map several candidate field names.
- Runs execute in FastAPI background tasks on a single instance; rate limiters, token caches and the lock that stops two runs refreshing the same MCP sign-in at once are in memory. Use a job queue, a shared cache and a database lock to scale out.
- Sign-in is e-mail and password: no two-factor or SSO yet. Invites are links you send yourself.
- One organisation per user; one connection per integration per organisation; OAuth consent flows are not built in (tokens are pasted).
- Rotating `APP_SECRET_KEY` makes existing tokens and run logs unreadable (no key rotation yet).
- The schema is created on startup, with a small step that adds new columns to older databases; add Alembic migrations before production.
- MCP: tools only (no resources or prompts), remote servers only, and one sign-in per organisation rather than per person. See [mcp.md](mcp.md#limits).
