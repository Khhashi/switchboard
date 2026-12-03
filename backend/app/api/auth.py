"""Accounts: sign-in, sessions, organisations, members, roles and the audit log.

* Sessions are opaque random tokens in an HttpOnly, SameSite=Lax cookie; only their SHA-256 is stored.
* Every state-changing request must carry ``X-Requested-With: switchboard`` (a header a cross-site
  form cannot set), on top of SameSite, as CSRF protection.
* Roles: ``member`` runs agents and reads runs; ``approver`` also approves or rejects actions;
  ``admin`` also manages agents, integrations, members and settings.
* Everything is scoped to the caller's organisation; IDs from another organisation return 404.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.notify import FORMATS, NotifyError, send
from app.core.passwords import DUMMY_HASH, hash_password, new_token, token_hash, verify_password
from app.core.ratelimit import RateLimiter
from app.core.ssrf import UnsafeURL, validate_webhook_url
from app.db import ROLES, AuditEvent, AuthSession, Invite, Membership, Organization, Run, User, get_db, now
from app.seed import seed_examples

COOKIE = "sb_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "switchboard"


def csrf_guard(request: Request) -> None:
    """Runs before body validation on every route: writes need the X-Requested-With header."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise HTTPException(403, "Missing X-Requested-With header")


router = APIRouter(prefix="/api", dependencies=[Depends(csrf_guard)])
DB = Annotated[Session, Depends(get_db)]

RANK = {"member": 0, "approver": 1, "admin": 2}
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,63}$")
INVITE_DAYS = 7

_limits: tuple[RateLimiter, RateLimiter, RateLimiter] | None = None


def _limiters(s: Settings) -> tuple[RateLimiter, RateLimiter, RateLimiter]:
    """(per ip+account, per ip, per account from anywhere) — the last one stops distributed guessing."""
    global _limits
    if _limits is None:
        n = s.login_attempts_per_15min
        _limits = (RateLimiter(n, 900), RateLimiter(n * 5, 900), RateLimiter(n * 3, 900))
    return _limits


def reset_limiters() -> None:
    global _limits
    _limits = None


# ============================================================== principal / dependencies
@dataclass
class Principal:
    user: User
    org: Organization
    role: str
    session: AuthSession

    def can(self, role: str) -> bool:
        return RANK[self.role] >= RANK[role]


def _csrf(request: Request) -> None:
    csrf_guard(request)  # also enforced router-wide; kept here so the check can't be lost with a dependency


def current(request: Request, db: DB) -> Principal:
    _csrf(request)
    token = request.cookies.get(COOKIE)
    sess = db.get(AuthSession, token_hash(token)) if token else None
    if not sess or sess.expires_at < now():
        raise HTTPException(401, "Sign in required")
    user, org = db.get(User, sess.user_id), db.get(Organization, sess.org_id)
    m = db.scalars(select(Membership).where(Membership.org_id == sess.org_id, Membership.user_id == sess.user_id)).first()
    if not user or not org or not m:
        raise HTTPException(401, "Sign in required")
    return Principal(user, org, m.role, sess)


def require(role: str):  # type: ignore[no-untyped-def]
    def dep(p: Annotated[Principal, Depends(current)]) -> Principal:
        if not p.can(role):
            raise HTTPException(403, f"This needs the {role} role")
        return p

    return dep


Me = Annotated[Principal, Depends(current)]
Approver = Annotated[Principal, Depends(require("approver"))]
Admin = Annotated[Principal, Depends(require("admin"))]


def audit(db: Session, p: Principal | None, action: str, target: str = "", org_id: str | None = None, actor: str = "") -> None:
    db.add(
        AuditEvent(
            org_id=org_id or (p.org.id if p else ""),
            user_id=p.user.id if p else None,
            actor=actor or (p.user.email if p else ""),
            action=action,
            target=target[:300],
        )
    )


# ============================================================== helpers
def _start_session(db: Session, response: Response, user: User, org_id: str, s: Settings) -> None:
    token, h = new_token()
    db.add(AuthSession(token_hash=h, user_id=user.id, org_id=org_id, expires_at=now() + timedelta(hours=s.session_hours)))
    response.set_cookie(
        COOKIE,
        token,
        max_age=s.session_hours * 3600,
        httponly=True,
        secure=s.secure_cookies,
        samesite="lax",
        path="/",
    )


