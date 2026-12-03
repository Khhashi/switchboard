<p align="center">
  <img src="frontend/src/app/icon.svg" width="64" height="64" alt="">
</p>

<h1 align="center">Switchboard</h1>

> [!WARNING]
> **🚧 Under development.** Switchboard is a hobby project and a work in progress. Features may change, and it has not yet been tested against live accounting systems. Don't use it with real customer data yet.

<p align="center"><b>AI agents that work in your systems, and ask first.</b></p>

<p align="center">
  Connect your accounting system, CRM and tools. Give an agent a job in plain words.<br>
  It reads on its own; anything that changes data waits for a person to approve it.
</p>

<p align="center">
  <a href="https://github.com/Khhashi/switchboard/actions/workflows/ci.yml"><img src="https://github.com/Khhashi/switchboard/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
</p>

<p align="center">
  <img src="docs/images/approval.png" width="860" alt="An agent run paused on an approval card: the exact Slack message it wants to post, with Approve and Reject buttons">
</p>

---

## What it does

- **Agents with real integrations:** Tripletex, Fiken, PowerOffice Go, Visma eAccounting, Unimicro / DNB Regnskap, HubSpot, GitHub, Slack, weather and any REST API, through Claude's tool use.
- **Human approval before every write:** creating a customer, posting a message, opening an issue. The run pauses and shows exactly what would be sent.
- **A ping when something is waiting:** Slack, Discord, ntfy (push to your phone) or any webhook. The message names the agent and the action, never the data.
- **A trace of every run:** each model call, tool call, input, output, approval (and who approved), token use and error.
- **Built for teams:** organisations, sign-in, invite links and three roles (member, approver, admin). Every company's data is walled off.
- **Power BI and Tableau:** a read-only OData / CSV feed with customers, invoices and deals from every connected system, plus agent runs and approvals.
- **Private by design:** tokens and run logs encrypted at rest, run logs deleted on a schedule you choose, and an audit log of who did what.
- **Works without an AI key:** a clearly labelled *scripted* demo model and a demo ledger (sample data) let you try everything first.

| Dashboard | Integrations |
|---|---|
| ![Agents dashboard](docs/images/dashboard.png) | ![Integrations grouped into Accounting, CRM and Other](docs/images/integrations.png) |
| **Settings: members, retention, data feed** | **Dark mode** |
| ![Settings page](docs/images/settings.png) | ![Dashboard in dark mode](docs/images/dark.png) |

## Quick start

You need Docker.

```bash
cp .env.example .env            # then set APP_SECRET_KEY (openssl rand -base64 32)
docker compose up --build       # open http://localhost:3000/app
```

The first visit creates your organisation and makes you its admin. Four example agents are ready, including a *Finance assistant* that answers questions about the demo ledger. Add `ANTHROPIC_API_KEY` to `.env` to use Claude instead of the scripted demo model.

Running without Docker, environment variables and tests: see [docs/development.md](docs/development.md).

## How it fits together

```mermaid
flowchart LR
    U([Browser]) -->|"/ and /app"| FE[Next.js frontend]
    BI([Power BI / Tableau]) -->|"/api/feed (feed key)"| FE
    FE -->|"same-origin /api proxy<br/>allowlisted paths"| BE[FastAPI backend]
    BE --> ENG[Agent engine]
    ENG <-->|tool use| LLM[Claude API<br/>or demo model]
    ENG -->|"only enabled tools<br/>writes need approval"| INT[Integrations]
    INT --> EXT[(Tripletex · Fiken · PowerOffice<br/>Visma · Unimicro · HubSpot<br/>GitHub · Slack · REST APIs)]
    BE --> DB[(PostgreSQL / SQLite<br/>encrypted tokens and run logs)]
```

The full picture, including the run lifecycle, data model and design decisions: **[docs/architecture.md](docs/architecture.md)**.

## Documentation

| Document | What's in it |
|---|---|
| [Architecture](docs/architecture.md) | Components, request flow, agent loop, data model, design decisions |
| [Security](docs/security.md) | Threat model, how data is protected, where data goes, roles |
| [Integrations](docs/integrations.md) | Setting up each system, and how to write your own integration |
| [Power BI and Tableau](docs/data-feed.md) | Connecting BI tools, the shared schema, feed keys |
| [Development](docs/development.md) | Local setup, configuration, tests, project layout |
| [API](docs/api.md) | Every HTTP endpoint and who may call it |

## Project layout

```
backend/    FastAPI app: agent engine, integrations, accounts, data feed (Python 3.12+)
frontend/   Next.js app: public website at /, the product at /app
docs/       Documentation and screenshots
docker-compose.yml   PostgreSQL + backend + frontend, backend not exposed publicly
```

## Status

A hobby project, built to learn. It is tested (101 backend tests, 35 frontend tests) but **not yet tested against live services** or opened in Power BI and Tableau themselves; every integration follows the public API documentation and is tested against simulated responses. PowerOffice, Visma and Unimicro need partner keys and are read-only. See [Limitations](docs/development.md#limitations).

Released under the [MIT License](LICENSE).
