# Switchboard

**Build AI agents that work with your APIs, safely.**

Switchboard is a platform for creating AI agents that use real integrations (GitHub, Slack, weather, your own REST API) through Claude's tool use. You decide which tools each agent gets. Every step is traced, and anything that changes external data waits for your approval.

- **Agent builder:** name, instructions, model, enabled tools, per-tool auto-approval, step limit.
- **Playground:** chat with an agent. Tool calls are shown with their input and output, and approval cards appear inline.
- **Integrations:** credentials are encrypted at rest, and only a hint (e.g. `ghp_…9fK2`) is ever returned to the browser.
- **Runs:** full trace history with model calls, token usage, approvals, errors and injection warnings.
- **Accounts:** organisations, sign-in, invite links and three roles (member, approver, admin). Every company's agents, tokens and logs are kept apart.
- **Privacy:** run logs are encrypted at rest and deleted automatically after a retention period you choose. Everything important is in an audit log.
- **Demo mode:** without `ANTHROPIC_API_KEY`, a clearly labelled *scripted* stand-in (not an AI model) demonstrates tool calls and approvals.

## Quick start

```bash
cp .env.example .env      # set APP_SECRET_KEY (openssl rand -base64 32) and optionally ANTHROPIC_API_KEY
docker compose up --build # http://localhost:3000/app → create your organisation
```

Local development:

```bash
cd backend && python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

cd frontend && npm install && BACKEND_URL=http://localhost:8000 npm run dev
```

The public website is at `/` and the app at `/app`. Before publishing the website, set your contact address in `frontend/src/app/page.tsx` (`CONTACT`).

The first visit to `/app` creates your organisation and makes you its admin (in production this needs `SETUP_TOKEN`). Invite colleagues from **Settings → Members**: you get a one-time link to send them.

Three example agents are created for each new organisation: *Everyday assistant* (time, maths, weather, works without accounts), *GitHub triage* and *Slack announcer*.

> Upgrading from a version without accounts? Delete the old database (`switchboard.db` or the Postgres volume). The backend refuses to start on it, because its data has no owner.

## Roles

| | Member | Approver | Admin |
|---|:-:|:-:|:-:|
| Run agents, read runs | ✓ | ✓ | ✓ |
| Approve or reject actions, cancel runs | | ✓ | ✓ |
| Create and edit agents, connect integrations | | | ✓ |
| Members, retention, audit log, delete runs | | | ✓ |

Roles are enforced by the backend; the UI only hides what you can't do.

## Where data goes

| Data | Where | Protection |
|---|---|---|
| Agents, connections, run logs, audit log | Your database | Tokens and run logs (input, output, messages, steps, pending actions) encrypted with Fernet (`APP_SECRET_KEY`). Run logs deleted after the retention period (default 30 days). |
| Request + tool results the agent reads | Anthropic (Claude API), to generate each answer | Tokens and passwords are never in the prompt. Sign a data processing agreement before using personal data. |
| Tool calls | The systems you connected | Only enabled tools. Writes wait for an approver. |

## Integrations