def _check_password(pw: str, s: Settings) -> None:
    if len(pw) < s.password_min_length:
        raise HTTPException(422, f"Password must be at least {s.password_min_length} characters")
    if len(pw) > 200:
        raise HTTPException(422, "Password is too long")


def _admins(db: Session, org_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Membership).where(Membership.org_id == org_id, Membership.role == "admin")) or 0


def me_out(p: Principal) -> dict[str, Any]:
    return {
        "user": {"id": p.user.id, "email": p.user.email, "name": p.user.name},
        "org": {"id": p.org.id, "name": p.org.name, "retention_days": p.org.retention_days},
        "role": p.role,
        "session_expires_at": p.session.expires_at.isoformat(),
    }


class EmailMixin(BaseModel):
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL.match(v):
            raise ValueError("Enter a valid e-mail address")
        return v


# ============================================================== auth
@router.get("/auth/state")
def auth_state(db: DB) -> dict[str, Any]:
    s = get_settings()
    has_users = db.scalars(select(User.id).limit(1)).first() is not None
    return {
        "needs_setup": not has_users,
        "setup_token_required": bool(s.setup_token) or s.environment == "production",
        "password_min_length": s.password_min_length,
    }


class SetupBody(EmailMixin):
    model_config = ConfigDict(extra="forbid")
    org_name: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    password: str
    setup_token: str = ""


@router.post("/auth/setup", status_code=201)
def setup(body: SetupBody, request: Request, response: Response, db: DB) -> dict[str, Any]:
    """Create the first organisation and its admin. Only possible while no account exists."""
    _csrf(request)
    s = get_settings()
    if db.scalars(select(User.id).limit(1)).first() is not None:
        raise HTTPException(409, "Setup is already done. Sign in instead")
    if s.environment == "production" and not s.setup_token:
        raise HTTPException(403, "Set SETUP_TOKEN on the server to create the first organisation")
    if s.setup_token and not _eq(body.setup_token, s.setup_token.get_secret_value()):
        raise HTTPException(403, "Wrong setup token")
    _check_password(body.password, s)
    org = Organization(name=body.org_name.strip(), retention_days=s.retention_days_default)
    user = User(email=body.email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add_all([org, user])
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
    seed_examples(db, org.id, s)
    audit(db, None, "org.created", org.name, org_id=org.id, actor=user.email)
    _start_session(db, response, user, org.id, s)
    db.commit()
    return {"ok": True}


def _eq(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(a.encode(), b.encode())


class LoginBody(EmailMixin):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=200)


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, db: DB) -> dict[str, Any]:
    _csrf(request)
    s = get_settings()
    ip = request.client.host if request.client else "?"
    per_ip_account, per_ip, per_account = _limiters(s)
    if not per_ip.allow(ip) or not per_ip_account.allow(f"{ip}|{body.email}") or not per_account.allow(body.email):
        raise HTTPException(429, "Too many sign-in attempts. Wait 15 minutes and try again")
    user = db.scalars(select(User).where(User.email == body.email)).first()
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    m = db.scalars(select(Membership).where(Membership.user_id == user.id)).first() if user and ok else None
    if not user or not ok or not m:
        raise HTTPException(401, "Wrong e-mail or password")
    _start_session(db, response, user, m.org_id, s)
    audit(db, None, "auth.sign_in", "", org_id=m.org_id, actor=user.email)
    db.commit()
    return {"ok": True}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: DB) -> None:
    _csrf(request)
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/")


@router.get("/auth/me")
def me(p: Me) -> dict[str, Any]:
    return me_out(p)


class PasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=200)
    new_password: str


@router.put("/auth/password")
def change_password(body: PasswordBody, p: Me, db: DB) -> dict[str, Any]:
    s = get_settings()
    if not verify_password(body.current_password, p.user.password_hash):
        raise HTTPException(403, "Current password is wrong")
    _check_password(body.new_password, s)
    p.user.password_hash = hash_password(body.new_password)
    # sign out every other session
    db.execute(delete(AuthSession).where(AuthSession.user_id == p.user.id, AuthSession.token_hash != p.session.token_hash))
    audit(db, p, "auth.password_changed")
    db.commit()
    return {"ok": True}


# ============================================================== invites
def _invite(db: Session, token: str) -> Invite:
    inv = db.scalars(select(Invite).where(Invite.token_hash == token_hash(token))).first() if token else None
    if not inv or inv.used_at or inv.expires_at < now():
        raise HTTPException(404, "This invite link is invalid or has expired")
    return inv


