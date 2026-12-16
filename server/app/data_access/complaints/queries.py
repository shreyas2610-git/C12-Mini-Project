from __future__ import annotations

import json
from typing import Any, Optional

import asyncpg

from app.data_access.complaints.scoring import (
    _compute_queue_score,
    _derive_effective_severity_and_level,
)

_ROLES_JSON_SQL = """
    COALESCE(
        (
            SELECT json_agg(
                json_build_object(
                    'ticket_role_id', tr.ticket_role_id,
                    'trade_id', tr.trade_id,
                    'trade_name', t.name,
                    'vendor_id', tr.vendor_id,
                    'vendor_name', v.company_name,
                    'role_status', tr.role_status::text,
                    'done_note', tr.done_note
                )
                ORDER BY tr.ticket_role_id ASC
            )
            FROM ticket_role tr
            JOIN trade t ON t.trade_id = tr.trade_id
            LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
            WHERE tr.complaint_id = c.complaint_id
        ),
        '[]'::json
    ) AS roles_json
"""

_ZM_COMPLAINT_SELECT = f"""
    SELECT
        c.*,
        z.name AS zone_name,
        cc.name AS category_name,
        cc.severity::text AS category_severity,
        cc.response_sla_h,
        tw.name AS tower_name,
        f.flat_number,
        ca.name AS common_area_name,
        {_ROLES_JSON_SQL}
    FROM complaint c
    JOIN zone z ON z.zone_id = c.zone_id
    JOIN complaint_category cc ON cc.category_id = c.category_id
    LEFT JOIN flat f ON f.flat_id = c.flat_id
    LEFT JOIN tower tw ON tw.tower_id = f.tower_id
    LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
"""


async def get_all_categories(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            c.category_id,
            c.name,
            c.severity::text AS severity,
            c.level,
            c.severity_points,
            c.response_sla_h,
            c.resolution_sla_h,
            c.is_sensitive,
            c.default_trade_id,
            t.name AS trade_name
        FROM complaint_category c
        LEFT JOIN trade t ON t.trade_id = c.default_trade_id
        WHERE c.is_active = TRUE
        ORDER BY c.level DESC, c.name ASC
        """
    )
    return [dict(r) for r in rows]


async def get_all_common_areas(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            ca.common_area_id,
            ca.name,
            ca.zone_id,
            z.name AS zone_name
        FROM common_area ca
        JOIN zone z ON z.zone_id = ca.zone_id
        ORDER BY z.name, ca.name
        """
    )
    return [dict(r) for r in rows]


