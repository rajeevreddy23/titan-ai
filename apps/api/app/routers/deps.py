"""Shared helpers for organization-scoped routers."""

import json
from typing import Any


def jsonish(value: Any) -> Any:
    """asyncpg returns json/jsonb as text; decode it."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def row_dict(row: Any, json_fields: tuple[str, ...] = ()) -> dict[str, Any]:
    data = dict(row)
    for f in json_fields:
        if f in data:
            data[f] = jsonish(data[f])
    return data
