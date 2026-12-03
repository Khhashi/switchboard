# MCP servers: connect anything

Switchboard's built-in integrations cover accounting, CRM and a few developer tools. To build any other kind of agent (support, HR, sales, research, operations) connect an **MCP server**.

MCP, the [Model Context Protocol](https://modelcontextprotocol.io), is an open standard for giving AI agents tools. Thousands of services publish an MCP server: email, calendars, documents, ticket systems, databases, search. Once a server is added, its tools appear in the agent editor next to the built-in ones.

![The MCP servers section on the Integrations page](images/mcp.png)

## Add a server

1. Go to **Integrations → MCP servers → Add MCP server** (admins only).
2. Give it a name (it becomes the tool prefix, for example `helpdesk` → `mcp_helpdesk__create_ticket`).
3. Paste the server URL. It must be `https://`.
4. If the server needs a key, paste the whole header value, for example `Bearer abc123`. It is encrypted and never shown again.
5. Switchboard connects, asks for the tool list and saves it. Open an agent → **Configure** to enable the tools.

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
- No OAuth sign-in flow: servers that need OAuth must accept a token you paste as a header.
- Tool arguments are checked by the MCP server, not by Switchboard (Switchboard only caps their size).