async def list_complaints(
    conn: asyncpg.Connection,
    raised_by: Optional[int] = None,
    handler: Optional[str] = None,
    status: Optional[str] = None,
    phase: Optional[str] = None,
    zone_id: Optional[int] = None,
    queue_mode: bool = False,
    others_pending: Optional[bool] = None,
) -> list[dict[str, Any]]:
    query = """
        SELECT
            c.complaint_id,
            c.title,
            c.description,
            c.category_id,
            cat.name AS category_name,
            cat.severity::text AS severity,
            cat.level,
            c.priority::text AS priority,
            c.priority_score,
            c.urgent_flag,
            c.needs_priority_review,
            c.recurring_flag,
            c.escalated_flag,
            c.status,
            c.phase::text AS phase,
            c.handler::text AS handler,
            c.flat_id,
            f.flat_number,
            t.name AS tower_name,
            c.common_area_id,
            ca.name AS common_area_name,
            c.zone_id,
            z.name AS zone_name,
            c.submitted_at,
            c.response_due_at,
            c.resolution_due_at,
            c.clarification_question,
            c.clarification_reply,
            c.clarification_due_at,
            c.reopen_count,
            c.version,
            c.resolution::text AS resolution,
            c.resolution_note
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        JOIN zone z ON z.zone_id = c.zone_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower t ON t.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        WHERE 1=1
    """
    params: list[Any] = []
    filters = [
        ("c.raised_by", raised_by),
        ("c.handler::text", handler),
        ("c.status", status),
        ("c.phase::text", phase),
        ("c.zone_id", zone_id),
        ("c.needs_priority_review", others_pending),
    ]
    for col, val in filters:
        if val is not None:
            params.append(val)
            query += f" AND {col} = ${len(params)}"

    if queue_mode:
        # Coordinator Triage Queue: excludes unreviewed Others tickets until prioritized
        query += " AND c.needs_priority_review = FALSE ORDER BY c.priority_score DESC, c.response_due_at ASC, c.submitted_at DESC"
    else:
        query += " ORDER BY c.submitted_at DESC"

    rows = await conn.fetch(query, *params)
    complaints = [dict(r) for r in rows]

    if not complaints:
        return []

    c_ids = [c["complaint_id"] for c in complaints]
    role_rows = await conn.fetch(
        """
        SELECT
            tr.ticket_role_id,
            tr.complaint_id,
            tr.trade_id,
            t.name AS trade_name,
            tr.vendor_id,
            v.company_name,
            tr.role_status::text AS role_status
        FROM ticket_role tr
        JOIN trade t ON t.trade_id = tr.trade_id
        LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
        WHERE tr.complaint_id = ANY($1::int[])
        ORDER BY t.name
        """,
        c_ids,
    )
    role_map: dict[int, list[dict[str, Any]]] = {}
    for r in role_rows:
        cid = r["complaint_id"]
        role_map.setdefault(cid, []).append({
            "ticket_role_id": r["ticket_role_id"],
            "trade_id": r["trade_id"],
            "trade_name": r["trade_name"],
            "vendor_id": r["vendor_id"],
            "company_name": r["company_name"],
            "role_status": r["role_status"],
        })

    for c in complaints:
        sev, lvl = _derive_effective_severity_and_level(c)
        c["severity"] = sev
        c["level"] = lvl
        c["location_type"] = "Flat" if c.get("flat_id") is not None else "CommonArea"
        c["roles"] = role_map.get(c["complaint_id"], [])

    return complaints


async def get_complaint_detail(
    conn: asyncpg.Connection,
    complaint_id: int,
    user_id: Optional[int] = None,
    is_resident: bool = False,
) -> Optional[dict[str, Any]]:
    row = await conn.fetchrow(
        """
        SELECT
            c.complaint_id,
            c.raised_by,
            c.title,
            c.description,
            c.category_id,
            cat.name AS category_name,
            cat.severity::text AS severity,
            cat.level,
            c.priority::text AS priority,
            c.priority_score,
            c.urgent_flag,
            c.needs_priority_review,
            c.recurring_flag,
            c.escalated_flag,
            c.status,
            c.phase::text AS phase,
            c.handler::text AS handler,
            c.flat_id,
            f.flat_number,
            t.name AS tower_name,
            c.common_area_id,
            ca.name AS common_area_name,
            c.zone_id,
            z.name AS zone_name,
            c.submitted_at,
            c.response_due_at,
            c.resolution_due_at,
            c.clarification_question,
            c.clarification_reply,
            c.clarification_due_at,
            c.reopen_count,
            c.version,
            c.resolution::text AS resolution,
            c.resolution_note
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        JOIN zone z ON z.zone_id = c.zone_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower t ON t.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        WHERE c.complaint_id = $1
        """,
        complaint_id,
    )
    if not row:
        return None

    complaint = dict(row)
    sev, lvl = _derive_effective_severity_and_level(complaint)
    complaint["severity"] = sev
    complaint["level"] = lvl
    if is_resident and user_id and complaint["raised_by"] != user_id:
        return None

    roles = await conn.fetch(
        """
        SELECT
            tr.ticket_role_id,
            tr.trade_id,
            t.name AS trade_name,
            tr.vendor_id,
            v.company_name,
            tr.role_status::text AS role_status
        FROM ticket_role tr
        JOIN trade t ON t.trade_id = tr.trade_id
        LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
        WHERE tr.complaint_id = $1
        ORDER BY t.name
        """,
        complaint_id,
    )
    complaint["roles"] = [dict(r) for r in roles]

    attachments = await conn.fetch(
        """
        SELECT attachment_id, file_ref, caption, uploaded_at
        FROM attachment
        WHERE complaint_id = $1
        ORDER BY uploaded_at ASC
        """,
        complaint_id,
    )
    complaint["attachments"] = [dict(a) for a in attachments]

    history = await conn.fetch(
        """
        SELECT
            sh.history_id,
            sh.event_type::text AS event_type,
            sh.from_value,
            sh.to_value,
            r.name AS actor_role_name,
            sh.reason,
            sh.occurred_at
        FROM status_history sh
        JOIN role r ON r.role_id = sh.actor_role_id
        WHERE sh.complaint_id = $1
        ORDER BY sh.occurred_at ASC
        """,
        complaint_id,
    )
    complaint["history"] = []
    for h in history:
        hd = dict(h)
        if is_resident and hd.get("event_type") == "FIELD_CHANGE" and hd.get("from_value") == "Others Review":
            hd["to_value"] = "SLA Assigned"
            hd["reason"] = "Complaint reviewed and assigned SLA by Helpdesk Coordinator"
        complaint["history"].append(hd)

    return complaint


