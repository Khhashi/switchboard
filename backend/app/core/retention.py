"""Automatic deletion: run logs past the organisation's retention period, expired sessions, invites and sign-ins."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import AuthSession, Invite, OAuthState, Organization, Run, now


def purge(db: Session, at: datetime | None = None) -> dict[str, int]:
    at = at or now()
    runs = 0
    for org in db.scalars(select(Organization)).all():
        cutoff = at - timedelta(days=max(1, org.retention_days))
        res = db.execute(delete(Run).where(Run.org_id == org.id, Run.created_at < cutoff))
        runs += res.rowcount or 0  # type: ignore[attr-defined]
    sess = db.execute(delete(AuthSession).where(AuthSession.expires_at < at)).rowcount or 0  # type: ignore[attr-defined]
    inv = db.execute(delete(Invite).where(Invite.expires_at < at - timedelta(days=7))).rowcount or 0  # type: ignore[attr-defined]
    sign_ins = db.execute(delete(OAuthState).where(OAuthState.expires_at < at)).rowcount or 0  # type: ignore[attr-defined]
    db.commit()
    return {"runs": runs, "sessions": sess, "invites": inv, "sign_ins": sign_ins}
