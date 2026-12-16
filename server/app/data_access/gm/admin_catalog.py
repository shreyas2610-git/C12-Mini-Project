from __future__ import annotations

from typing import Any, Optional

import asyncpg

from app.core.exceptions import (
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)
from app.data_access.gm.shared import _POSITIVE_PARAM_KEYS, _SEVERITY_DEFAULTS


async def admin_list_categories(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            c.category_id, c.name, c.severity::text AS severity,
            COALESCE(c.level, 1) AS level,
            COALESCE(c.severity_points, 12) AS severity_points,
            c.response_sla_h, c.resolution_sla_h,
            c.is_sensitive, c.default_trade_id, t.name AS trade_name, c.is_active
        FROM complaint_category c
        LEFT JOIN trade t ON t.trade_id = c.default_trade_id
        ORDER BY c.level DESC NULLS LAST, c.name ASC
        """
    )
    return [dict(r) for r in rows]


def _validate_category_fields(
    response_sla_h: Optional[int],
    resolution_sla_h: Optional[int],
    level: Optional[int],
    severity_points: Optional[int],
) -> None:
    if response_sla_h is not None and response_sla_h <= 0:
        raise bad_request_exception("response_sla_h must be > 0.")
    if resolution_sla_h is not None and resolution_sla_h <= 0:
        raise bad_request_exception("resolution_sla_h must be > 0.")
    if level is not None and not (1 <= level <= 5):
        raise bad_request_exception("level must be between 1 and 5.")
    if severity_points is not None and not (12 <= severity_points <= 60):
        raise bad_request_exception("severity_points must be between 12 and 60 (non-negative weight).")


async def admin_create_category(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    default_lvl, default_pts = _SEVERITY_DEFAULTS[payload.severity]
    lvl = payload.level if payload.level is not None else default_lvl
    pts = payload.severity_points if payload.severity_points is not None else default_pts
    _validate_category_fields(payload.response_sla_h, payload.resolution_sla_h, lvl, pts)

    if payload.default_trade_id is not None:
        t_ok = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", payload.default_trade_id)
        if not t_ok:
            raise not_found_exception(f"Trade {payload.default_trade_id} not found.")

    try:
        cid = await conn.fetchval(
            """
            INSERT INTO complaint_category (
                name, severity, level, severity_points, response_sla_h, resolution_sla_h,
                is_sensitive, default_trade_id, is_active
            )
            VALUES ($1, $2::severity_level, $3, $4, $5, $6, $7, $8, $9)
            RETURNING category_id
            """,
            payload.name.strip(),
            payload.severity,
            lvl,
            pts,
            payload.response_sla_h,
            payload.resolution_sla_h,
            payload.is_sensitive,
            payload.default_trade_id,
            payload.is_active,
        )
    except asyncpg.UniqueViolationError:
        raise conflict_exception(f"Category '{payload.name.strip()}' already exists.")
    rows = await admin_list_categories(conn)
    return next(r for r in rows if r["category_id"] == cid)


async def admin_update_category(conn: asyncpg.Connection, category_id: int, payload: Any) -> dict[str, Any]:
    """Updates category master config. SLA edits apply ONLY to newly created complaints (due_at set at intake)."""
    existing = await conn.fetchrow("SELECT * FROM complaint_category WHERE category_id = $1", category_id)
    if not existing:
        raise not_found_exception(f"Category {category_id} not found.")

    _validate_category_fields(
        payload.response_sla_h,
        payload.resolution_sla_h,
        payload.level,
        payload.severity_points,
    )

    if payload.default_trade_id is not None:
        t_ok = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", payload.default_trade_id)
        if not t_ok:
            raise not_found_exception(f"Trade {payload.default_trade_id} not found.")

    try:
        if payload.name is not None:
            await conn.execute("UPDATE complaint_category SET name = $1 WHERE category_id = $2", payload.name.strip(), category_id)
        if payload.severity is not None:
            def_lvl, def_pts = _SEVERITY_DEFAULTS[payload.severity]
            await conn.execute(
                "UPDATE complaint_category SET severity = $1::severity_level WHERE category_id = $2",
                payload.severity,
                category_id,
            )
            if payload.level is None:
                await conn.execute("UPDATE complaint_category SET level = $1 WHERE category_id = $2", def_lvl, category_id)
            if payload.severity_points is None:
                await conn.execute("UPDATE complaint_category SET severity_points = $1 WHERE category_id = $2", def_pts, category_id)
        if payload.level is not None:
            await conn.execute("UPDATE complaint_category SET level = $1 WHERE category_id = $2", payload.level, category_id)
        if payload.severity_points is not None:
            await conn.execute("UPDATE complaint_category SET severity_points = $1 WHERE category_id = $2", payload.severity_points, category_id)
        if payload.response_sla_h is not None:
            await conn.execute("UPDATE complaint_category SET response_sla_h = $1 WHERE category_id = $2", payload.response_sla_h, category_id)
        if payload.resolution_sla_h is not None:
            await conn.execute("UPDATE complaint_category SET resolution_sla_h = $1 WHERE category_id = $2", payload.resolution_sla_h, category_id)
        if "default_trade_id" in payload.model_fields_set:
            await conn.execute("UPDATE complaint_category SET default_trade_id = $1 WHERE category_id = $2", payload.default_trade_id, category_id)
        if payload.is_sensitive is not None:
            await conn.execute("UPDATE complaint_category SET is_sensitive = $1 WHERE category_id = $2", payload.is_sensitive, category_id)
        if payload.is_active is not None:
            await conn.execute("UPDATE complaint_category SET is_active = $1 WHERE category_id = $2", payload.is_active, category_id)
    except asyncpg.UniqueViolationError:
        raise conflict_exception("Category name already exists.")

    rows = await admin_list_categories(conn)
    return next(r for r in rows if r["category_id"] == category_id)


async def admin_list_trades(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT t.trade_id, t.name, COUNT(DISTINCT vt.vendor_id)::int AS vendor_count
        FROM trade t
        LEFT JOIN vendor_trade vt ON vt.trade_id = t.trade_id
        GROUP BY t.trade_id, t.name
        ORDER BY t.name ASC
        """
    )
    return [dict(r) for r in rows]


