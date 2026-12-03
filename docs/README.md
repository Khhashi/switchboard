# Switchboard documentation

| Document | What's in it |
|---|---|
| [Architecture](architecture.md) | All the diagrams: overview, components, a run step by step, data model, MCP, design decisions |
| [MCP servers](mcp.md) | Connect any service that speaks MCP, with a key or by signing in, and how Switchboard keeps that safe |
| [Integrations](integrations.md) | The built-in systems, and how to write your own integration |
| [Security](security.md) | Threat model, how data is protected, where data goes, roles |
| [Power BI and Tableau](data-feed.md) | Connecting BI tools, the shared schema, feed keys |
| [Development](development.md) | Local setup, configuration, tests, project layout, limitations |
| [API](api.md) | Every HTTP endpoint and who may call it |

## A quick tour

| An agent waiting for approval | Dashboard |
|---|---|
| ![A run paused on an approval card](images/approval.png) | ![Agents dashboard](images/dashboard.png) |
| **Integrations** | **MCP servers** |
| ![Integrations grouped into Accounting, CRM and Other](images/integrations.png) | ![An MCP server with its tools](images/mcp.png) |
| **Settings** | **Dark mode** |
| ![Settings page](images/settings.png) | ![Dashboard in dark mode](images/dark.png) |
