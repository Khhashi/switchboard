from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, TypeDecorator, UniqueConstraint, create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import get_settings


def _uuid() -> str:
    return str(uuid.uuid4())


def now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Always returns timezone-aware UTC datetimes (SQLite drops tzinfo)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


class EncryptedJSON(TypeDecorator[Any]):
    """JSON stored encrypted at rest (Fernet, key from APP_SECRET_KEY).

    Run logs contain whatever the agent read from company systems (customer names, orders,
    tickets), so they are encrypted like credentials are.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        from app.core.crypto import encrypt_bytes

        return encrypt_bytes(get_settings(), json.dumps(value, ensure_ascii=False).encode())

    def process_result_value(self, value: str | None, dialect: Any) -> Any:
        if value is None:
            return None
        from app.core.crypto import decrypt_bytes

        return json.loads(decrypt_bytes(get_settings(), value))


class EncryptedText(EncryptedJSON):
    """A string stored encrypted at rest."""

    cache_ok = True


class Base(DeclarativeBase):
    pass


ROLES = ("admin", "approver", "member")


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120))
    retention_days: Mapped[int] = mapped_column(Integer, default=30)
    # Where to send "approval needed" notifications. The URL is a secret (anyone holding a Slack
    # webhook URL can post to the channel), so it is encrypted like credentials.
    notify_url: Mapped[str | None] = mapped_column(EncryptedText(), nullable=True)
    notify_format: Mapped[str] = mapped_column(String(16), default="slack")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="member")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class AuthSession(Base):
    """A login session. Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class Invite(Base):
    """A one-time invite link. Only the SHA-256 of the token is stored."""

    __tablename__ = "invites"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class FeedKey(Base):
    """Read-only key for the Power BI / Tableau data feed. Only the SHA-256 of the key is stored."""

    __tablename__ = "feed_keys"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(12))
    created_by: Mapped[str] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class McpServer(Base):
    """A remote MCP server an admin connected. Its tool list is a snapshot taken when the admin
    added or refreshed it, so a server cannot quietly change what a tool claims to do later."""

    __tablename__ = "mcp_servers"
    __table_args__ = (UniqueConstraint("org_id", "slug"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    slug: Mapped[str] = mapped_column(String(16))  # prefix of the tool names agents see
    url: Mapped[str] = mapped_column(String(2000))
    auth_header: Mapped[str | None] = mapped_column(EncryptedText(), nullable=True)  # e.g. "Bearer …"
    auth_mode: Mapped[str] = mapped_column(String(10), default="header")  # header | oauth
    # OAuth: endpoints, client registration and tokens, all encrypted. See app/mcp/oauth.py.
    oauth: Mapped[dict[str, Any] | None] = mapped_column(EncryptedJSON(), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="ready")  # ready | needs_auth
    auth_hint: Mapped[str] = mapped_column(String(40), default="")
    server_name: Mapped[str] = mapped_column(String(200), default="")  # what the server calls itself
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    synced_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class OAuthState(Base):
    """One pending "Connect" sign-in. Single use, expires after 10 minutes, and bound to the admin
    who started it, so a sign-in link can't be finished by someone else (login CSRF)."""

    __tablename__ = "oauth_states"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    server_id: Mapped[str] = mapped_column(ForeignKey("mcp_servers.id", ondelete="CASCADE"))
    user_id: Mapped[str] = mapped_column(String(36))
    verifier: Mapped[str] = mapped_column(EncryptedText())  # PKCE code_verifier
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class AuditEvent(Base):
    """Who did what: sign-ins, approvals, connections, member and setting changes, deletions."""

    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor: Mapped[str] = mapped_column(String(254), default="")
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)


class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(80))
    tools: Mapped[list[str]] = mapped_column(JSON, default=list)
    auto_approve: Mapped[list[str]] = mapped_column(JSON, default=list)  # write tools allowed without approval
    max_steps: Mapped[int] = mapped_column(Integer, default=8)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, onupdate=now)


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("org_id", "integration_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    integration_id: Mapped[str] = mapped_column(String(40), index=True)
    credentials_enc: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    hints: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    identity: Mapped[str] = mapped_column(String(200), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    started_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    parent_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="running")  # running|awaiting_approval|completed|failed|cancelled
    # Everything below that can contain company data is encrypted at rest.
    input: Mapped[str] = mapped_column(EncryptedText())
    output: Mapped[str] = mapped_column(EncryptedText(), default="")
    messages: Mapped[list[dict[str, Any]]] = mapped_column(EncryptedJSON(), default=list)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(EncryptedJSON(), default=list)
    pending: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON(), default=dict)
    model: Mapped[str] = mapped_column(String(80), default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    tainted: Mapped[bool] = mapped_column(Boolean, default=False)  # untrusted tool output looked like an injection
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


_engine: Engine | None = None
_Session: sessionmaker[Session] | None = None


def init_db(url: str | None = None) -> Engine:
    global _engine, _Session
    url = url or get_settings().database_url
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    _engine = create_engine(url, **kwargs)
    _check_schema(_engine)
    _Session = sessionmaker(bind=_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)
    _add_missing_columns(_engine)
    return _engine


# Columns added after a table was first created. create_all() never alters existing tables,
# so an older database gets them here. (A bigger project would use Alembic migrations.)
_ADDED_COLUMNS = {
    "organizations": {
        "notify_url": "TEXT",
        "notify_format": "VARCHAR(16) NOT NULL DEFAULT 'slack'",
    },
    "mcp_servers": {
        "auth_mode": "VARCHAR(10) NOT NULL DEFAULT 'header'",
        "oauth": "TEXT",
        "status": "VARCHAR(20) NOT NULL DEFAULT 'ready'",
    },
}


def _add_missing_columns(engine: Engine) -> None:
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            if table not in tables:
                continue  # create_all() makes new tables complete
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


class SchemaError(RuntimeError):
    pass


def _check_schema(engine: Engine) -> None:
    """Refuse to start on a database from before accounts existed (it has no owner for its data)."""
    insp = inspect(engine)
    if insp.has_table("agents") and "org_id" not in {c["name"] for c in insp.get_columns("agents")}:
        raise SchemaError(
            "This database was created by an older Switchboard without accounts. "
            "Delete it (e.g. switchboard.db) and start again; the first visit to the app sets up your organisation."
        )


def sessions() -> sessionmaker[Session]:
    if _Session is None:
        init_db()
    assert _Session is not None
    return _Session


def get_db() -> Iterator[Session]:
    db = sessions()()
    try:
        yield db
    finally:
        db.close()
