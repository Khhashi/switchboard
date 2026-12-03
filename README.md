<p align="center">
  <img src="frontend/src/app/icon.svg" width="64" height="64" alt="">
</p>

<h1 align="center">Switchboard</h1>

> [!WARNING]
> **🚧 Under development.** A hobby project and a work in progress. Don't use it with real customer data yet.

<p align="center"><b>Build AI agents that work in your systems, and ask first.</b></p>

<p align="center">
  <a href="https://github.com/Khhashi/switchboard/actions/workflows/ci.yml"><img src="https://github.com/Khhashi/switchboard/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
</p>

<p align="center">
  <img src="docs/images/approval.png" width="860" alt="An agent run paused on an approval card, with Approve and Reject buttons">
</p>

Give an agent a job in plain words and the tools it may use. It reads on its own; anything that changes data waits for a person to approve it.

- **Any kind of agent:** connect any [MCP server](docs/mcp.md) (email, documents, tickets, databases…) or use the built-in integrations for accounting (Tripletex, Fiken and more), HubSpot, GitHub and Slack.
- **Approval before every change,** with a ping to Slack, Discord or your phone when something is waiting.
- **Every step traced,** from what the AI was asked to who approved what.
- **Made for teams:** sign-in, roles, and each company's data kept apart and encrypted.
- **Power BI and Tableau** can read customers, invoices and agent activity.
- **Try it without an AI key** using a clearly labelled scripted demo model.

## Quick start

```bash
cp .env.example .env      # set APP_SECRET_KEY (openssl rand -base64 32)
docker compose up --build # open http://localhost:3000/app
```

Add `ANTHROPIC_API_KEY` to `.env` to use Claude. Running without Docker: [docs/development.md](docs/development.md).

## Documentation

Everything else, including all the diagrams, is in **[docs/](docs/README.md)**: [architecture](docs/architecture.md), [MCP servers](docs/mcp.md), [integrations](docs/integrations.md), [security](docs/security.md), [Power BI and Tableau](docs/data-feed.md), [development](docs/development.md) and the [API](docs/api.md).

## License

[MIT](LICENSE)