async def get_complaint_roles(conn: asyncpg.Connection, complaint_id: int) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            tr.ticket_role_id,
            tr.trade_id,
            t.name AS trade_name,
            tr.vendor_id,
            v.company_name AS vendor_name,
            tr.role_status::text AS role_status,
            tr.done_note
        FROM ticket_role tr
        JOIN trade t ON t.trade_id = tr.trade_id
        LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
        WHERE tr.complaint_id = $1
        ORDER BY tr.ticket_role_id ASC
        """,
        complaint_id,
    )
    return [dict(r) for r in rows]


def _parse_roles_json(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    if isinstance(raw, str):
        return json.loads(raw)
    return list(raw)


def _build_complaint_dict(row: dict[str, Any], roles: list[dict[str, Any]]) -> dict[str, Any]:
    loc_type = "Flat" if row.get("flat_id") is not None else "CommonArea"
    score = _compute_queue_score(
        row["submitted_at"],
        row.get("response_sla_h"),
        row.get("priority"),
        row.get("category_severity"),
    )
    return {
        "complaint_id": row["complaint_id"],
        "title": row.get("title") or f"Complaint #{row['complaint_id']}",
        "description": row["description"],
        "status": str(row["status"]),
        "phase": str(row["phase"]) if row.get("phase") is not None else None,
        "handler": str(row["handler"]),
        "priority": str(row["priority"]) if row.get("priority") is not None else None,
        "priority_score": row.get("priority_score"),
        "submitted_at": row["submitted_at"],
        "response_due_at": row.get("response_due_at"),
        "resolution_due_at": row.get("resolution_due_at"),
        "confirm_due_at": row.get("confirm_due_at"),
        "zone_id": row["zone_id"],
        "zone_name": row.get("zone_name"),
        "location_type": loc_type,
        "tower_name": row.get("tower_name"),
        "flat_number": row.get("flat_number"),
        "common_area_name": row.get("common_area_name"),
        "category_id": row["category_id"],
        "category_name": row.get("category_name"),
        "category_severity": str(row.get("category_severity")) if row.get("category_severity") is not None else None,
        "confirmed_by": row.get("confirmed_by"),
        "confirmed_at": row.get("confirmed_at"),
        "send_back_count": row.get("send_back_count", 0),
        "send_back_reason": str(row["send_back_reason"]) if row.get("send_back_reason") is not None else None,
        "reopen_count": row.get("reopen_count", 0),
        "resolution": str(row["resolution"]) if row.get("resolution") is not None else None,
        "resolution_note": row.get("resolution_note"),
        "escalated_flag": bool(row.get("escalated_flag", False)),
        "recurring_flag": bool(row.get("recurring_flag", False)),
        "needs_priority_review": bool(row.get("needs_priority_review", False)),
        "duplicate_of": row.get("duplicate_of"),
        "version": row.get("version", 1),
        "queue_score": score,
        "roles": roles,
    }


async def _map_complaint_row(conn: asyncpg.Connection, r: Any) -> dict[str, Any]:
    row = dict(r)
    if "roles_json" in row:
        roles = _parse_roles_json(row["roles_json"])
    else:
        roles = await get_complaint_roles(conn, row["complaint_id"])
    return _build_complaint_dict(row, roles)
