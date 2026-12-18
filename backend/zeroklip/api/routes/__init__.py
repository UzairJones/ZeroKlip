"""All API routers, mounted under /api/v1."""
from __future__ import annotations

from fastapi import FastAPI

API_PREFIX = "/api/v1"


def include_all(app: FastAPI) -> None:
    from zeroklip.api.routes import (
        admin,
        assets,
        attachments,
        auth,
        banking,
        budgets,
        company,
        dashboard,
        documents,
        items,
        ledger,
        loans,
        parties,
        payments,
        payroll,
        privacy,
        reports,
        tax,
    )

    for module in (auth, admin, company, ledger, parties, items, documents, payments, banking, assets,
                   loans, budgets, payroll, tax, reports, privacy, attachments, dashboard):
        app.include_router(module.router, prefix=API_PREFIX)
