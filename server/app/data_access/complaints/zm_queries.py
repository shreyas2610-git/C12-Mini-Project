from __future__ import annotations

from typing import Any, Optional

import asyncpg

from app.core.exceptions import not_found_exception
from app.data_access.complaints.queries import (
    _ZM_COMPLAINT_SELECT,
    _build_complaint_dict,
    _parse_roles_json,
)


async def _resolve_zm_zone(
    conn: asyncpg.Connection,
    zm_user_id: int,
    zm_zone_id: Optional[int],
) -> int:
    eff_zm_zone = zm_zone_id
    if eff_zm_zone is None:
        eff_zm_zone = await conn.fetchval(
            "SELECT zone_id FROM zone WHERE zm_user_id = $1",
            zm_user_id,
        )
    if eff_zm_zone is None:
        raise not_found_exception("Complaint not found in your zone.")
    return int(eff_zm_zone)


async def _get_zm_scoped_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    zm_user_id: int,
    zm_zone_id: Optional[int],
    for_update: bool = False,
) -> dict[str, Any]:
    """Fetch complaint deriving zone from flat->tower or common_area. Raises 404 if outside ZM zone."""
    eff_zm_zone = await _resolve_zm_zone(conn, zm_user_id, zm_zone_id)

    lock_clause = " FOR UPDATE OF c" if for_update else ""
    row = await conn.fetchrow(
        f"""
        SELECT
            c.complaint_id,
            c.version,
            c.status,
            c.phase::text AS phase,
            c.handler::text AS handler,
            c.priority::text AS priority,
            COALESCE(tw.zone_id, ca.zone_id, c.zone_id) AS derived_zone_id,
            c.category_id,
            cat.name AS category_name,
            cat.default_trade_id,
            cat.is_sensitive,
            cat.severity::text AS category_severity
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower tw ON tw.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        WHERE c.complaint_id = $1{lock_clause}
        """,
        complaint_id,
    )
    if not row or row["derived_zone_id"] != eff_zm_zone:
        raise not_found_exception("Complaint not found in your zone.")
    return dict(row)


