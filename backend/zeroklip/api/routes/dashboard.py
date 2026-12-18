from __future__ import annotations

from fastapi import APIRouter, Depends

from zeroklip.api.deps import Ctx, require
from zeroklip.services import dashboard

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def get_dashboard(ctx: Ctx = Depends(require("dashboard:read"))):
    full = ctx.can("reports:read")
    data = dashboard.summary(ctx.db, include_banks=ctx.can("banking:read"))
    if not full:  # e.g. the payroll role: deadlines only, no finance figures
        return {"today": data["today"], "alerts": [], "limited": True}
    return data
