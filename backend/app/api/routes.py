from __future__ import annotations

import contextlib
import uuid
from datetime import datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import Admin, Approver, Me, Principal, audit, csrf_guard
from app.config import Settings, get_settings
from app.core.crypto import CredentialError, decrypt, encrypt, hint
from app.core.notify import notify_approval
from app.core.ratelimit import RateLimiter
from app.core.ssrf import UnsafeURL, validate_base_url
from app.db import Agent, Connection, McpServer, Organization, Run, get_db, sessions
from app.llm.anthropic_llm import AnthropicLLM
from app.llm.base import LLM
from app.llm.demo_llm import DemoLLM
from app.mcp.catalog import mcp_integrations, tool_catalog
from app.mcp.oauth import OAuthError, server_authorization
from app.runtime.engine import AgentEngine
from app.tools.base import ToolContext, ToolError
from app.tools.registry import INTEGRATIONS

router = APIRouter(prefix="/api", dependencies=[Depends(csrf_guard)])
DB = Annotated[Session, Depends(get_db)]

# Test hooks: replaced in tests to avoid network access.
TOOL_TRANSPORT: httpx.BaseTransport | None = None
NOTIFY_TRANSPORT: httpx.BaseTransport | None = None  # tests replace this


def make_llm(settings: Settings) -> LLM:
    return AnthropicLLM(settings) if settings.ai_enabled else DemoLLM()


_run_limiter: RateLimiter | None = None


def _limiter(s: Settings) -> RateLimiter:
    global _run_limiter
    if _run_limiter is None:
        _run_limiter = RateLimiter(s.runs_per_minute)
    return _run_limiter


def _uuid(v: str) -> str:
    try:
        return str(uuid.UUID(v))
    except ValueError as exc:
        raise HTTPException(404, "Not found") from exc


def context_loader(db: Session, settings: Settings, org_id: str):  # type: ignore[no-untyped-def]
    def load(integration_id: str) -> ToolContext | None:
        if integration_id.startswith("mcp:"):
            server = db.get(McpServer, integration_id[4:])
            if not server or server.org_id != org_id:
                return None
            try:
                auth = server_authorization(db, settings, server, TOOL_TRANSPORT)
            except OAuthError:
                return None  # reported to the model as "not connected"
            # Both the header and the bare token are listed so either is redacted from tool output.
            creds = {"authorization": auth, "token": auth.split(" ", 1)[-1]} if auth else {}
            return ToolContext(settings, creds, {"url": server.url}, TOOL_TRANSPORT)
        integ = INTEGRATIONS[integration_id]
        if not integ.requires_connection:
            return ToolContext(settings, {}, {}, TOOL_TRANSPORT)
        conn = _conn(db, org_id, integration_id)
        if not conn:
            return None
        try:
            creds = decrypt(settings, conn.credentials_enc) if conn.credentials_enc else {}
        except CredentialError:
            return None

        def save(new: dict[str, Any], conn: Connection = conn) -> None:
            merged = {**decrypt(settings, conn.credentials_enc), **new} if conn.credentials_enc else dict(new)
            conn.credentials_enc = encrypt(settings, merged)
            conn.hints = {k: hint(v) for k, v in merged.items()}
            db.commit()

        return ToolContext(settings, creds, dict(conn.config), TOOL_TRANSPORT, save_credentials=save)

    return load


def _feed_changed(org_id: str) -> None:
    from app.api.feed import clear_cache  # late import avoids a cycle

    clear_cache(org_id)


def _conn(db: Session, org_id: str, integration_id: str) -> Connection | None:
    return db.scalars(select(Connection).where(Connection.org_id == org_id, Connection.integration_id == integration_id)).first()


# ============================================================== health / catalog
@router.get("/health")
def health(_: Me) -> dict[str, Any]:
    s = get_settings()
    return {
        "status": "ok",
        "ai_enabled": s.ai_enabled,
        "mode": "claude" if s.ai_enabled else "demo",
        "models": s.allowed_models,
        "default_model": s.default_model,
        "encryption_key_configured": bool(s.app_secret_key),
        "limits": {
            "max_steps": s.max_steps_limit,
            "run_timeout_seconds": s.run_timeout_seconds,
            "max_tool_output_chars": s.max_tool_output_chars,
            "runs_per_minute": s.runs_per_minute,
        },
    }


