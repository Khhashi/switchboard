# HTTP API

All endpoints are under `/api`. In normal use the browser calls them through the frontend's same-origin proxy, which only forwards the paths listed here.

**Authentication:** a session cookie (`sb_session`, HttpOnly), set by sign-in, setup or accepting an invite. The data feed instead uses a feed key with HTTP Basic.

**CSRF:** every request that is not `GET` must send `X-Requested-With: switchboard`, otherwise it gets `403` before the body is read.

**Roles:** `member` < `approver` < `admin`. A higher role can do everything a lower one can. Anything belonging to another organisation answers `404`.

When you run the backend locally, interactive docs with request and response schemas are at http://localhost:8000/docs.

## Accounts

| Method | Path | Who | Does |
|---|---|---|---|
| GET | `/auth/state` | anyone | Whether setup is needed, whether a setup token is required, password minimum |
| POST | `/auth/setup` | anyone, once | Create the first organisation and its admin (needs `setup_token` in production) |
| POST | `/auth/login` | anyone | Sign in (rate-limited) |
| POST | `/auth/logout` | signed in | Sign out and revoke the session |
| GET | `/auth/me` | signed in | Current user, organisation and role |
| PUT | `/auth/password` | signed in | Change password; signs out other sessions |
| GET | `/auth/invite?token=` | anyone | Look up an invite link |
| POST | `/auth/accept-invite` | anyone with a valid link | Create the account and join |

## Organisation

| Method | Path | Who | Does |
|---|---|---|---|
| GET | `/org/members` | member | Members (and pending invites for admins) |
| POST | `/org/invites` | admin | Create a one-time invite link (token returned once) |
| DELETE | `/org/invites/{id}` | admin | Revoke an invite |
| PUT | `/org/members/{user_id}` | admin | Change a role (the last admin can't be demoted) |
| DELETE | `/org/members/{user_id}` | admin | Remove a member and sign them out |
| PUT | `/org` | admin | Name and run-log retention (days) |
| GET | `/org/notifications` | admin | Approval notifications: on/off, format, webhook host (never the URL) |
| PUT | `/org/notifications` | admin | `{url?, format, enabled}`. Format is `slack`, `discord`, `ntfy` or `json`. Omit `url` to keep the saved one; `enabled: false` deletes it |
| POST | `/org/notifications/test` | admin | Send a test message (502 with the reason if it fails) |
| GET | `/org/audit` | admin | Audit log |
| DELETE | `/org/runs` | admin | Delete every run log |
| GET | `/org/feed-keys` | admin | Feed keys (never the key itself) and table names |
| POST | `/org/feed-keys` | admin | Create a feed key (returned once) |
| DELETE | `/org/feed-keys/{id}` | admin | Revoke a feed key |

## Agents and runs

| Method | Path | Who | Does |
|---|---|---|---|
| GET | `/health` | member | Model mode, default model, limits, whether an encryption key is set |
| GET | `/agents` | member | List agents |
| POST | `/agents` | admin | Create an agent |
| GET | `/agents/{id}` | member | One agent |
| PUT | `/agents/{id}` | admin | Update an agent |
| DELETE | `/agents/{id}` | admin | Delete an agent and its runs |
| POST | `/agents/{id}/runs` | member | Start a run (`{"input": "...", "parent_run_id": optional}`); returns `202` and the run runs in the background |
| GET | `/runs?agent_id=&limit=` | member | Recent runs |
| GET | `/runs/{id}` | member | Full trace: steps, pending actions, tokens, status |
| POST | `/runs/{id}/decisions` | approver | `{"decisions": {"<tool_use_id>": true or false}}` for every pending action |
| POST | `/runs/{id}/cancel` | approver | Cancel a run that is running or waiting |
| DELETE | `/runs/{id}` | admin | Delete one run log |

## Integrations

| Method | Path | Who | Does |
|---|---|---|---|
| GET | `/integrations` | member | Every integration, its tools and fields, and whether it is connected (hints only, never secrets) |
| PUT | `/integrations/{id}/connection` | admin | Save credentials and config (`{"credentials": {...}, "config": {...}}`); verifies when possible |
| POST | `/integrations/{id}/test` | admin | Test the stored connection |
| DELETE | `/integrations/{id}/connection` | admin | Disconnect and delete the stored credentials |

MCP servers also appear in `GET /integrations`, with `id` `mcp:<server id>` and `category` `mcp`.

## MCP servers

| Method | Path | Who | Does |
|---|---|---|---|
| GET | `/mcp-servers` | member | Connected servers and their saved tools (never the key, only a hint) |
| POST | `/mcp-servers` | admin | `{name, url, authorization?}`. Connects, fetches the tool list and saves it. `422` for a refused URL, `502` if the server can't be reached or says no; nothing is saved then. With `{"oauth": true, client_id?, client_secret?}` it sets up sign-in instead and returns `authorize_url` for the browser |
| POST | `/mcp-servers/{id}/connect` | admin | Start sign-in again for an OAuth server; returns `authorize_url` |
| GET | `/mcp-oauth/callback?state&code` | admin who started the sign-in | Where the service sends the browser back. Exchanges the code, fetches tools and redirects to `/app/integrations?mcp=connected` (or `mcp=error&detail=…`) |
| POST | `/mcp-servers/{id}/refresh` | admin | Fetch the tool list again; removed tools are taken off every agent |
| DELETE | `/mcp-servers/{id}` | admin | Remove the server and its tools from every agent |

## Data feed

Authenticate with HTTP Basic: any user name, the feed key (`sbf_…`) as password. See [data-feed.md](data-feed.md).

| Method | Path | Does |
|---|---|---|
| GET | `/feed/odata` | OData service document |
| GET | `/feed/odata/$metadata` | OData v4 metadata (XML) |
| GET | `/feed/odata/{Table}` | Rows as OData JSON; supports `$top`, `$skip`, `$count=true` |
| GET | `/feed/csv/{Table}.csv` | The same rows as CSV |

Tables: `Customers`, `Invoices`, `Deals`, `Runs`, `Approvals`, `Sources`.

## Errors

Errors are JSON: `{"detail": "Readable message"}`. Common codes: `401` sign in (or feed key) required, `403` wrong role or missing CSRF header, `404` not found or another organisation's, `409` conflict (for example the last admin), `422` invalid input, `429` rate limited.
