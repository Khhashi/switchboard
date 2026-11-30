"""Read-only data feed for Power BI, Tableau Desktop, Tableau Prep and Excel.

Two formats over the same data:
* OData v4 (JSON + XML $metadata) at /api/feed/odata — Power BI "OData feed", Tableau "OData",
  Excel "From OData Feed". Authentication: HTTP Basic, any username, the feed key as password.
* CSV at /api/feed/csv/<Set>.csv — for Tableau Prep or anything that reads text files.

Entity sets combine every connected accounting/CRM system into one schema (Source column says
where each row came from), plus Switchboard's own runs and approvals. The Demo sample ledger is
included only while no real accounting or CRM system is connected, so fake rows never mix with
real ones. External data is cached per organisation for 10 minutes to respect API limits.
"""

from __future__ import annotations

import base64
import csv
import io
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import Admin, audit
from app.config import get_settings
from app.core.passwords import new_token, token_hash
from app.core.ratelimit import RateLimiter
from app.db import Agent, Connection, FeedKey, Organization, Run, get_db, now
from app.tools.base import ToolError
from app.tools.registry import INTEGRATIONS

router = APIRouter(prefix="/api")
DB = Annotated[Session, Depends(get_db)]

S, D, DEC, B, DTO, I32, I64, DBL = (
    "Edm.String",
    "Edm.Date",
    "Edm.Decimal",
    "Edm.Boolean",
    "Edm.DateTimeOffset",
    "Edm.Int32",
    "Edm.Int64",
    "Edm.Double",
)
SETS: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "Customers": ("Customer", [("Id", S), ("Source", S), ("ExternalId", S), ("Name", S), ("Email", S), ("OrganizationNumber", S)]),
    "Invoices": (
        "Invoice",
        [
            ("Id", S),
            ("Source", S),
            ("ExternalId", S),
            ("InvoiceNumber", S),
            ("CustomerName", S),
            ("IssueDate", D),
            ("DueDate", D),
            ("Amount", DEC),
            ("Outstanding", DEC),
            ("Currency", S),
            ("Paid", B),
        ],
    ),  # fmt: skip
    "Deals": ("Deal", [("Id", S), ("Source", S), ("ExternalId", S), ("Name", S), ("Amount", DEC), ("Stage", S), ("CloseDate", D)]),
    "Runs": (
        "Run",
        [
            ("Id", S),
            ("Agent", S),
            ("Status", S),
            ("Model", S),
            ("IsDemo", B),
            ("CreatedAt", DTO),
            ("FinishedAt", DTO),
            ("DurationSeconds", DBL),
            ("InputTokens", I64),
            ("OutputTokens", I64),
            ("ToolCalls", I32),
            ("Approvals", I32),
            ("Rejections", I32),
        ],
    ),  # fmt: skip
    "Approvals": ("Approval", [("Id", S), ("RunId", S), ("Agent", S), ("Tool", S), ("Approved", B), ("By", S), ("At", DTO)]),
    "Sources": ("Source", [("Id", S), ("Name", S), ("Status", S), ("Rows", I32), ("Error", S), ("FetchedAt", DTO)]),
}
EXTERNAL = ("Customers", "Invoices", "Deals")
CACHE_SECONDS = 600
MAX_ROWS = 100_000

_cache: dict[str, tuple[float, dict[str, list[dict[str, Any]]], list[dict[str, Any]]]] = {}
_cache_lock = threading.Lock()
_limiter = RateLimiter(120, 60)


def clear_cache(org_id: str | None = None) -> None:
    with _cache_lock:
        if org_id:
            _cache.pop(org_id, None)
        else:
            _cache.clear()


# ------------------------------------------------------------------ auth
def _unauthorized(msg: str = "Feed key required") -> HTTPException:
    return HTTPException(401, msg, headers={"WWW-Authenticate": 'Basic realm="Switchboard data feed", charset="UTF-8"'})


def feed_org(request: Request, db: DB) -> Organization:
    header = request.headers.get("authorization", "")
    key = ""
    if header.lower().startswith("basic "):
        try:
            key = base64.b64decode(header[6:]).decode().split(":", 1)[1]
        except (ValueError, IndexError, UnicodeDecodeError):
            key = ""
    elif header.lower().startswith("bearer "):
        key = header[7:]
    if not key.startswith("sbf_") or len(key) > 100:
        raise _unauthorized()
    fk = db.scalars(select(FeedKey).where(FeedKey.key_hash == token_hash(key))).first()
    org = db.get(Organization, fk.org_id) if fk else None
    if not fk or not org:
        raise _unauthorized("Unknown or revoked feed key")
    if not _limiter.allow(fk.id):
        raise HTTPException(429, "Too many feed requests; try again in a minute")
    if not fk.last_used_at or fk.last_used_at < now() - timedelta(minutes=1):
        fk.last_used_at = now()
        db.commit()
    return org


Feed = Annotated[Organization, Depends(feed_org)]