async def get_eligible_vendors_for_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    zm_user_id: int,
    zm_zone_id: Optional[int],
) -> dict[str, Any]:
    """Ensure initial TicketRole from default_trade_id and fetch eligible active vendors in 1 DB round-trip."""
    eff_zm_zone = await _resolve_zm_zone(conn, zm_user_id, zm_zone_id)

    rows = await conn.fetch(
        """
        WITH comp AS (
            SELECT
                c.complaint_id,
                c.version,
                c.priority::text AS priority,
                c.status,
                c.handler::text AS handler,
                COALESCE(tw.zone_id, ca.zone_id, c.zone_id) AS derived_zone_id,
                cat.name AS category_name,
                cat.default_trade_id,
                cat.severity::text AS category_severity
            FROM complaint c
            JOIN complaint_category cat ON cat.category_id = c.category_id
            LEFT JOIN flat f ON f.flat_id = c.flat_id
            LEFT JOIN tower tw ON tw.tower_id = f.tower_id
            LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
            WHERE c.complaint_id = $1
        ),
        scoped_comp AS (
            SELECT * FROM comp WHERE derived_zone_id = $2
        ),
        ins AS (
            INSERT INTO ticket_role (complaint_id, trade_id, role_status)
            SELECT sc.complaint_id, sc.default_trade_id, 'Open'
            FROM scoped_comp sc
            WHERE sc.default_trade_id IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM ticket_role tr0 WHERE tr0.complaint_id = sc.complaint_id)
            ON CONFLICT (complaint_id, trade_id) DO NOTHING
            RETURNING ticket_role_id, trade_id, vendor_id
        ),
        all_roles AS (
            SELECT tr.ticket_role_id, tr.trade_id, tr.vendor_id
            FROM ticket_role tr
            JOIN scoped_comp sc ON sc.complaint_id = tr.complaint_id
            UNION
            SELECT ins.ticket_role_id, ins.trade_id, ins.vendor_id
            FROM ins
        )
        SELECT
            sc.complaint_id,
            sc.version,
            sc.priority,
            sc.category_name,
            sc.default_trade_id,
            sc.category_severity,
            ar.ticket_role_id,
            ar.trade_id,
            t.name AS trade_name,
            ar.vendor_id AS assigned_vendor_id,
            v.vendor_id,
            v.company_name,
            v.active_load,
            v.max_concurrent_jobs,
            v.free_slots,
            v.is_full,
            vt_all.trades
        FROM scoped_comp sc
        LEFT JOIN all_roles ar ON TRUE
        LEFT JOIN trade t ON t.trade_id = ar.trade_id
        LEFT JOIN LATERAL (
            SELECT
                v2.vendor_id,
                v2.company_name,
                COALESCE(v2.active_load, 0)::int AS active_load,
                COALESCE(v2.max_concurrent_jobs, v2.capacity, 3)::int AS max_concurrent_jobs,
                (COALESCE(v2.max_concurrent_jobs, v2.capacity, 3) - COALESCE(v2.active_load, 0))::int AS free_slots,
                (COALESCE(v2.active_load, 0) >= COALESCE(v2.max_concurrent_jobs, v2.capacity, 3)) AS is_full
            FROM vendor_trade vt
            JOIN vendor v2 ON v2.vendor_id = vt.vendor_id
            JOIN "user" u2 ON u2.user_id = v2.vendor_id
            WHERE vt.trade_id = ar.trade_id
              AND v2.is_active = TRUE
              AND u2.is_active = TRUE
        ) v ON ar.trade_id IS NOT NULL
        LEFT JOIN LATERAL (
            SELECT COALESCE(array_agg(t2.name ORDER BY t2.name), '{}'::text[]) AS trades
            FROM vendor_trade vt2
            JOIN trade t2 ON t2.trade_id = vt2.trade_id
            WHERE vt2.vendor_id = v.vendor_id
        ) vt_all ON v.vendor_id IS NOT NULL
        ORDER BY
            ar.ticket_role_id ASC NULLS LAST,
            v.free_slots DESC NULLS LAST,
            v.active_load ASC NULLS LAST,
            v.company_name ASC NULLS LAST
        """,
        complaint_id,
        eff_zm_zone,
    )

    if not rows:
        raise not_found_exception("Complaint not found in your zone.")

    head = rows[0]
    roles_map: dict[int, dict[str, Any]] = {}
    for r in rows:
        tr_id = r["ticket_role_id"]
        if tr_id is None:
            continue
        if tr_id not in roles_map:
            roles_map[tr_id] = {
                "ticket_role_id": tr_id,
                "trade_id": r["trade_id"],
                "trade_name": r["trade_name"],
                "assigned_vendor_id": r["assigned_vendor_id"],
                "vendors": [],
            }
        if r["vendor_id"] is not None:
            roles_map[tr_id]["vendors"].append(
                {
                    "vendor_id": r["vendor_id"],
                    "company_name": r["company_name"],
                    "active_load": r["active_load"],
                    "max_concurrent_jobs": r["max_concurrent_jobs"],
                    "free_slots": r["free_slots"],
                    "is_full": bool(r["is_full"]),
                    "trades": list(r["trades"] or []),
                }
            )

    roles_list = list(roles_map.values())
    handled_by_gm = head["default_trade_id"] is None and len(roles_list) == 0

    return {
        "complaint_id": complaint_id,
        "version": head["version"],
        "priority": head["priority"] or head["category_severity"],
        "category_name": head["category_name"],
        "default_trade_id": head["default_trade_id"],
        "handled_by_gm": handled_by_gm,
        "message": "This category is handled by the GM" if handled_by_gm else None,
        "roles": roles_list,
    }