@router.get("/integrations")
def list_integrations(db: DB, p: Me) -> list[dict[str, Any]]:
    conns = {c.integration_id: c for c in db.scalars(select(Connection).where(Connection.org_id == p.org.id)).all()}
    out = []
    for integ in INTEGRATIONS.values():
        c = conns.get(integ.id)
        out.append(
            {
                "id": integ.id,
                "name": integ.name,
                "description": integ.description,
                "docs_url": integ.docs_url,
                "category": integ.category,
                "feeds": sorted(integ.feeds),
                "requires_connection": integ.requires_connection,
                "connected": (not integ.requires_connection) or c is not None,
                "connection": None
                if not c
                else {
                    "identity": c.identity,
                    "verified": c.verified,
                    "hints": c.hints,
                    "config": c.config,
                    "created_at": c.created_at.isoformat(),
                },
                "credential_fields": [vars(f) for f in integ.credential_fields],
                "config_fields": [vars(f) for f in integ.config_fields],
                "tools": [
                    {"name": t.name, "description": t.description, "writes": t.writes, "input_schema": t.schema()} for t in integ.tools
                ],
            }
        )
    for integ in mcp_integrations(db, p.org.id):  # MCP servers show up as integrations too
        out.append(
            {
                "id": integ.id,
                "name": integ.name,
                "description": integ.description,
                "docs_url": "",
                "category": "mcp",
                "feeds": [],
                "requires_connection": True,
                "connected": True,
                "connection": None,
                "credential_fields": [],
                "config_fields": [],
                "tools": [
                    {"name": t.name, "description": t.description, "writes": t.writes, "input_schema": t.schema()} for t in integ.tools
                ],
            }
        )
    return out


class ConnectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    credentials: dict[str, str] = Field(default_factory=dict)
    config: dict[str, str] = Field(default_factory=dict)


@router.put("/integrations/{integration_id}/connection")
def connect(integration_id: str, body: ConnectBody, db: DB, p: Admin) -> dict[str, Any]:
    s = get_settings()
    integ = INTEGRATIONS.get(integration_id)
    if not integ or not integ.requires_connection:
        raise HTTPException(404, "Unknown integration")
    allowed_c = {f.key for f in integ.credential_fields}
    allowed_k = {f.key for f in integ.config_fields}
    if set(body.credentials) - allowed_c or set(body.config) - allowed_k:
        raise HTTPException(422, "Unknown credential or config field")
    if any(len(v) > 8000 for v in body.credentials.values()) or any(len(v) > 2000 for v in body.config.values()):
        raise HTTPException(422, "Value too long")
    config = {k: v.strip() for k, v in body.config.items() if v.strip()}
    for f in integ.config_fields:
        if f.options and config.get(f.key, f.options[0]) not in f.options:
            raise HTTPException(422, f"{f.label} must be one of: {', '.join(f.options)}")
        if f.options and f.key not in config:
            config[f.key] = f.options[0]
    if integration_id == "http_api":
        try:
            config["base_url"] = validate_base_url(config.get("base_url", ""))
        except UnsafeURL as exc:
            raise HTTPException(422, f"Base URL rejected: {exc}") from exc
    creds = {k: v.strip() for k, v in body.credentials.items() if v.strip()}
    existing = _conn(db, p.org.id, integration_id)
    if existing and existing.credentials_enc:  # keep previously stored secrets that were not re-entered
        with contextlib.suppress(CredentialError):
            creds = {**decrypt(s, existing.credentials_enc), **creds}
    required = [f.key for f in integ.credential_fields if not f.optional and "optional" not in f.label.lower()]
    if any(k not in creds for k in required):
        raise HTTPException(422, "Missing required credentials")
    conn = existing or Connection(org_id=p.org.id, integration_id=integration_id)
    conn.credentials_enc = encrypt(s, creds) if creds else ""
    conn.config = config
    conn.hints = {k: hint(v) for k, v in creds.items()}
    identity, verified, message = _verify(integ.id, s, creds, config)
    conn.identity, conn.verified = identity, verified
    if not existing:
        db.add(conn)
    audit(db, p, "integration.connected" if not existing else "integration.updated", integ.name)
    db.commit()
    _feed_changed(p.org.id)
    return {"connected": True, "verified": verified, "identity": identity, "message": message}


def _verify(integration_id: str, s: Settings, creds: dict[str, Any], config: dict[str, Any]) -> tuple[str, bool, str]:
    integ = INTEGRATIONS[integration_id]
    if not integ.verify:
        return "", False, "Saved"
    try:
        identity = integ.verify(ToolContext(s, creds, config, TOOL_TRANSPORT))
        return identity[:200], True, f"Verified as {identity}"
    except ToolError as exc:
        return "", False, f"Saved, but verification failed: {exc}"
    except httpx.HTTPError as exc:
        return "", False, f"Saved, but the service could not be reached ({type(exc).__name__})"