| Integration | Tools (✍︎ = writes, approval by default) | Credentials |
|---|---|---|
| Built-in | `get_current_time`, `calculator` (safe AST evaluator) | none |
| Weather | `weather_forecast` (Open-Meteo) | none |
| Demo accounting | `demo_list_customers`, `demo_list_invoices` — fixed sample data, labelled `Source = Demo` | none |
| Tripletex | `tripletex_list_customers`, `tripletex_list_invoices`, ✍︎ `tripletex_create_customer` | consumer token + employee token (production or test) |
| Fiken | `fiken_list_contacts`, `fiken_list_invoices`, ✍︎ `fiken_create_contact` | personal API token + company slug (Fiken's API is a paid add-on) |
| PowerOffice Go | `poweroffice_list_customers`, `poweroffice_list_invoices` (read-only) | application, client and subscription keys (partner access) |
| Visma eAccounting | `visma_list_customers`, `visma_list_invoices` (read-only) | client id/secret + refresh token; the rotated refresh token is saved automatically |
| Unimicro / DNB Regnskap | `unimicro_list_customers`, `unimicro_list_invoices` (read-only; also Eika Regnskap, Azets Complete) | server client id + private key (signs an RS256 JWT) + CompanyKey |
| HubSpot CRM | `hubspot_search_contacts`, `hubspot_list_deals`, ✍︎ `hubspot_create_contact` | private app token |
| GitHub | `github_list_issues`, `github_get_issue`, `github_search_repositories`, ✍︎ `github_create_issue`, ✍︎ `github_comment_on_issue` | fine-grained PAT |
| Slack | `slack_list_channels`, `slack_channel_history`, ✍︎ `slack_post_message` (optional channel allowlist) | bot token |
| Custom HTTP API | `http_get`, ✍︎ `http_post` under a fixed base URL (optional path allowlist) | optional API key |

Adding an integration means writing one Python module in `backend/app/tools/`: a Pydantic input model per tool (this is both the JSON schema Claude sees and the validation that runs before any API call), a `writes` flag, and a function that receives only its own integration's credentials. Then register it in `registry.py`.

## How a run works

```
user message ──► Claude (tools = only those enabled on the agent)
                   │ tool_use
                   ▼
        allowlist check → schema validation → write tool?
                   │                              │ yes (and not auto-approved, or run is tainted)
                   │ no                           ▼
                   ▼                       run pauses: "awaiting_approval" → you Approve / Reject
             call the API (fixed host, no redirects, timeout)
                   │
                   ▼
  redact secrets → cap size → injection screen → wrap as <tool_output trust="untrusted">
                   │
                   └──► back to Claude … until it answers, or step/time limits are hit
```

## Security model

| Risk | Mitigation |
|---|---|
| Indirect prompt injection (issue text, Slack messages, API responses) | Tool output is wrapped as untrusted data (the wrapper can't be closed from inside). Platform rules that outrank agent instructions say to never follow it. Instruction-like text marks the run as **tainted**, which **suspends auto-approval** for the rest of the run, so a poisoned issue can't make an agent post to Slack unattended. |
| Excessive agency | Per-agent tool allowlist, enforced server-side even if the model names other tools. Write tools need human approval by default, and rejected actions are reported back as "do not retry". |
| Malformed or hostile arguments | Pydantic validation (patterns, lengths, enums) before any network call. GitHub owner/repo and Slack channel IDs are pattern-checked. Custom API paths can't contain `..` or `//` or be absolute. |
| SSRF via custom APIs | https only. Base URL validated (no private, loopback, link-local or metadata IPs, no `.internal` or `localhost`, no embedded credentials). At request time **every** resolved IP must be public and the connection is **pinned** to it (SNI kept), which defeats DNS rebinding. Redirects are never followed. |
| Credential exposure | Fernet encryption at rest (`APP_SECRET_KEY`, required in production). Secrets are never returned by the API, never in prompts, and redacted from tool output, traces and logs (both pattern-based and the connection's own values). |
| Runaway cost or loops | Max model calls per run (agent setting, server cap), wall-clock timeout, max output tokens, tool output size cap, rate limit on run creation. |
| Unauthorised access | Every endpoint needs a session (except sign-in itself). Passwords hashed with scrypt; at least 12 characters. Sessions are random 256-bit tokens in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` in production); only their SHA-256 is stored, they expire (12 h), sign-out and password changes revoke them server-side, and removed members are signed out at once. Sign-in is rate-limited per IP, per account and per IP+account, and unknown e-mails take as long as wrong passwords. Invite links are single-use, expire after 7 days and are stored hashed. |
| One company seeing another's data | Every agent, connection, run, invite and audit event has an `org_id`; all queries filter on the caller's organisation, and IDs from another organisation answer 404. Tested. |
| CSRF | `SameSite=Lax` plus a required `X-Requested-With: switchboard` header on every state-changing request (a cross-site form can't send it). |
| Sensitive data at rest | Run logs encrypted like credentials. Automatic deletion (hourly) after the organisation's retention period; admins can delete single runs or all of them. |
| Accountability | Audit log of sign-ins, invites, role changes, connections, agent changes, approvals (with who approved), cancellations and deletions. |
| Web | Same-origin Next.js proxy with a path allowlist. CSP, HSTS (production), frame denial and nosniff headers. All model and tool text is rendered as React text, with no raw HTML (there's a test for this). |

## Power BI, Tableau and Excel

**Settings → Power BI and Tableau** gives admins a read-only data feed of everything connected, in one schema:

| Table | Contents |
|---|---|
| `Customers` | customers/contacts from every accounting system and HubSpot (`Source` column says which) |
| `Invoices` | outgoing invoices: number, customer, issue/due date, amount, outstanding, currency, paid |
| `Deals` | HubSpot deals |
| `Runs`, `Approvals` | your agents' runs (status, duration, tokens, tool calls) and every approval/rejection with who decided |
| `Sources` | whether each connected system answered, with the error if not |

- **Power BI Desktop:** Get data → OData feed → `https://<your-host>/api/feed/odata` → Basic, user `feed`, password = feed key.
- **Tableau Desktop:** Connect → To a Server → OData → same URL, Username and Password (Tableau imports OData as an extract).
- **Tableau Prep / anything else:** download `…/api/feed/csv/Invoices.csv` (and the other tables) and connect to the text file. Excel can also use Data → From OData Feed.

Feed keys are created and revoked by admins, shown once and stored as a hash, rate-limited, and scoped to one organisation. Data from external systems is cached for 10 minutes. A system that fails shows up in `Sources` without breaking the other tables. Until a real accounting or CRM system is connected, `Customers` and `Invoices` contain the demo sample (never mixed with real rows). CSV cells that start with `=`, `+`, `-` or `@` are prefixed with `'` so text from other systems cannot run as a spreadsheet formula.

## Tests

```bash
cd backend && ruff check app tests && mypy app && pytest   # 86 tests
cd frontend && npm run lint && npm run typecheck && npm test && npm run build   # 34 tests
```

The backend tests cover the approval flow (approve and reject; rejected calls are never sent), taint suspending auto-approval after an injected GitHub issue, tool allowlisting, argument validation, secret redaction, fence integrity, step limits, SSRF (including DNS rebinding and redirects), calculator sandboxing, credential encryption, and the API end to end in demo mode. Account tests cover sign-in being required everywhere, isolation between two organisations, every role boundary, CSRF, rate limiting, server-side logout, last-admin protection, one-time invites, encryption of run logs in the raw database, retention and the production setup token. Accounting tests cover each system's sign-in flow (Tripletex session tokens, PowerOffice client credentials, Visma refresh-token rotation, a verifiable Unimicro RS256 client assertion and refusal of an unknown identity server), field mapping and øre conversion. Feed tests cover keys (admin-only, hashed, revocable), that a browser session is not enough, organisation isolation, OData metadata and paging, CSV formula neutralisation, and one failing source not breaking the others. External APIs are simulated with `httpx.MockTransport`.

## Limitations

- **Not yet tested against live services** (Slack, GitHub, Open-Meteo, Claude, Tripletex, Fiken, PowerOffice, Visma, Unimicro, HubSpot — the development sandbox had no access), and not yet opened in Power BI or Tableau themselves. Everything follows the public API docs and is tested against simulated responses; verify with real accounts. PowerOffice, Visma and Unimicro need partner keys and their field names vary between versions, so those three are read-only and map several candidate field names.
- Runs execute in FastAPI background tasks (single instance). Use a job queue for scale. The rate limiter is in-memory.
- Sign-in is e-mail and password. No SSO (SAML/OIDC) or two-factor yet; add them before larger customers. Invites are links you send yourself (no e-mail sending).
- One organisation per user. The rate limiters are per process.
- Rotating `APP_SECRET_KEY` makes existing tokens and run logs unreadable (no key rotation yet).
- One connection per integration. No OAuth flows yet (tokens are pasted).
- Database schema is created on startup. Add Alembic before production.
