# MCP servers: connect anything

Switchboard's built-in integrations cover accounting, CRM and a few developer tools. To build any other kind of agent (support, HR, sales, research, operations) connect an **MCP server**.

MCP, the [Model Context Protocol](https://modelcontextprotocol.io), is an open standard for giving AI agents tools. Thousands of services publish an MCP server: email, calendars, documents, ticket systems, databases, search. Once a server is added, its tools appear in the agent editor next to the built-in ones.

![The MCP servers section on the Integrations page](images/mcp.png)

## Add a server

1. Go to **Integrations → MCP servers → Add MCP server** (admins only).
2. Give it a name (it becomes the tool prefix, for example `helpdesk` → `mcp_helpdesk__create_ticket`).
3. Paste the server URL. It must be `https://`.
4. Choose how the service lets you in:
   - **With a key:** paste the whole header value from the service's settings, for example `Bearer abc123`, or leave it empty for public servers. It is encrypted and never shown again.
   - **By signing in:** you're sent to the service's sign-in page, approve access, and come straight back. Use this for services such as Notion, Linear or Atlassian that don't hand out keys.
5. Switchboard asks for the tool list and saves it. Open an agent → **Configure** to enable the tools.

![Adding a server that uses sign-in](images/mcp-sign-in.png)

### Where does the key come from?

From the service that runs the MCP server, never from Switchboard. Look in its settings for *API*, *Developer* or *Tokens*, or in the documentation of its MCP server. Services that use sign-in need no key at all.

## Signing in (OAuth)

Switchboard follows the [MCP authorization spec](https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization):

```mermaid
sequenceDiagram
    actor Admin
    participant SB as Switchboard
    participant MCP as MCP server
    participant AS as Sign-in server
    Admin->>SB: Add server, "By signing in"
    SB->>MCP: initialize (no token)
    MCP-->>SB: 401 + where its metadata is
    SB->>MCP: protected resource metadata
    SB->>AS: authorization server metadata
    SB->>AS: register Switchboard (if no client ID was given)
    SB-->>Admin: go to the sign-in page (PKCE challenge, state, resource)
    Admin->>AS: sign in and approve
    AS-->>Admin: back to Switchboard with a code
    Admin->>SB: /api/mcp-oauth/callback?code&state
    SB->>AS: code + PKCE verifier → access and refresh token
    SB->>MCP: tools/list with the token
```

- **Tokens** are stored encrypted, never sent to the browser, and refreshed automatically a minute before they expire (one run at a time, so a rotating refresh token isn't used twice). If a refresh fails, the server shows **Not signed in** and tools report that it isn't connected until an admin clicks **Connect** again.
- **PKCE (S256)** is required; a sign-in server that doesn't support it is refused. The code can only be exchanged by Switchboard, which holds the verifier.
- **The `state`** is single-use, expires after 10 minutes and belongs to the admin who started the sign-in, so nobody else can finish it (or slip their own account in). Unfinished sign-ins are deleted by the hourly clean-up.
- **Every URL** the metadata points to gets the same SSRF checks as the server URL, and the metadata must name the right issuer and resource.
- **No client ID needed** for most services: Switchboard registers itself (dynamic client registration). If a service doesn't allow that, create an OAuth app in its developer settings with the redirect URL `<your APP_URL>/api/mcp-oauth/callback` and enter the client ID (and secret) under *Client ID*.

Each organisation can add up to 10 servers with up to 50 tools each.

## How approvals work

| The server says the tool is… | What happens |
|---|---|
| read-only (`readOnlyHint: true`) | Runs straight away, like any read tool |
| anything else, or nothing | **Waits for approval**, like every write in Switchboard |

You can still allow a write tool to run automatically for one agent (the *Auto* switch), and that is switched off again for the rest of a run if the run saw anything that looked like prompt injection.

## Safety

MCP servers are outside Switchboard, so their tools are handled with the same care as the systems behind the built-in integrations, and a bit more.

| Risk | What Switchboard does |
|---|---|
| **Tool poisoning:** a tool description that tries to instruct the AI ("ignore previous instructions…") | Descriptions are capped at 1,000 characters and checked when the server is added or refreshed. A tool that looks like it is giving orders is **left out** and shown to the admin with the reason. |
| **Rug pull:** a server changes what a tool claims to do after you trusted it | Agents use the tool list saved when the admin added or refreshed the server, never a live one. Refreshing is explicit and recorded in the audit log, with how many tools were added, removed or changed. Tools that disappear are taken off every agent. |
| **Hostile output** | Results are size-capped (2 MB per answer), wrapped as untrusted data, scanned for injection and redacted, exactly like built-in tools. |
| **Stolen sign-in** | PKCE, a single-use `state` bound to the admin, metadata checks (issuer and resource must match). Details above. |
| **Leaking the key** | The key is encrypted at rest, never returned by the API (only a hint like `Bear…1234`), and both the full header and the bare token are redacted from anything the server sends back. |
| **SSRF** (using the server URL to reach internal machines) | https only; private, loopback, link-local and metadata addresses are refused; the connection is pinned to the checked IP; redirects are never followed. |
| **Running code on the host** | Only remote servers are supported. Local "stdio" servers would mean Switchboard starting programs on its own machine. |
| **One company reaching another's server** | Servers belong to one organisation. Other organisations can't see them, call their tools or add them to an agent. |

## Try it locally

The official Python SDK makes a small server in a few lines:

```python
# server.py — pip install "mcp[cli]<2"
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

mcp = FastMCP("Helpdesk demo", host="127.0.0.1", port=8765)
tickets = [{"id": 1, "title": "VPN does not connect", "status": "open"}]

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_tickets(status: str = "open") -> list[dict]:
    """List helpdesk tickets with the given status."""
    return [t for t in tickets if t["status"] == status]

@mcp.tool()
def create_ticket(title: str) -> dict:
    """Create a helpdesk ticket."""
    ticket = {"id": len(tickets) + 1, "title": title, "status": "open"}
    tickets.append(ticket)
    return ticket

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
```

Run it with `python server.py`, start Switchboard with `MCP_ALLOW_PRIVATE_HOSTS=true` (development only: it is ignored when `ENVIRONMENT=production`) and add `http://127.0.0.1:8765/mcp`.

With the scripted demo model, name the tool in your message and add the arguments as JSON:

```
create_ticket {"title": "Printer on floor 3 is jammed"}
```

The run stops for approval; after you approve, the ticket exists on the server. With Claude, just ask in plain words.

## How it works

`app/mcp/client.py` speaks the Streamable HTTP transport (JSON-RPC 2.0 over POST, answers as JSON or Server-Sent Events, `Mcp-Session-Id` header). Every operation opens its own session: `initialize` → `notifications/initialized` → `tools/list` or `tools/call` → `DELETE`. `app/mcp/tools.py` turns the saved tool list into Switchboard `Tool` objects, and `app/mcp/catalog.py` merges them with the built-in tools for the engine. The sequence diagram is in [architecture.md](architecture.md#mcp-servers).

## Limits

- Tools only. MCP *resources* and *prompts* are not used yet.
- Sign-in is per organisation, not per person: everyone's agents use the admin's sign-in.
- Tool arguments are checked by the MCP server, not by Switchboard (Switchboard only caps their size).
