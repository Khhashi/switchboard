from __future__ import annotations

from app.tools.base import Integration, Tool
from app.tools.builtin import BUILTIN
from app.tools.demo_ledger import DEMO_LEDGER
from app.tools.fiken import FIKEN
from app.tools.github import GITHUB
from app.tools.http_api import HTTP_API
from app.tools.hubspot import HUBSPOT
from app.tools.poweroffice import POWEROFFICE
from app.tools.slack import SLACK
from app.tools.tripletex import TRIPLETEX
from app.tools.unimicro import UNIMICRO
from app.tools.visma import VISMA
from app.tools.weather import WEATHER

INTEGRATIONS: dict[str, Integration] = {
    i.id: i
    for i in (
        BUILTIN,
        WEATHER,
        DEMO_LEDGER,
        TRIPLETEX,
        FIKEN,
        POWEROFFICE,
        VISMA,
        UNIMICRO,
        HUBSPOT,
        GITHUB,
        SLACK,
        HTTP_API,
    )
}
TOOLS: dict[str, tuple[Integration, Tool]] = {t.name: (i, t) for i in INTEGRATIONS.values() for t in i.tools}
