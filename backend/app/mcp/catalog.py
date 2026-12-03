"""Every tool an organisation's agents can use: the built-in integrations plus its MCP servers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import McpServer
from app.mcp.tools import integration_for
from app.tools.base import Integration, Tool
from app.tools.registry import TOOLS


def mcp_integrations(db: Session, org_id: str) -> list[Integration]:
    servers = db.scalars(select(McpServer).where(McpServer.org_id == org_id).order_by(McpServer.created_at)).all()
    return [integration_for(s) for s in servers]


def tool_catalog(db: Session, org_id: str) -> dict[str, tuple[Integration, Tool]]:
    catalog = dict(TOOLS)
    for integ in mcp_integrations(db, org_id):
        for t in integ.tools:
            catalog.setdefault(t.name, (integ, t))
    return catalog