@router.post("/integrations/{integration_id}/test")
def test_connection(integration_id: str, db: DB, p: Admin) -> dict[str, Any]:
    s = get_settings()
    if integration_id not in INTEGRATIONS:
        raise HTTPException(404, "Unknown integration")
    conn = _conn(db, p.org.id, integration_id)
    if not conn:
        raise HTTPException(404, "Not connected")
    try:
        creds = decrypt(s, conn.credentials_enc) if conn.credentials_enc else {}
    except CredentialError as exc:
        raise HTTPException(409, str(exc)) from exc
    identity, verified, message = _verify(integration_id, s, creds, conn.config)
    conn.identity, conn.verified = identity or conn.identity, verified
    db.commit()
    return {"verified": verified, "identity": conn.identity, "message": message}


@router.delete("/integrations/{integration_id}/connection", status_code=204)
def disconnect(integration_id: str, db: DB, p: Admin) -> None:
    conn = _conn(db, p.org.id, integration_id)
    if conn:
        db.delete(conn)
        audit(db, p, "integration.disconnected", INTEGRATIONS[integration_id].name if integration_id in INTEGRATIONS else integration_id)
        db.commit()
        _feed_changed(p.org.id)


# ============================================================== agents
class AgentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=500)
    instructions: str = Field("", max_length=8000)
    model: str
    tools: list[str] = Field(default_factory=list, max_length=40)
    auto_approve: list[str] = Field(default_factory=list, max_length=40)
    max_steps: int = Field(8, ge=1, le=50)

    @field_validator("tools", "auto_approve")
    @classmethod
    def unique_tools(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    description: str
    instructions: str
    model: str
    tools: list[str]
    auto_approve: list[str]
    max_steps: int
    created_at: datetime
    updated_at: datetime


def _apply(agent: Agent, body: AgentBody, s: Settings, db: Session) -> None:
    if body.model not in s.allowed_models:
        raise HTTPException(422, f"Model must be one of: {', '.join(s.allowed_models)}")
    catalog = tool_catalog(db, agent.org_id)
    unknown = [t for t in body.tools if t not in catalog]
    if unknown:
        raise HTTPException(422, f"Unknown tools: {', '.join(unknown[:5])}")
    bad = [t for t in body.auto_approve if t not in body.tools or not catalog[t][1].writes]
    if bad:
        raise HTTPException(422, "auto_approve may only contain enabled write tools")
    agent.name, agent.description, agent.instructions = body.name.strip(), body.description, body.instructions
    agent.model, agent.tools, agent.auto_approve = body.model, body.tools, body.auto_approve
    agent.max_steps = min(body.max_steps, s.max_steps_limit)


@router.get("/agents", response_model=list[AgentOut])
def list_agents(db: DB, p: Me) -> list[Agent]:
    return list(db.scalars(select(Agent).where(Agent.org_id == p.org.id).order_by(Agent.created_at)).all())


@router.post("/agents", response_model=AgentOut, status_code=201)
def create_agent(body: AgentBody, db: DB, p: Admin) -> Agent:
    agent = Agent(org_id=p.org.id)
    _apply(agent, body, get_settings(), db)
    db.add(agent)
    audit(db, p, "agent.created", agent.name)
    db.commit()
    return agent


def _agent(db: Session, p: Principal, agent_id: str) -> Agent:
    a = db.get(Agent, _uuid(agent_id))
    if not a or a.org_id != p.org.id:
        raise HTTPException(404, "Not found")
    return a


@router.get("/agents/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, db: DB, p: Me) -> Agent:
    return _agent(db, p, agent_id)


@router.put("/agents/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: str, body: AgentBody, db: DB, p: Admin) -> Agent:
    a = _agent(db, p, agent_id)
    _apply(a, body, get_settings(), db)
    audit(db, p, "agent.updated", a.name)
    db.commit()
    return a


@router.delete("/agents/{agent_id}", status_code=204)
def delete_agent(agent_id: str, db: DB, p: Admin) -> None:
    a = _agent(db, p, agent_id)
    for r in db.scalars(select(Run).where(Run.agent_id == a.id)).all():
        db.delete(r)
    audit(db, p, "agent.deleted", a.name)
    db.delete(a)
    db.commit()


# ============================================================== runs
class RunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input: str = Field(min_length=1, max_length=8000)
    parent_run_id: str | None = None


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decisions: dict[str, bool]


RUN_FIELDS = (
    "id",
    "agent_id",
    "started_by",
    "parent_run_id",
    "status",
    "input",
    "output",
    "steps",
    "model",
    "is_demo",
    "tainted",
    "llm_calls",
    "input_tokens",
    "output_tokens",
    "error",
)


def run_out(r: Run, include_steps: bool = True) -> dict[str, Any]:
    d = {k: getattr(r, k) for k in RUN_FIELDS if include_steps or k != "steps"}
    d["pending"] = [{"id": c["id"], "name": c["name"], "input": c["input"], "writes": True} for c in r.pending.get("calls", [])]
    d["created_at"] = r.created_at.isoformat()
    d["finished_at"] = r.finished_at.isoformat() if r.finished_at else None
    return d


def _drive(run_id: str, decisions: dict[str, bool] | None = None, decided_by: str = "") -> None:
    """Background worker: (optionally) apply decisions, then continue the agent loop."""
    s = get_settings()
    with sessions()() as db:
        run = db.get(Run, run_id)
        agent = db.get(Agent, run.agent_id) if run else None
        if not run or not agent:
            return
        engine = AgentEngine(s, make_llm(s), context_loader(db, s, run.org_id), tool_catalog(db, run.org_id))
        try:
            if decisions is not None:
                engine.resume(db, agent, run, decisions, decided_by)
            engine.loop(db, agent, run)
        except Exception as exc:  # never leave a run stuck in "running"
            db.rollback()
            run.status, run.error = "failed", f"Internal error: {type(exc).__name__}"
            db.commit()
            return
        if run.status == "awaiting_approval":
            org = db.get(Organization, run.org_id)
            if org and org.notify_url:
                notify_approval(
                    s,
                    url=org.notify_url,
                    fmt=org.notify_format,
                    org_name=org.name,
                    agent_name=agent.name,
                    run_id=run.id,
                    tools=[c["name"] for c in run.pending.get("calls", [])],
                    transport=NOTIFY_TRANSPORT,
                )


@router.post("/agents/{agent_id}/runs", status_code=202)
def start_run(agent_id: str, body: RunBody, background: BackgroundTasks, db: DB, p: Me) -> dict[str, Any]:
    s = get_settings()
    agent = _agent(db, p, agent_id)
    if not _limiter(s).allow(p.user.id):
        raise HTTPException(429, "Too many runs. Try again in a minute")
    parent = None
    if body.parent_run_id:
        parent = db.get(Run, _uuid(body.parent_run_id))
        if not parent or parent.agent_id != agent.id or parent.org_id != p.org.id:
            raise HTTPException(404, "Parent run not found")
    engine = AgentEngine(s, make_llm(s), context_loader(db, s, p.org.id), tool_catalog(db, p.org.id))
    run = engine.start(db, agent, body.input.strip(), parent, started_by=p.user.id)
    background.add_task(_drive, run.id)
    return run_out(run)


@router.get("/runs")
def list_runs(db: DB, p: Me, agent_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    q = select(Run).where(Run.org_id == p.org.id).order_by(Run.created_at.desc()).limit(max(1, min(limit, 200)))
    if agent_id:
        q = q.where(Run.agent_id == _uuid(agent_id))
    return [run_out(r, include_steps=False) for r in db.scalars(q).all()]


def _run(db: Session, p: Principal, run_id: str) -> Run:
    r = db.get(Run, _uuid(run_id))
    if not r or r.org_id != p.org.id:
        raise HTTPException(404, "Not found")
    return r


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: DB, p: Me) -> dict[str, Any]:
    return run_out(_run(db, p, run_id))


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: str, db: DB, p: Admin) -> None:
    r = _run(db, p, run_id)
    db.delete(r)
    audit(db, p, "run.deleted", r.id)
    db.commit()


@router.post("/runs/{run_id}/decisions", status_code=202)
def decide(run_id: str, body: DecisionBody, background: BackgroundTasks, db: DB, p: Approver) -> dict[str, Any]:
    r = _run(db, p, run_id)
    if r.status != "awaiting_approval":
        raise HTTPException(409, "Run is not awaiting approval")
    ids = {c["id"] for c in r.pending.get("calls", [])}
    if set(body.decisions) != ids:
        raise HTTPException(422, "Provide a decision for every pending action")
    names = {c["id"]: c["name"] for c in r.pending.get("calls", [])}
    for cid, ok in body.decisions.items():
        audit(db, p, "action.approved" if ok else "action.rejected", f"{names[cid]} (run {r.id[:8]})")
    db.commit()
    background.add_task(_drive, r.id, body.decisions, p.user.email)
    return run_out(r)


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, db: DB, p: Approver) -> dict[str, Any]:
    r = _run(db, p, run_id)
    if r.status != "awaiting_approval":
        raise HTTPException(409, "Only runs awaiting approval can be cancelled")
    r.status, r.pending, r.error = "cancelled", {}, f"Cancelled by {p.user.email}"
    audit(db, p, "run.cancelled", r.id[:8])
    db.commit()
    return run_out(r)