async def admin_create_trade(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    try:
        tid = await conn.fetchval(
            "INSERT INTO trade (name) VALUES ($1) RETURNING trade_id",
            payload.name.strip(),
        )
    except asyncpg.UniqueViolationError:
        raise conflict_exception(f"Trade '{payload.name.strip()}' already exists.")
    rows = await admin_list_trades(conn)
    return next(r for r in rows if r["trade_id"] == tid)


async def admin_update_trade(conn: asyncpg.Connection, trade_id: int, payload: Any) -> dict[str, Any]:
    exists = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", trade_id)
    if not exists:
        raise not_found_exception(f"Trade {trade_id} not found.")
    try:
        await conn.execute("UPDATE trade SET name = $1 WHERE trade_id = $2", payload.name.strip(), trade_id)
    except asyncpg.UniqueViolationError:
        raise conflict_exception(f"Trade '{payload.name.strip()}' already exists.")
    rows = await admin_list_trades(conn)
    return next(r for r in rows if r["trade_id"] == trade_id)


async def admin_list_parameters(conn: asyncpg.Connection) -> dict[str, Any]:
    global_rows = await conn.fetch(
        """
        SELECT p.param_key, p.param_value, p.description, p.updated_by, u.full_name AS updated_by_name, p.updated_at
        FROM parameter p
        JOIN "user" u ON u.user_id = p.updated_by
        ORDER BY p.param_key ASC
        """
    )
    overrides: list[dict[str, Any]] = []
    try:
        ovr_rows = await conn.fetch(
            """
            SELECT po.override_id, po.param_key, po.category_id, c.name AS category_name,
                   po.param_value, po.updated_by, u.full_name AS updated_by_name, po.updated_at
            FROM parameter_override po
            JOIN complaint_category c ON c.category_id = po.category_id
            JOIN "user" u ON u.user_id = po.updated_by
            ORDER BY po.param_key ASC, c.name ASC
            """
        )
        overrides = [dict(r) for r in ovr_rows]
    except asyncpg.exceptions.UndefinedTableError:
        overrides = []

    return {
        "parameters": [dict(r) for r in global_rows],
        "overrides": overrides,
    }


def _validate_param_value(param_key: str, raw_val: str) -> str:
    clean = str(raw_val).strip()
    if not clean:
        raise bad_request_exception("Parameter value cannot be empty.")
    try:
        num = float(clean)
    except ValueError:
        raise bad_request_exception(f"Parameter '{param_key}' must be a valid number.")
    if num != num or num in (float("inf"), float("-inf")):
        raise bad_request_exception("Invalid numeric value.")
    if num < 0:
        raise bad_request_exception(f"Parameter '{param_key}' cannot be negative.")
    if param_key in _POSITIVE_PARAM_KEYS and num <= 0:
        raise bad_request_exception(f"Parameter '{param_key}' must be greater than 0.")
    return clean


async def admin_update_parameter(
    conn: asyncpg.Connection,
    param_key: str,
    param_value: str,
    gm_user_id: int,
    category_id: Optional[int] = None,
) -> dict[str, Any]:
    exists = await conn.fetchval("SELECT 1 FROM parameter WHERE param_key = $1", param_key)
    if not exists:
        raise not_found_exception(f"Unknown parameter key '{param_key}'.")

    clean_val = _validate_param_value(param_key, param_value)

    if category_id is not None:
        cat_ok = await conn.fetchval("SELECT 1 FROM complaint_category WHERE category_id = $1", category_id)
        if not cat_ok:
            raise not_found_exception(f"Category id={category_id} not found.")
        row = await conn.fetchrow(
            """
            INSERT INTO parameter_override (param_key, category_id, param_value, updated_by, updated_at)
            VALUES ($1, $2, $3, $4, NOW())
            ON CONFLICT (param_key, category_id) DO UPDATE SET
                param_value = EXCLUDED.param_value,
                updated_by = EXCLUDED.updated_by,
                updated_at = NOW()
            RETURNING override_id, param_key, category_id, param_value, updated_by, updated_at
            """,
            param_key,
            category_id,
            clean_val,
            gm_user_id,
        )
        return dict(row)

    row = await conn.fetchrow(
        """
        UPDATE parameter
        SET param_value = $1, updated_by = $2, updated_at = NOW()
        WHERE param_key = $3
        RETURNING param_key, param_value, description, updated_by, updated_at
        """,
        clean_val,
        gm_user_id,
        param_key,
    )
    return dict(row)


async def admin_delete_parameter_override(conn: asyncpg.Connection, override_id: int) -> dict[str, str]:
    deleted = await conn.execute("DELETE FROM parameter_override WHERE override_id = $1", override_id)
    if deleted == "DELETE 0":
        raise not_found_exception(f"Parameter override {override_id} not found.")
    return {"message": "Override removed."}