# ------------------------------------------------------------------ data
def _external(db: Session, org_id: str) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    with _cache_lock:
        hit = _cache.get(org_id)
        if hit and hit[0] > time.monotonic():
            return hit[1], hit[2]
    from app.api.routes import context_loader  # late import: routes imports auth, not feed

    s = get_settings()
    load = context_loader(db, s, org_id)
    connected = {c.integration_id for c in db.scalars(select(Connection).where(Connection.org_id == org_id)).all()}
    real = [i for i in INTEGRATIONS.values() if i.feeds and i.requires_connection and i.id in connected]
    sources = real or [INTEGRATIONS["demo_ledger"]]
    data: dict[str, list[dict[str, Any]]] = {k: [] for k in EXTERNAL}
    status: list[dict[str, Any]] = []
    fetched = now().isoformat().replace("+00:00", "Z")
    for integ in sources:
        rows, error = 0, None
        ctx = load(integ.id)
        if ctx is None:
            error = "Stored credentials could not be read"
        else:
            for set_name, fn in integ.feeds.items():
                try:
                    got = fn(ctx)[:MAX_ROWS]
                except ToolError as exc:
                    error = str(exc)[:300]
                    continue
                except httpx.HTTPError as exc:
                    error = f"{integ.name} could not be reached ({type(exc).__name__})"
                    continue
                except Exception as exc:  # one broken source must not break the whole feed
                    error = f"Unexpected {type(exc).__name__}"
                    continue
                data.setdefault(set_name, []).extend(got)
                rows += len(got)
        status.append(
            {"Id": integ.id, "Name": integ.name, "Status": "error" if error else "ok", "Rows": rows, "Error": error, "FetchedAt": fetched}
        )
    with _cache_lock:
        _cache[org_id] = (time.monotonic() + CACHE_SECONDS, data, status)
    return data, status


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat().replace("+00:00", "Z") if dt else None


def _own(db: Session, org_id: str, set_name: str) -> list[dict[str, Any]]:
    agents = {a.id: a.name for a in db.scalars(select(Agent).where(Agent.org_id == org_id)).all()}
    runs = db.scalars(select(Run).where(Run.org_id == org_id).order_by(Run.created_at.desc()).limit(MAX_ROWS)).all()
    if set_name == "Runs":
        out = []
        for r in runs:
            approvals = [s for s in r.steps if s.get("type") == "approval"]
            out.append(
                {
                    "Id": r.id,
                    "Agent": agents.get(r.agent_id, "(deleted)"),
                    "Status": r.status,
                    "Model": r.model,
                    "IsDemo": r.is_demo,
                    "CreatedAt": _iso(r.created_at),
                    "FinishedAt": _iso(r.finished_at),
                    "DurationSeconds": round((r.finished_at - r.created_at).total_seconds(), 3) if r.finished_at else None,
                    "InputTokens": r.input_tokens,
                    "OutputTokens": r.output_tokens,
                    "ToolCalls": sum(1 for s in r.steps if s.get("type") == "tool_result"),
                    "Approvals": sum(1 for s in approvals if s.get("approved")),
                    "Rejections": sum(1 for s in approvals if not s.get("approved")),
                }
            )
        return out
    out = []
    for r in runs:
        for i, s in enumerate(x for x in r.steps if x.get("type") == "approval"):
            out.append(
                {
                    "Id": f"{r.id}:{i}",
                    "RunId": r.id,
                    "Agent": agents.get(r.agent_id, "(deleted)"),
                    "Tool": s.get("tool"),
                    "Approved": bool(s.get("approved")),
                    "By": s.get("by") or None,
                    "At": s.get("at"),
                }
            )
    return out


def rows_for(db: Session, org_id: str, set_name: str) -> list[dict[str, Any]]:
    if set_name in ("Runs", "Approvals"):
        return _own(db, org_id, set_name)
    data, status = _external(db, org_id)
    return status if set_name == "Sources" else data.get(set_name, [])


def _set(name: str) -> str:
    match = next((k for k in SETS if k.lower() == name.lower()), None)
    if not match:
        raise HTTPException(404, "Unknown entity set")
    return match


# ------------------------------------------------------------------ OData
def _root(request: Request) -> str:
    host = request.headers.get("x-forwarded-host", "")
    proto = request.headers.get("x-forwarded-proto", "")
    if re.match(r"^[A-Za-z0-9.-]{1,253}(:\d{1,5})?$", host) and proto in ("http", "https"):
        return f"{proto}://{host}/api/feed/odata"
    return str(request.base_url).rstrip("/") + "/api/feed/odata"


ODATA_HEADERS = {"OData-Version": "4.0", "Cache-Control": "no-store"}


@router.get("/feed/odata")
@router.get("/feed/odata/")
def service_document(request: Request, org: Feed) -> Response:
    root = _root(request)
    body = {"@odata.context": f"{root}/$metadata", "value": [{"name": k, "kind": "EntitySet", "url": k} for k in SETS]}
    return _json(body)