async def get_zone_complaints(
    conn: asyncpg.Connection,
    zone_id: int,
    status: str | None = None,
    phase: str | None = None,
    handler: str | None = None,
    priority: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    conditions = ["c.zone_id = $1"]
    params: list[Any] = [zone_id]

    for col, val in (
        ("c.status", status),
        ("c.phase::text", phase),
        ("c.handler::text", handler),
        ("c.priority::text", priority),
    ):
        if val:
            params.append(val)
            conditions.append(f"{col} = ${len(params)}")

    where_clause = " AND ".join(conditions)
    total = await conn.fetchval(f"SELECT COUNT(*) FROM complaint c WHERE {where_clause}", *params)

    offset = (page - 1) * page_size
    params.extend([page_size, offset])

    sql = f"""
        {_ZM_COMPLAINT_SELECT}
        WHERE {where_clause}
        ORDER BY c.complaint_id DESC
        LIMIT ${len(params) - 1} OFFSET ${len(params)}
    """
    rows = await conn.fetch(sql, *params)
    items = [_build_complaint_dict(dict(r), _parse_roles_json(r["roles_json"])) for r in rows]
    return items, total


async def get_complaint_by_id(
    conn: asyncpg.Connection,
    complaint_id: int,
    allowed_zone_id: int | None = None,
) -> dict[str, Any] | None:
    conditions = ["c.complaint_id = $1"]
    params: list[Any] = [complaint_id]

    if allowed_zone_id is not None:
        params.append(allowed_zone_id)
        conditions.append(f"c.zone_id = ${len(params)}")

    where_clause = " AND ".join(conditions)
    row = await conn.fetchrow(f"{_ZM_COMPLAINT_SELECT} WHERE {where_clause}", *params)
    if not row:
        return None
    return _build_complaint_dict(dict(row), _parse_roles_json(row["roles_json"]))


async def get_zm_queue(
    conn: asyncpg.Connection,
    zone_id: Optional[int],
    limit: int = 50,
) -> list[dict[str, Any]]:
    if zone_id is None:
        return []
    sql = f"""
        {_ZM_COMPLAINT_SELECT}
        WHERE c.zone_id = $1
          AND c.status NOT IN ('Closed', 'Withdrawn')
          AND (c.handler = 'ZM' OR c.phase = 'Verifying' OR c.status = 'Disputed')
    """
    rows = await conn.fetch(sql, zone_id)
    items = [_build_complaint_dict(dict(r), _parse_roles_json(r["roles_json"])) for r in rows]

    items.sort(
        key=lambda x: (
            -(x["queue_score"] or 0.0),
            x["submitted_at"],
            x["complaint_id"],
        )
    )
    return items[:limit]


async def get_zone_dashboard_metrics(
    conn: asyncpg.Connection,
    zone_id: Optional[int],
) -> dict[str, Any]:
    if zone_id is None:
        return {
            "total_zone_complaints": 0,
            "open_complaints": 0,
            "triage_count": 0,
            "assigned_count": 0,
            "verifying_count": 0,
            "disputed_count": 0,
            "breached_count": 0,
            "zone_id": None,
            "zone_name": "Unassigned",
        }

    z_name = await conn.fetchval("SELECT name FROM zone WHERE zone_id = $1", zone_id) or f"Zone {zone_id}"

    total = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE zone_id = $1", zone_id)
    open_c = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE zone_id = $1 AND status NOT IN ('Closed', 'Withdrawn')", zone_id)
    triage = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE zone_id = $1 AND phase = 'Triage' AND status = 'Reported'", zone_id)
    assigned = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE zone_id = $1 AND phase = 'Assigned'", zone_id)
    verifying = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE zone_id = $1 AND phase = 'Verifying'", zone_id)
    disputed = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE zone_id = $1 AND status = 'Disputed'", zone_id)

    breached = await conn.fetchval(
        """
        SELECT COUNT(*) FROM complaint
        WHERE zone_id = $1
          AND status NOT IN ('Closed', 'Withdrawn')
          AND (
            (first_accepted_at IS NULL AND response_due_at < NOW()) OR
            (first_accepted_at IS NOT NULL AND resolution_due_at IS NOT NULL AND resolution_due_at < NOW())
          )
        """,
        zone_id,
    )

    return {
        "total_zone_complaints": total,
        "open_complaints": open_c,
        "triage_count": triage,
        "assigned_count": assigned,
        "verifying_count": verifying,
        "disputed_count": disputed,
        "breached_count": breached,
        "zone_id": zone_id,
        "zone_name": z_name,
    }


async def get_all_vendors_with_trades(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            v.vendor_id,
            v.company_name,
            COALESCE(v.max_concurrent_jobs, v.capacity, 3) AS capacity,
            COALESCE(v.active_load, v.current_load, 0) AS current_load,
            (COALESCE(v.max_concurrent_jobs, v.capacity, 3) - COALESCE(v.active_load, v.current_load, 0)) AS free_slots,
            ARRAY_AGG(t.trade_id) AS trade_ids,
            ARRAY_AGG(t.name) AS trade_names
        FROM vendor v
        JOIN vendor_trade vt ON vt.vendor_id = v.vendor_id
        JOIN trade t ON t.trade_id = vt.trade_id
        WHERE v.is_active = TRUE
        GROUP BY v.vendor_id, v.company_name, v.capacity, v.max_concurrent_jobs, v.current_load, v.active_load
        ORDER BY free_slots DESC, v.company_name ASC
        """
    )
    return [dict(r) for r in rows]
