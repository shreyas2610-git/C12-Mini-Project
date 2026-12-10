from __future__ import annotations

"""Live database parameter lookup with optional per-category overrides.

Never caches values in memory so parameter updates via PUT /admin/parameters
take effect immediately on the very next request without restarting the server.
"""

from typing import Optional
import asyncpg


async def get_param_raw(
    conn: asyncpg.Connection,
    param_key: str,
    category_id: Optional[int] = None,
) -> Optional[str]:
    """Return per-category override value if set, else global parameter value."""
    if category_id is not None:
        try:
            override_val = await conn.fetchval(
                """
                SELECT param_value
                FROM parameter_override
                WHERE param_key = $1 AND category_id = $2
                """,
                param_key,
                category_id,
            )
            if override_val is not None:
                return str(override_val)
        except asyncpg.exceptions.UndefinedTableError:
            pass

    val = await conn.fetchval(
        "SELECT param_value FROM parameter WHERE param_key = $1",
        param_key,
    )
    return str(val) if val is not None else None


async def get_param_int(
    conn: asyncpg.Connection,
    param_key: str,
    default: int,
    category_id: Optional[int] = None,
) -> int:
    raw = await get_param_raw(conn, param_key, category_id=category_id)
    if raw is None:
        return default
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return default


async def get_param_float(
    conn: asyncpg.Connection,
    param_key: str,
    default: float,
    category_id: Optional[int] = None,
) -> float:
    raw = await get_param_raw(conn, param_key, category_id=category_id)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default