@router.get("/feed/odata/$metadata")
def metadata(org: Feed) -> Response:
    types, sets = [], []
    for set_name, (type_name, props) in SETS.items():
        not_null = ' Nullable="false"'
        precision = ' Precision="18" Scale="2"'
        fields = "".join(
            f'<Property Name="{n}" Type="{t}"{not_null if n == "Id" else ""}{precision if t == DEC else ""}/>' for n, t in props
        )
        types.append(f'<EntityType Name="{type_name}"><Key><PropertyRef Name="Id"/></Key>{fields}</EntityType>')
        sets.append(f'<EntitySet Name="{set_name}" EntityType="Switchboard.{type_name}"/>')
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<edmx:Edmx Version="4.0" xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx"><edmx:DataServices>'
        '<Schema Namespace="Switchboard" xmlns="http://docs.oasis-open.org/odata/ns/edm">'
        + "".join(types)
        + '<EntityContainer Name="Feed">'
        + "".join(sets)
        + "</EntityContainer></Schema></edmx:DataServices></edmx:Edmx>"
    )
    return Response(xml, media_type="application/xml", headers=ODATA_HEADERS)


@router.get("/feed/odata/{set_name}")
def entity_set(set_name: str, request: Request, org: Feed, db: DB) -> Response:
    name = _set(set_name)
    rows = rows_for(db, org.id, name)
    q = request.query_params
    try:
        skip = max(0, int(q.get("$skip", 0)))
        top = int(q["$top"]) if "$top" in q else None
    except ValueError as exc:
        raise HTTPException(400, "$top and $skip must be integers") from exc
    page = rows[skip : skip + top if top is not None else None]
    cols = [n for n, _ in SETS[name][1]]
    body: dict[str, Any] = {"@odata.context": f"{_root(request)}/$metadata#{name}"}
    if q.get("$count", "").lower() == "true":
        body["@odata.count"] = len(rows)
    body["value"] = [{c: r.get(c) for c in cols} for r in page]
    return _json(body)


def _json(body: dict[str, Any]) -> Response:
    import json

    return Response(json.dumps(body, ensure_ascii=False), media_type="application/json;odata.metadata=minimal", headers=ODATA_HEADERS)


# ------------------------------------------------------------------ CSV
def _csv_cell(v: Any) -> Any:
    # Neutralise spreadsheet formula injection from text that came from other systems.
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@router.get("/feed/csv/{file_name}")
def csv_export(file_name: str, org: Feed, db: DB) -> Response:
    if not file_name.lower().endswith(".csv"):
        raise HTTPException(404, "Unknown file")
    name = _set(file_name[:-4])
    cols = [n for n, _ in SETS[name][1]]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    for r in rows_for(db, org.id, name):
        w.writerow({c: _csv_cell(r.get(c)) for c in cols})
    return Response(
        "﻿" + buf.getvalue(),  # BOM so Excel reads UTF-8 (æøå) correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="switchboard-{name.lower()}.csv"', "Cache-Control": "no-store"},
    )


# ------------------------------------------------------------------ key management (admins)
class FeedKeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)


def _key_out(k: FeedKey) -> dict[str, Any]:
    return {
        "id": k.id,
        "name": k.name,
        "prefix": k.prefix,
        "created_by": k.created_by,
        "created_at": k.created_at.isoformat(),
        "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
    }


@router.get("/org/feed-keys")
def list_keys(p: Admin, db: DB) -> dict[str, Any]:
    keys = db.scalars(select(FeedKey).where(FeedKey.org_id == p.org.id).order_by(FeedKey.created_at)).all()
    return {"keys": [_key_out(k) for k in keys], "sets": list(SETS), "cache_minutes": CACHE_SECONDS // 60}


@router.post("/org/feed-keys", status_code=201)
def create_key(body: FeedKeyBody, p: Admin, db: DB) -> dict[str, Any]:
    if db.query(FeedKey).filter(FeedKey.org_id == p.org.id).count() >= 20:
        raise HTTPException(409, "Revoke an old feed key first (max 20)")
    token, _ = new_token()
    key = "sbf_" + token
    fk = FeedKey(org_id=p.org.id, name=body.name.strip(), key_hash=token_hash(key), prefix=key[:8], created_by=p.user.email)
    db.add(fk)
    audit(db, p, "feed.key_created", fk.name)
    db.commit()
    return {**_key_out(fk), "key": key}  # shown once


@router.delete("/org/feed-keys/{key_id}", status_code=204)
def revoke_key(key_id: str, p: Admin, db: DB) -> None:
    fk = db.get(FeedKey, key_id[:36])
    if fk and fk.org_id == p.org.id:
        db.delete(fk)
        audit(db, p, "feed.key_revoked", fk.name)
        db.commit()
    with _cache_lock:
        _cache.pop(p.org.id, None)
