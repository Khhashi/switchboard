# Integrations

Admins connect systems under **Integrations** in the app. Credentials are encrypted on the server and never sent back to the browser; you only ever see a hint. **Test connection** calls the system and shows who you are connected as. Tools marked ✍︎ change data and wait for approval unless an agent explicitly auto-approves them.

> **Need a system that isn't listed?** Connect it as an [MCP server](mcp.md) instead of writing code. Email, documents, ticket systems, databases and thousands of other services publish one.

> None of the integrations below have been tested against live accounts yet. They follow each provider's public API documentation and are tested against simulated responses. Expect to adjust a detail the first time you connect a real account, and please report what you find.

## Accounting

### Tripletex

| | |
|---|---|
| Tools | `tripletex_list_customers`, `tripletex_list_invoices`, ✍︎ `tripletex_create_customer` |
| You need | A **consumer token** (issued by Tripletex to your integration; test accounts get one by e-mail) and an **employee token** (Tripletex → your profile → API access → New token) |
| Environment | `production` (tripletex.no) or `test` (api-test.tripletex.tech) |
| How it signs in | The two tokens are exchanged for a session token (`PUT /token/session/:create`), sent as HTTP Basic with user `0`. Cached for 6 hours. |

The easiest system to try for real: Tripletex test accounts are free.

### Fiken

| | |
|---|---|
| Tools | `fiken_list_contacts`, `fiken_list_invoices`, ✍︎ `fiken_create_contact` |
| You need | A **personal API token** (Fiken → Innstillinger → API; the API is a paid add-on) and the **company slug** (from `fiken.no/foretak/<slug>/`) |
| Notes | Amounts come from Fiken in øre and are converted to kroner. Personal tokens are for your own company; serving other companies requires an OAuth app registered with Fiken. |

### PowerOffice Go (read-only)

| | |
|---|---|
| Tools | `poweroffice_list_customers`, `poweroffice_list_invoices` |
| You need | **Application key**, **client key** and **subscription key** from PowerOffice's developer portal (partner access) |
| Environment | `production` or `demo` |
| How it signs in | Client credentials: Basic `application_key:client_key` plus the subscription key header, giving a 20-minute access token. |

### Visma eAccounting (read-only)

| | |
|---|---|
| Tools | `visma_list_customers`, `visma_list_invoices` |
| You need | **Client ID** and **client secret** from Visma, and a **refresh token** from a one-time consent with scopes `ea:api offline_access ea:sales` |
| How it signs in | The refresh token is exchanged for 1-hour access tokens. Visma returns a new refresh token each time; Switchboard saves it (encrypted) automatically. If it is ever rejected, do the consent again and paste the new token. |

### Unimicro / DNB Regnskap (read-only)

Also covers Eika Regnskap and Azets Complete, which run on the same platform.

| | |
|---|---|
| Tools | `unimicro_list_customers`, `unimicro_list_invoices` |
| You need | A **server client ID** and the **private key** of the certificate you uploaded to it (PEM; you may paste the certificate after the key), plus the **CompanyKey** (a GUID) of the company to read |
| System | `unimicro`, `unimicro-smb`, `dnb-regnskap`, `eika-regnskap`, `azets-complete` or `test` |
| How it signs in | Switchboard signs a short-lived RS256 JWT with your key and exchanges it for an access token (scope `AppFramework`) at the identity server, which is discovered from the system and must be on a known Unimicro-family domain. |

### Demo accounting

`demo_list_customers`, `demo_list_invoices`. Eight customers and 120 invoices of fixed sample data, every row labelled `Source = Demo`. Needs nothing. It feeds Power BI and Tableau only until a real accounting or CRM system is connected.

## CRM

### HubSpot

| | |
|---|---|
| Tools | `hubspot_search_contacts`, `hubspot_list_deals`, ✍︎ `hubspot_create_contact` |
| You need | A **private app access token** (HubSpot → Settings → Integrations → Private apps) with scopes `crm.objects.contacts.read`, `crm.objects.contacts.write` (only for creating) and `crm.objects.deals.read` |

## Other

| Integration | Tools | You need |
|---|---|---|
| Built-in | `get_current_time`, `calculator` (safe expression evaluator, no `eval`) | nothing |
| Weather | `weather_forecast` (Open-Meteo) | nothing |
| GitHub | `github_list_issues`, `github_get_issue`, `github_search_repositories`, ✍︎ `github_create_issue`, ✍︎ `github_comment_on_issue` | fine-grained personal access token (Issues: read, and write only if agents may create issues) |
| Slack | `slack_list_channels`, `slack_channel_history`, ✍︎ `slack_post_message` | bot token with `channels:read`, `channels:history`, `chat:write`; optional list of channels the bot may post to |
| Custom REST API | `http_get`, ✍︎ `http_post` | an https base URL, optional API key and header name, optional list of allowed path prefixes |

## Writing your own integration

This is the best way to learn how the agent side works. An integration is one file in `backend/app/tools/`.

### 1. Describe each tool's input

The Pydantic model is both the JSON schema Claude sees and the validation that runs before your code. Field descriptions become hints for the model.

```python
from pydantic import BaseModel, Field

class OrdersInput(BaseModel):
    status: str = Field("open", pattern=r"^(open|shipped|cancelled)$", description="Order status to list")
    limit: int = Field(20, ge=1, le=100)
```

### 2. Write the function

It receives a `ToolContext` with only this integration's credentials and config, and an HTTP client builder with timeouts. Return plain data; `check_response` turns HTTP errors into readable messages for the model.

```python
from app.tools.base import ToolContext, check_response

API = "https://api.example-shop.no/v1"

def list_orders(ctx: ToolContext, a: OrdersInput) -> list[dict]:
    with ctx.client(API, {"Authorization": f"Bearer {ctx.credentials['api_key']}"}) as c:
        data = check_response(c.get("/orders", params={"status": a.status, "limit": a.limit}), "Example Shop")
    return [{"id": o["id"], "customer": o["customer_name"], "total": o["total"]} for o in data["orders"]]
```

Keep the output small: return the fields the model needs, not the whole response. Output is capped and redacted anyway.

### 3. Declare the integration

```python
from app.tools.base import CredentialField, Integration, Tool

EXAMPLE_SHOP = Integration(
    id="example_shop",
    name="Example Shop",
    description="List orders.",
    category="general",                      # accounting | crm | general
    credential_fields=[CredentialField("api_key", "API key", help="Shop → Settings → API")],
    tools=[
        Tool("shop_list_orders", "List orders in the shop.", OrdersInput, list_orders),
        # Tool(..., writes=True) for anything that changes data: it will wait for approval
    ],
)
```

Optional extras: `verify=fn` returns who you're connected as (for **Test connection**), and `feeds={"Customers": fn, "Invoices": fn}` adds your rows to the Power BI / Tableau feed using `customer_row()` and `invoice_row()` from `base.py`.

### 4. Register and test

Add it to `INTEGRATIONS` in `backend/app/tools/registry.py`, and give it a colour in `frontend/src/lib/cables.ts`. Then write a test against a simulated API, so it runs without the network:

```python
import httpx
from app.tools.base import ToolContext
from app.tools.example_shop import OrdersInput, list_orders

def test_list_orders(settings):
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["authorization"] == "Bearer k"
        return httpx.Response(200, json={"orders": [{"id": 1, "customer_name": "Kari", "total": 499}]})

    ctx = ToolContext(settings, {"api_key": "k"}, {}, httpx.MockTransport(handler))
    assert list_orders(ctx, OrdersInput())[0]["customer"] == "Kari"
```

`backend/tests/test_accounting.py` has complete examples, including token flows.
