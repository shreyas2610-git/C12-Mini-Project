from __future__ import annotations

from datetime import timezone
from typing import Any

import asyncpg

from app.core.exceptions import not_found_exception
from app.data_access.gm.shared import (
    _PRIORITY_RANK_SQL,
    _derive_escalation_reasons,
    _now,
)
from app.data_access.parameters import get_param_float, get_param_int


async def list_gm_escalations(
    conn: asyncpg.Connection,
    include_closed_reopenable: bool = True,
) -> list[dict[str, Any]]:
    """Return Escalated / GM-desk tickets ordered by priority DESC, submitted_at ASC."""
    reopen_limit = await get_param_int(conn, "reopen_limit", 2)
    escalation_mult = await get_param_float(conn, "escalation_multiplier", 1.5)
    dispute_window_days = await get_param_int(conn, "dispute_window_days", 7)

    where_extra = ""
    if include_closed_reopenable:
        where_extra = (
            f" OR (c.status = 'Closed' AND c.closed_at IS NOT NULL "
            f"AND c.closed_at >= NOW() - make_interval(days => {int(dispute_window_days)}))"
        )

    rows = await conn.fetch(
        f"""
        SELECT
            c.complaint_id,
            c.title,
            c.description,
            c.status,
            c.phase::text AS phase,
            c.handler::text AS handler,
            c.priority::text AS priority,
            COALESCE(c.priority_score, 0) AS priority_score,
            c.urgent_flag,
            c.recurring_flag,
            c.escalated_flag,
            cat.is_sensitive,
            c.reopen_count,
            c.send_back_count,
            c.send_back_reason::text AS send_back_reason,
            c.resolution::text AS resolution,
            c.resolution_note,
            c.duplicate_of,
            c.zone_id,
            z.name AS zone_name,
            CASE WHEN c.flat_id IS NOT NULL THEN 'Flat' ELSE 'CommonArea' END AS location_type,
            tw.name AS tower_name,
            f.flat_number,
            ca.name AS common_area_name,
            c.category_id,
            cat.name AS category_name,
            cat.severity::text AS category_severity,
            cat.resolution_sla_h,
            res_u.full_name AS resident_name,
            zm_u.full_name AS zm_name,
            c.submitted_at,
            c.response_due_at,
            c.resolution_due_at,
            c.closed_at,
            c.disputed_at,
            c.dispute_due_at,
            c.version
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        JOIN zone z ON z.zone_id = c.zone_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower tw ON tw.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        LEFT JOIN "user" res_u ON res_u.user_id = c.raised_by
        LEFT JOIN "user" zm_u ON zm_u.user_id = z.zm_user_id
        WHERE (c.status = 'Escalated' OR (c.handler = 'GM' AND c.status != 'Closed')){where_extra}
        ORDER BY
            CASE WHEN c.status = 'Closed' THEN 1 ELSE 0 END ASC,
            COALESCE(c.priority_score, 0) DESC,
            {_PRIORITY_RANK_SQL} DESC,
            c.submitted_at ASC
        """
    )

    items = [dict(r) for r in rows]
    if not items:
        return []

    c_ids = [item["complaint_id"] for item in items]

    role_rows = await conn.fetch(
        """
        SELECT
            tr.ticket_role_id, tr.complaint_id, tr.trade_id, t.name AS trade_name,
            tr.vendor_id, u.full_name AS vendor_name, v.company_name,
            tr.role_status::text AS role_status,
            tr.offered_at, tr.accepted_at, tr.started_at, tr.done_at, tr.done_note
        FROM ticket_role tr
        JOIN trade t ON t.trade_id = tr.trade_id
        LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
        LEFT JOIN "user" u ON u.user_id = tr.vendor_id
        WHERE tr.complaint_id = ANY($1::int[])
        ORDER BY tr.ticket_role_id ASC
        """,
        c_ids,
    )
    roles_by_cid: dict[int, list[dict[str, Any]]] = {}
    for r in role_rows:
        rd = dict(r)
        roles_by_cid.setdefault(rd["complaint_id"], []).append(rd)

    hist_rows = await conn.fetch(
        """
        SELECT complaint_id, reason
        FROM status_history
        WHERE complaint_id = ANY($1::int[]) AND reason IS NOT NULL
        """,
        c_ids,
    )
    hist_reasons_by_cid: dict[int, list[str]] = {}
    for hr in hist_rows:
        hist_reasons_by_cid.setdefault(hr["complaint_id"], []).append(str(hr["reason"]))

    for item in items:
        cid = item["complaint_id"]
        item["roles"] = roles_by_cid.get(cid, [])
        if item["status"] == "Closed":
            item["escalation_reasons"] = ["closed (within reopen window)"]
        else:
            item["escalation_reasons"] = _derive_escalation_reasons(
                item, hist_reasons_by_cid.get(cid, []), reopen_limit, escalation_mult
            )
        item["escalation_reason"] = item["escalation_reasons"][0]

    return items