@router.get("/auth/invite")
def invite_info(token: str, db: DB) -> dict[str, Any]:
    inv = _invite(db, token[:100])
    org = db.get(Organization, inv.org_id)
    return {"email": inv.email, "role": inv.role, "org_name": org.name if org else ""}


class AcceptBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=100)
    name: str = Field(min_length=1, max_length=120)
    password: str


@router.post("/auth/accept-invite", status_code=201)
def accept_invite(body: AcceptBody, request: Request, response: Response, db: DB) -> dict[str, Any]:
    _csrf(request)
    s = get_settings()
    inv = _invite(db, body.token)
    _check_password(body.password, s)
    if db.scalars(select(User).where(User.email == inv.email)).first():
        raise HTTPException(409, "An account with this e-mail already exists")
    user = User(email=inv.email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    db.add(Membership(org_id=inv.org_id, user_id=user.id, role=inv.role))
    inv.used_at = now()
    audit(db, None, "member.joined", f"{inv.email} as {inv.role}", org_id=inv.org_id, actor=inv.email)
    _start_session(db, response, user, inv.org_id, s)
    db.commit()
    return {"ok": True}


# ============================================================== organisation
@router.get("/org/members")
def members(p: Me, db: DB) -> dict[str, Any]:
    rows = db.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == p.org.id)
        .order_by(User.created_at)
    ).all()
    out: dict[str, Any] = {
        "members": [
            {"id": u.id, "email": u.email, "name": u.name, "role": m.role, "joined_at": m.created_at.isoformat(), "you": u.id == p.user.id}
            for u, m in rows
        ],
        "invites": [],
    }
    if p.can("admin"):
        invs = db.scalars(select(Invite).where(Invite.org_id == p.org.id, Invite.used_at.is_(None), Invite.expires_at > now())).all()
        out["invites"] = [{"id": i.id, "email": i.email, "role": i.role, "expires_at": i.expires_at.isoformat()} for i in invs]
    return out


class InviteBody(EmailMixin):
    model_config = ConfigDict(extra="forbid")
    role: str

    @field_validator("role")
    @classmethod
    def valid_role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError("Unknown role")
        return v


@router.post("/org/invites", status_code=201)
def create_invite(body: InviteBody, p: Admin, db: DB) -> dict[str, Any]:
    if db.scalars(select(User).where(User.email == body.email)).first():
        raise HTTPException(409, "This person already has an account")
    db.execute(delete(Invite).where(Invite.org_id == p.org.id, Invite.email == body.email, Invite.used_at.is_(None)))
    token, h = new_token()
    inv = Invite(
        token_hash=h,
        org_id=p.org.id,
        email=body.email,
        role=body.role,
        created_by=p.user.id,
        expires_at=now() + timedelta(days=INVITE_DAYS),
    )
    db.add(inv)
    audit(db, p, "member.invited", f"{body.email} as {body.role}")
    db.commit()
    # The token is shown once. Only its hash is stored.
    return {"id": inv.id, "token": token, "expires_at": inv.expires_at.isoformat()}


@router.delete("/org/invites/{invite_id}", status_code=204)
def revoke_invite(invite_id: str, p: Admin, db: DB) -> None:
    inv = db.get(Invite, invite_id[:36])
    if inv and inv.org_id == p.org.id:
        db.delete(inv)
        audit(db, p, "member.invite_revoked", inv.email)
        db.commit()


class RoleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str


def _membership(db: Session, p: Principal, user_id: str) -> tuple[Membership, User]:
    m = db.scalars(select(Membership).where(Membership.org_id == p.org.id, Membership.user_id == user_id[:36])).first()
    u = db.get(User, user_id[:36]) if m else None
    if not m or not u:
        raise HTTPException(404, "Not found")
    return m, u


@router.put("/org/members/{user_id}")
def change_role(user_id: str, body: RoleBody, p: Admin, db: DB) -> dict[str, Any]:
    if body.role not in ROLES:
        raise HTTPException(422, "Unknown role")
    m, u = _membership(db, p, user_id)
    if m.role == "admin" and body.role != "admin" and _admins(db, p.org.id) <= 1:
        raise HTTPException(409, "The organisation needs at least one admin")
    m.role = body.role
    audit(db, p, "member.role_changed", f"{u.email} → {body.role}")
    db.commit()
    return {"ok": True}


