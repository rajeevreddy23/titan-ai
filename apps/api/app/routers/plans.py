import json
from typing import Any

from fastapi import APIRouter

from app.db import get_pool
from app.schemas import Plan

router = APIRouter(prefix="/plans", tags=["billing"])

PLAN_COLUMNS = "id, name, description, price_monthly_cents, limits, features"


def plan_from_row(row: dict[str, Any]) -> Plan:
    data = dict(row)
    for key in ("limits", "features"):
        if isinstance(data[key], str):
            data[key] = json.loads(data[key])
    return Plan(**data)


@router.get("", response_model=list[Plan])
async def list_plans() -> list[Plan]:
    async with get_pool().acquire() as conn:
        rows = await conn.fetch(
            f"select {PLAN_COLUMNS} from public.plans where is_active order by sort_order"  # noqa: S608
        )
    return [plan_from_row(dict(r)) for r in rows]
