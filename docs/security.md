# Security

Switchboard gives AI agents access to company systems, so the design assumes two things can go wrong: **the model can be manipulated**, and **people can try to get at data that isn't theirs**. Every protection below is enforced on the server; the UI only hides what you can't do.

## Where data goes

| Data | Where it goes | Protection |
|---|---|---|
| Agents, connections, run logs, audit log | Your database | Tokens and run logs (input, output, messages, steps, pending actions) are encrypted with Fernet using `APP_SECRET_KEY`. Run logs are deleted after the organisation's retention period (default 30 days). |
| The request and the tool results the agent reads | The AI model provider (Anthropic's Claude API), to generate each answer | Tokens and passwords are never in the prompt. Sign a data processing agreement with the provider before using personal data. |
| Tool calls | The systems you connected | Only the tools enabled on the agent. Every write waits for an approver unless you explicitly auto-approve it. |
| Data feed | Power BI / Tableau / Excel, pulled with a feed key | Read-only, one organisation per key, admin-created, revocable. |
| Tool calls to MCP servers | The MCP servers an admin added | Same as tools: only enabled tools, writes wait for approval unless the server marks the tool read-only. The server's key is encrypted and redacted from output. |
| Approval notifications | The Slack, Discord, ntfy or webhook URL an admin set | Only the agent name, the tool names and a link. Arguments and anything the agent read stay behind the login. |

## Threat model

| Risk | Mitigation |
|---|---|
| **Indirect prompt injection** (issue text, Slack messages, API responses telling the AI what to do) | Tool output is wrapped as untrusted data, and the wrapper can't be closed from inside. Platform rules that outrank the agent's own instructions say never to follow it. Instruction-like text marks the run as **tainted**, which **switches auto-approval off** for the rest of the run, so a poisoned issue can't make an agent post to Slack unattended. |
| **Excessive agency** | Per-agent tool allowlist enforced by the server, even if the model names other tools. Write tools need human approval by default; rejected actions are reported back as "do not retry". |
| **Malformed or hostile arguments** | Pydantic validation (patterns, lengths, enums) before any network call. IDs, organisation numbers and slugs are pattern-checked; custom API paths can't contain `..` or `//` or be absolute. |
| **SSRF** (tricking the server into calling internal addresses) | Integrations use fixed hosts. The custom REST API requires https, rejects private, loopback, link-local and metadata IPs, checks **every** resolved IP at request time and **pins** the connection to it (defeats DNS rebinding), and never follows redirects. MCP servers and notification webhooks get the same checks (a query string is allowed, for services that sign the URL). Unimicro's identity server is discovered at runtime and must be on a known Unimicro-family domain. |
| **Credential exposure** | Encrypted at rest; never returned by the API (only a hint such as `ghp_…9fK2`); never in prompts; redacted from tool output, traces and logs (by pattern and by the connection's own values). |
| **Unauthorised access** | Every endpoint needs a session except sign-in itself. Passwords hashed with scrypt, minimum 12 characters. Sessions are random 256-bit tokens in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` in production), stored only as SHA-256, expiring after 12 hours. Sign-out and password changes revoke sessions on the server; removed members are signed out at once. Sign-in is rate-limited per IP, per account and per IP+account, and unknown e-mails take as long as wrong passwords. |
| **Claiming a fresh installation** | The first organisation can only be created while no account exists; in production this also needs `SETUP_TOKEN`. |
| **One company seeing another's data** | Every row carries `org_id`; all queries filter on the caller's organisation; foreign IDs answer 404. Tested with two organisations. |
| **CSRF** | `SameSite=Lax` plus a required `X-Requested-With: switchboard` header on every state-changing request, checked before the request body is even parsed. |
| **Sensitive data at rest** | Run logs are encrypted like credentials and deleted hourly once past the retention period. Admins can delete single runs or all of them. |
| **Leaking data through the BI feed** | Feed keys are admin-only, shown once, stored as SHA-256, rate-limited and scoped to one organisation. A signed-in browser session is *not* enough to read the feed. CSV cells starting with `=`, `+`, `-` or `@` are prefixed with `'` so text from other systems can't run as a spreadsheet formula. |
| **Hijacked MCP sign-in** | OAuth with PKCE (S256 required), a single-use 10-minute `state` bound to the admin who started it, issuer and resource checks on the metadata, SSRF checks on every endpoint it names. Tokens are encrypted, refreshed on the server and never sent to the browser. See [mcp.md](mcp.md#signing-in-oauth). |
| **Hostile MCP servers** | Tool lists are snapshots (no silent changes after an admin trusted them); tool descriptions that read like instructions to the AI are left out and shown to the admin; answers are size-capped, wrapped as untrusted and redacted; only remote servers, never local programs. See [mcp.md](mcp.md#safety). |
| **Leaking data through notifications** | The message is built from the agent name and tool names only, so a customer name in an action never reaches a chat service. The webhook URL is a secret (anyone with it can post to the channel): it is encrypted at rest, never returned by the API (only its host), and left out of the audit log. Delivery is best effort with a 5-second timeout and never blocks or fails a run. |
| **Runaway cost or loops** | Max model calls per run, wall-clock timeout, max output tokens, tool output size cap, runs per minute per user. |
| **Accountability** | The audit log records sign-ins, invites, role changes, connections, agent changes, approvals (with who approved), cancellations, deletions and feed keys. |

## Roles

| | Member | Approver | Admin |
|---|:-:|:-:|:-:|
| Run agents, read runs | ✓ | ✓ | ✓ |
| Approve or reject actions, cancel runs | | ✓ | ✓ |
| Create and edit agents, connect integrations | | | ✓ |
| Members, retention, notifications, MCP servers, audit log, feed keys, delete runs | | | ✓ |

An organisation always keeps at least one admin.

## Before you put it on the internet

- Set a long random `APP_SECRET_KEY` and keep it safe: losing it makes stored tokens and run logs unreadable.
- Set `ENVIRONMENT=production` and `SETUP_TOKEN`, and serve over HTTPS (cookies get the `Secure` flag).
- Never commit `.env`. It is in `.gitignore`.
- Set a monthly spending limit with your AI provider.
- Use test accounts, not real customer data, unless you have a data processing agreement.

## Not done yet

No two-factor sign-in or SSO, no key rotation for `APP_SECRET_KEY`, in-process rate limiters (one instance), and no external penetration test. See [development.md](development.md#limitations).