async def get_complaint_history_for_user(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return StatusHistory timeline (who, from, to, when, reason) respecting role scope."""
    c_row = await conn.fetchrow(
        "SELECT complaint_id, raised_by, zone_id FROM complaint WHERE complaint_id = $1",
        complaint_id,
    )
    if not c_row:
        raise not_found_exception(f"Complaint {complaint_id} not found.")

    role_name = user.get("role_name")
    if role_name == "Resident" and c_row["raised_by"] != user["user_id"]:
        raise not_found_exception(f"Complaint {complaint_id} not found.")
    if role_name == "ZM" and user.get("zone_id") is not None and c_row["zone_id"] != user["zone_id"]:
        raise not_found_exception(f"Complaint {complaint_id} not found.")

    rows = await conn.fetch(
        """
        SELECT
            sh.history_id,
            sh.ticket_role_id,
            sh.event_type::text AS event_type,
            sh.from_value,
            sh.to_value,
            sh.actor_role_id,
            r.name AS actor_role_name,
            sh.actor_user_id,
            u.full_name AS actor_name,
            sh.transition_id,
            sh.reason,
            sh.occurred_at
        FROM status_history sh
        JOIN role r ON r.role_id = sh.actor_role_id
        LEFT JOIN "user" u ON u.user_id = sh.actor_user_id
        WHERE sh.complaint_id = $1
        ORDER BY sh.occurred_at ASC, sh.history_id ASC
        """,
        complaint_id,
    )
    items: list[dict[str, Any]] = []
    for r in rows:
        hd = dict(r)
        if role_name == "Resident" and hd.get("event_type") == "FIELD_CHANGE" and hd.get("from_value") == "Others Review":
            hd["to_value"] = "SLA Assigned"
            hd["reason"] = "Complaint reviewed and assigned SLA by Helpdesk Coordinator"
        items.append(hd)
    return items


async def get_gm_ticket_detail(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
) -> dict[str, Any]:
    """Return complete ticket detail with history, vendor notes, photos, disputes and feedback."""
    row = await conn.fetchrow(
        """
        SELECT
            c.complaint_id, c.title, c.description, c.status, c.phase::text AS phase,
            c.handler::text AS handler, c.priority::text AS priority,
            COALESCE(c.priority_score, 0) AS priority_score,
            c.urgent_flag, c.recurring_flag, c.escalated_flag, cat.is_sensitive,
            c.reopen_count, c.send_back_count, c.send_back_reason::text AS send_back_reason,
            c.resolution::text AS resolution, c.resolution_note, c.duplicate_of,
            c.zone_id, z.name AS zone_name,
            CASE WHEN c.flat_id IS NOT NULL THEN 'Flat' ELSE 'CommonArea' END AS location_type,
            tw.name AS tower_name, f.flat_number, ca.name AS common_area_name,
            c.category_id, cat.name AS category_name, cat.severity::text AS category_severity,
            cat.resolution_sla_h,
            res_u.full_name AS resident_name, res_u.email AS resident_email, res_u.phone AS resident_phone,
            zm_u.full_name AS zm_name,
            c.clarification_question, c.clarification_reply,
            c.submitted_at, c.response_due_at, c.resolution_due_at,
            c.first_accepted_at, c.resolved_at, c.closed_at,
            c.disputed_at, c.dispute_due_at, c.version
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        JOIN zone z ON z.zone_id = c.zone_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower tw ON tw.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        LEFT JOIN "user" res_u ON res_u.user_id = c.raised_by
        LEFT JOIN "user" zm_u ON zm_u.user_id = z.zm_user_id
        WHERE c.complaint_id = $1
        """,
        complaint_id,
    )
    if not row:
        raise not_found_exception(f"Complaint {complaint_id} not found.")

    item = dict(row)
    cat_id = item["category_id"]
    reopen_limit = await get_param_int(conn, "reopen_limit", 2, category_id=cat_id)
    escalation_mult = await get_param_float(conn, "escalation_multiplier", 1.5, category_id=cat_id)
    dispute_window_days = await get_param_int(conn, "dispute_window_days", 7, category_id=cat_id)

    roles = await conn.fetch(
        """
        SELECT
            tr.ticket_role_id, tr.trade_id, t.name AS trade_name,
            tr.vendor_id, u.full_name AS vendor_name, v.company_name,
            tr.role_status::text AS role_status,
            tr.offered_at, tr.accepted_at, tr.started_at, tr.done_at, tr.done_note
        FROM ticket_role tr
        JOIN trade t ON t.trade_id = tr.trade_id
        LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
        LEFT JOIN "user" u ON u.user_id = tr.vendor_id
        WHERE tr.complaint_id = $1
        ORDER BY tr.ticket_role_id ASC
        """,
        complaint_id,
    )
    item["roles"] = [dict(r) for r in roles]

    history = await get_complaint_history_for_user(conn, complaint_id, user)
    item["history"] = history

    try:
        vnotes = await conn.fetch(
            """
            SELECT
                vn.note_id, vn.ticket_role_id, t.name AS trade_name,
                vn.vendor_id, u.full_name AS vendor_name, v.company_name,
                vn.note, vn.created_at
            FROM vendor_note vn
            JOIN ticket_role tr ON tr.ticket_role_id = vn.ticket_role_id
            JOIN trade t ON t.trade_id = tr.trade_id
            JOIN "user" u ON u.user_id = vn.vendor_id
            LEFT JOIN vendor v ON v.vendor_id = vn.vendor_id
            WHERE tr.complaint_id = $1
            ORDER BY vn.created_at ASC
            """,
            complaint_id,
        )
        item["vendor_notes"] = [dict(n) for n in vnotes]
    except asyncpg.exceptions.UndefinedTableError:
        item["vendor_notes"] = []

    attachments = await conn.fetch(
        """
        SELECT
            a.attachment_id, a.ticket_role_id, a.uploaded_by,
            u.full_name AS uploader_name, r.name AS uploader_role,
            a.file_ref, a.caption, a.uploaded_at
        FROM attachment a
        JOIN "user" u ON u.user_id = a.uploaded_by
        JOIN role r ON r.role_id = u.role_id
        WHERE a.complaint_id = $1
        ORDER BY a.uploaded_at ASC
        """,
        complaint_id,
    )
    item["attachments"] = [dict(a) for a in attachments]

    disputes_and_feedback = [
        h for h in history
        if (
            "disput" in (h.get("reason") or "").lower()
            or "reject" in (h.get("reason") or "").lower()
            or "rework" in (h.get("reason") or "").lower()
            or "send back" in (h.get("reason") or "").lower()
            or "clarification" in (h.get("reason") or "").lower()
            or h.get("to_value") == "Disputed"
            or h.get("from_value") == "Disputed"
            or h.get("event_type") == "CONFIRMED"
        )
    ]
    item["disputes_and_feedback"] = disputes_and_feedback

    if item["status"] == "Closed" and item["closed_at"]:
        closed_utc = item["closed_at"] if item["closed_at"].tzinfo else item["closed_at"].replace(tzinfo=timezone.utc)
        within_window = (_now() - closed_utc).total_seconds() <= dispute_window_days * 86400
    else:
        within_window = False
    item["dispute_window_days"] = dispute_window_days
    item["within_reopen_window"] = within_window

    reasons = _derive_escalation_reasons(
        item, [h.get("reason") or "" for h in history], reopen_limit, escalation_mult
    )
    item["escalation_reasons"] = reasons
    item["escalation_reason"] = reasons[0]

    return item
