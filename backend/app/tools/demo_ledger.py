"""Demo accounting data: a small, fixed sample ledger so agents and the Power BI/Tableau feed
can be tried without connecting a real system. Every row is labelled Source = "Demo"."""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import Integration, Tool, ToolContext, customer_row, invoice_row

SOURCE = "Demo"
_NAMES = [
    ("Fjordkaffe AS", "post@fjordkaffe.example", "912345670"),
    ("Nordlys Bygg AS", "faktura@nordlysbygg.example", "923456781"),
    ("Bergen Sykkelverksted", "hei@bergensykkel.example", "934567892"),
    ("Tromsø Turistutleie AS", "booking@tromsotur.example", "945678903"),
    ("Hamar Regnskapskontor", "kontor@hamarregnskap.example", "956789014"),
    ("Kystfisk Eksport AS", "salg@kystfisk.example", "967890125"),
    ("Oslo Designstudio", "studio@oslodesign.example", "978901236"),
    ("Stavanger Energi Service AS", "service@stvenergi.example", "989012347"),
]


def _customers() -> list[dict[str, Any]]:
    return [customer_row(SOURCE, i + 1, n, e, o) for i, (n, e, o) in enumerate(_NAMES)]


def _invoices(today: date | None = None) -> list[dict[str, Any]]:
    rng = random.Random(42)  # fixed seed: the same sample every time  # noqa: S311
    today = today or date.today()
    rows = []
    for i in range(1, 121):
        issued = today - timedelta(days=rng.randint(0, 540))
        due = issued + timedelta(days=14)
        amount = round(rng.choice([1, 1, 2, 3, 5, 8]) * rng.uniform(900, 4200), 2)
        paid = due < today - timedelta(days=rng.randint(0, 30)) or rng.random() < 0.3
        rows.append(
            invoice_row(
                SOURCE, i, 10000 + i, _NAMES[rng.randrange(len(_NAMES))][0], issued, due, amount, 0 if paid else amount, "NOK", paid
            )
        )
    return sorted(rows, key=lambda r: r["IssueDate"])


class ListInput(BaseModel):
    limit: int = Field(50, ge=1, le=200)
    unpaid_only: bool = False


def list_customers(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    return _customers()[: a.limit]


def list_invoices(ctx: ToolContext, a: ListInput) -> list[dict[str, Any]]:
    rows = [r for r in _invoices() if not (a.unpaid_only and r["Paid"])]
    return rows[-a.limit :]


DEMO_LEDGER = Integration(
    id="demo_ledger",
    name="Demo accounting",
    description="Sample customers and invoices (fake data, labelled Demo) for trying agents and Power BI/Tableau.",
    category="accounting",
    tools=[
        Tool("demo_list_customers", "List customers in the demo ledger (sample data).", ListInput, list_customers),
        Tool("demo_list_invoices", "List invoices in the demo ledger (sample data).", ListInput, list_invoices),
    ],
    feeds={"Customers": lambda ctx: _customers(), "Invoices": lambda ctx: _invoices()},
)