@router.delete("/org/members/{user_id}", status_code=204)
def remove_member(user_id: str, p: Admin, db: DB) -> None:
    m, u = _membership(db, p, user_id)
    if m.role == "admin" and _admins(db, p.org.id) <= 1:
        raise HTTPException(409, "The organisation needs at least one admin")
    db.execute(delete(AuthSession).where(AuthSession.user_id == u.id, AuthSession.org_id == p.org.id))
    db.delete(m)
    db.flush()
    if not db.scalars(select(Membership).where(Membership.user_id == u.id)).first():
        db.delete(u)
    audit(db, p, "member.removed", u.email)
    db.commit()


class OrgBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    retention_days: int = Field(ge=1, le=3650)


@router.put("/org")
def update_org(body: OrgBody, p: Admin, db: DB) -> dict[str, Any]:
    changes = []
    if body.name.strip() != p.org.name:
        changes.append(f"name → {body.name.strip()}")
    if body.retention_days != p.org.retention_days:
        changes.append(f"retention {p.org.retention_days} → {body.retention_days} days")
    p.org.name, p.org.retention_days = body.name.strip(), body.retention_days
    if changes:
        audit(db, p, "org.updated", "; ".join(changes))
    db.commit()
    from app.core.retention import purge

    purge(db)
    return me_out(p)


class NotifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str | None = Field(default=None, max_length=2000)  # None/omitted keeps the saved URL
    format: str = "slack"
    enabled: bool = True


def _notify_out(org: Organization) -> dict[str, Any]:
    url = org.notify_url or ""
    host = urlsplit(url).hostname if url else None
    # Never return the URL itself: it is a secret. Showing the host is enough to recognise it.
    return {"enabled": bool(url), "format": org.notify_format or "slack", "host": host, "formats": list(FORMATS)}


@router.get("/org/notifications")
def get_notifications(p: Admin) -> dict[str, Any]:
    return _notify_out(p.org)


@router.put("/org/notifications")
def put_notifications(body: NotifyBody, p: Admin, db: DB) -> dict[str, Any]:
    if body.format not in FORMATS:
        raise HTTPException(422, f"Format must be one of: {', '.join(FORMATS)}")
    if not body.enabled:
        p.org.notify_url = None
        audit(db, p, "notify.disabled")
    else:
        url = body.url.strip() if body.url else p.org.notify_url
        if not url:
            raise HTTPException(422, "Enter the webhook URL")
        try:
            url = validate_webhook_url(url)
        except UnsafeURL as exc:
            raise HTTPException(422, str(exc)) from exc
        p.org.notify_url, p.org.notify_format = url, body.format
        audit(db, p, "notify.updated", f"{body.format} → {urlsplit(url).hostname}")
    db.commit()
    return _notify_out(p.org)


@router.post("/org/notifications/test")
def test_notifications(p: Admin) -> dict[str, Any]:
    if not p.org.notify_url:
        raise HTTPException(400, "Save a webhook first")
    from app.api import routes  # late import: routes imports this module

    s = get_settings()
    link = f"{s.app_url.rstrip('/')}/app"
    text = f"Switchboard: test notification for {p.org.name}. Approval requests will show up here."
    try:
        send(
            s,
            p.org.notify_url,
            p.org.notify_format,
            title="Switchboard test",
            text=text,
            link=link,
            data={"event": "test", "organisation": p.org.name, "url": link},
            transport=routes.NOTIFY_TRANSPORT,
        )
    except NotifyError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {"delivered": True}


@router.get("/org/audit")
def audit_log(p: Admin, db: DB, limit: int = 100) -> list[dict[str, Any]]:
    q = select(AuditEvent).where(AuditEvent.org_id == p.org.id).order_by(AuditEvent.created_at.desc()).limit(max(1, min(limit, 500)))
    return [
        {"id": e.id, "actor": e.actor, "action": e.action, "target": e.target, "at": e.created_at.isoformat()} for e in db.scalars(q).all()
    ]


@router.delete("/org/runs", status_code=204)
def delete_all_runs(p: Admin, db: DB) -> None:
    n = db.execute(delete(Run).where(Run.org_id == p.org.id)).rowcount  # type: ignore[attr-defined]
    audit(db, p, "runs.deleted_all", f"{n} runs")
    db.commit()
