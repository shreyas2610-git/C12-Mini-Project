from __future__ import annotations

"""GM Portal & Admin data access layer (Part A Escalation Desk + Part B Dashboard/Audit/Admin)."""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import asyncpg
from fastapi import HTTPException

from app.auth.passwords import hash_password
from app.core.exceptions import (
    StructuredHTTPException,
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)
from app.data_access.parameters import get_param_float, get_param_int

GM_ROLE_ID = 5

_PRIORITY_RANK_SQL = """
    CASE COALESCE(c.priority::text, cat.severity::text, 'Low')
        WHEN 'Critical' THEN 4
        WHEN 'High'     THEN 3
        WHEN 'Medium'   THEN 2
        ELSE 1
    END
"""

_SEVERITY_DEFAULTS: dict[str, tuple[int, int]] = {
    "Low": (1, 12),
    "Medium": (2, 24),
    "High": (4, 48),
    "Critical": (5, 60),
}

_POSITIVE_PARAM_KEYS = {
    "aging_max_points",
    "dispute_window_days",
    "escalation_multiplier",
    "otp_expiry_minutes",
    "otp_max_attempts",
    "recurring_limit",
    "recurring_window_days",
    "rework_limit",
    "severity_step",
    "sla_job_minutes",
    "confirm_window_h",
    "dispute_decision_h",
    "clarify_window_h",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_escalated_desk(row: asyncpg.Record | dict[str, Any]) -> bool:
    """E5 rule: GM acts only on tickets on the escalation/GM desk (not Closed)."""
    status = str(row["status"])
    if status == "Closed":
        return False
    return status == "Escalated" or str(row["handler"]) == "GM"


async def _lookup_transition_id(
    conn: asyncpg.Connection,
    from_status: Optional[str],
    to_status: str,
) -> Optional[int]:
    if not from_status:
        return None
    return await conn.fetchval(
        """
        SELECT transition_id
        FROM transition
        WHERE from_status = $1 AND to_status = $2 AND actor_role_id = $3
        LIMIT 1
        """,
        from_status,
        to_status,
        GM_ROLE_ID,
    )


async def _log_gm_history(
    conn: asyncpg.Connection,
    complaint_id: int,
    event_type: str,
    from_value: Optional[str],
    to_value: str,
    gm_user_id: int,
    reason: Optional[str] = None,
    from_status_for_tx: Optional[str] = None,
    to_status_for_tx: Optional[str] = None,
) -> None:
    tx_id = None
    if from_status_for_tx and to_status_for_tx:
        tx_id = await _lookup_transition_id(conn, from_status_for_tx, to_status_for_tx)
    await conn.execute(
        """
        INSERT INTO status_history (
            complaint_id, event_type, from_value, to_value,
            actor_role_id, actor_user_id, transition_id, reason, occurred_at
        )
        VALUES ($1, $2::event_type, $3, $4, $5, $6, $7, $8, NOW())
        """,
        complaint_id,
        event_type,
        from_value,
        to_value,
        GM_ROLE_ID,
        gm_user_id,
        tx_id,
        reason,
    )


def _derive_escalation_reasons(
    row: dict[str, Any],
    history_reasons: list[str],
    reopen_limit: int,
    escalation_mult: float,
) -> list[str]:
    """Derive human-readable escalation reasons from live fields + status_history."""
    reasons: list[str] = []
    joined_hist = " | ".join(r.lower() for r in history_reasons if r)

    if str(row.get("status")) == "Disputed" or row.get("disputed_at") is not None or "disput" in joined_hist:
        reasons.append("disputed flagged ticket")

    if int(row.get("reopen_count") or 0) >= reopen_limit or "reopen limit" in joined_hist or "rework limit" in joined_hist:
        reasons.append("reopen limit reached")

    if int(row.get("send_back_count") or 0) >= 2 or "second send-back" in joined_hist:
        reasons.append("second send-back")

    eff_sev = str(row.get("priority") or row.get("category_severity") or "")
    if bool(row.get("is_sensitive")) or (bool(row.get("recurring_flag")) and eff_sev == "Critical"):
        reasons.append("recurring Critical/sensitive")

    # 1.5x SLA check (using resolution SLA or response SLA)
    sla_breached_1_5x = "1.5" in joined_hist
    res_sla_h = row.get("resolution_sla_h")
    sub_at = row.get("submitted_at")
    if not sla_breached_1_5x and res_sla_h and sub_at:
        sub_utc = sub_at if sub_at.tzinfo else sub_at.replace(tzinfo=timezone.utc)
        elapsed_h = (_now() - sub_utc).total_seconds() / 3600.0
        if elapsed_h >= escalation_mult * float(res_sla_h):
            sla_breached_1_5x = True
    if sla_breached_1_5x:
        reasons.append("1.5x SLA")

    if not reasons or "manual" in joined_hist or "escalated to gm" in joined_hist:
        if "manual" not in reasons and not reasons:
            reasons.append("manual")
        elif "escalated to gm" in joined_hist and "manual" not in reasons:
            reasons.append("manual")

    return reasons


# ══════════════════════════════════════════════════════════════════════════════
# PART A: ESCALATION DESK & COMPLAINT HISTORY
# ══════════════════════════════════════════════════════════════════════════════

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


# ── Part A Actions (E5 Enforced) ──────────────────────────────────────────────

async def gm_resolve_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    gm_user_id: int,
    resolution: str,
    note: str,
    expected_version: Optional[int] = None,
    duplicate_of: Optional[int] = None,
) -> dict[str, Any]:
    """Close an Escalated / GM-desk ticket as Resolved(Fixed), Invalid, Duplicate, or Unresolved."""
    if not note or not note.strip():
        raise bad_request_exception("Resolution note is required.")

    res_map = {
        "Resolved": "Fixed",
        "Fixed": "Fixed",
        "Invalid": "Invalid",
        "Duplicate": "Duplicate",
        "Unresolved": "Unresolved",
    }
    if resolution not in res_map:
        raise bad_request_exception("Resolution must be one of Resolved, Invalid, Duplicate, or Unresolved.")
    db_res = res_map[resolution]

    async with conn.transaction():
        row = await conn.fetchrow(
            """
            SELECT complaint_id, status, phase::text AS phase, handler::text AS handler,
                   category_id, raised_by, version
            FROM complaint
            WHERE complaint_id = $1
            FOR UPDATE
            """,
            complaint_id,
        )
        if not row:
            raise not_found_exception(f"Complaint {complaint_id} not found.")
        if not _is_escalated_desk(row):
            raise HTTPException(
                status_code=422,
                detail=f"GM can act only on Escalated tickets (current status={row['status']}, handler={row['handler']}).",
            )
        if expected_version is not None and row["version"] != expected_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        if db_res == "Duplicate" and duplicate_of is not None:
            if duplicate_of == complaint_id:
                raise bad_request_exception("A complaint cannot duplicate itself.")
            orig = await conn.fetchval("SELECT 1 FROM complaint WHERE complaint_id = $1", duplicate_of)
            if not orig:
                raise not_found_exception(f"Duplicate reference ticket #{duplicate_of} not found.")

        dispute_window_days = await get_param_int(
            conn, "dispute_window_days", 7, category_id=row["category_id"]
        )
        clean_note = note.strip()

        # Release any In Progress vendor slots held by roles on this closed complaint
        in_prog_vendors = await conn.fetch(
            "SELECT vendor_id FROM ticket_role WHERE complaint_id = $1 AND role_status = 'In Progress' AND vendor_id IS NOT NULL",
            complaint_id,
        )
        for iv in in_prog_vendors:
            await conn.execute(
                "UPDATE vendor SET active_load = GREATEST(0, COALESCE(active_load, 0) - 1) WHERE vendor_id = $1",
                iv["vendor_id"],
            )
        await conn.execute(
            "UPDATE ticket_role SET role_status = 'Done', done_at = COALESCE(done_at, NOW()) WHERE complaint_id = $1 AND role_status != 'Done'",
            complaint_id,
        )

        if db_res in ("Duplicate", "Invalid", "Unresolved"):
            await conn.execute(
                """
                UPDATE complaint
                SET status = 'Closed',
                    phase = NULL,
                    confirm_due_at = NULL,
                    handler = 'GM',
                    resolution = $2::resolution_type,
                    resolution_note = $3,
                    duplicate_of = COALESCE($4, duplicate_of),
                    resolved_at = COALESCE(resolved_at, NOW()),
                    closed_at = NOW(),
                    dispute_due_at = NOW() + make_interval(days => $5),
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                db_res,
                clean_note,
                duplicate_of,
                dispute_window_days,
            )
        else:
            await conn.execute(
                """
                UPDATE complaint
                SET status = 'Closed',
                    phase = NULL,
                    confirm_due_at = NULL,
                    dispute_due_at = NULL,
                    handler = 'GM',
                    resolution = 'Fixed'::resolution_type,
                    resolution_note = $2,
                    resolved_at = COALESCE(resolved_at, NOW()),
                    closed_at = NOW(),
                    confirmed_by = COALESCE(confirmed_by, $3),
                    confirmed_at = COALESCE(confirmed_at, NOW()),
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                clean_note,
                gm_user_id,
            )

        await _log_gm_history(
            conn,
            complaint_id,
            "STATUS_CHANGE",
            str(row["status"]),
            "Closed",
            gm_user_id,
            reason=f"Closed by GM ({resolution}): {clean_note}",
            from_status_for_tx=str(row["status"]),
            to_status_for_tx="Closed",
        )

        await conn.execute(
            """
            INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
            VALUES ($1, $2, 'STATUS_UPDATE', 'Complaint Closed by GM', $3)
            """,
            row["raised_by"],
            complaint_id,
            f"Your complaint #{complaint_id} was closed as {resolution}: {clean_note}",
        )

    return await get_gm_ticket_detail(conn, complaint_id, {"role_name": "GM", "user_id": gm_user_id})


async def gm_send_back_to_zm(
    conn: asyncpg.Connection,
    complaint_id: int,
    gm_user_id: int,
    reason: str,
    expected_version: Optional[int] = None,
) -> dict[str, Any]:
    """Send an Escalated ticket back to the Zone Manager (-> Reported / Triage / ZM)."""
    if not reason or not reason.strip():
        raise bad_request_exception("Reason is required when sending back to Zone Manager.")

    clean_reason = reason.strip()
    async with conn.transaction():
        row = await conn.fetchrow(
            """
            SELECT complaint_id, status, phase::text AS phase, handler::text AS handler,
                   zone_id, version
            FROM complaint
            WHERE complaint_id = $1
            FOR UPDATE
            """,
            complaint_id,
        )
        if not row:
            raise not_found_exception(f"Complaint {complaint_id} not found.")
        if not _is_escalated_desk(row):
            raise HTTPException(
                status_code=422,
                detail=f"GM can send back only Escalated tickets (current status={row['status']}, handler={row['handler']}).",
            )
        if expected_version is not None and row["version"] != expected_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        await conn.execute(
            """
            UPDATE complaint
            SET status = 'Reported',
                phase = 'Triage',
                handler = 'ZM',
                resolution = NULL,
                resolution_note = NULL,
                confirm_due_at = NULL,
                dispute_due_at = NULL,
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
        )

        await _log_gm_history(
            conn,
            complaint_id,
            "STATUS_CHANGE",
            str(row["status"]),
            "Reported",
            gm_user_id,
            reason=f"GM delegated/sent back to Zone Manager: {clean_reason}",
            from_status_for_tx=str(row["status"]),
            to_status_for_tx="Reported",
        )

        zm_uid = await conn.fetchval("SELECT zm_user_id FROM zone WHERE zone_id = $1", row["zone_id"])
        if zm_uid:
            await conn.execute(
                """
                INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
                VALUES ($1, $2, 'STATUS_UPDATE', 'Complaint Returned by GM', $3)
                """,
                zm_uid,
                complaint_id,
                f"GM sent complaint #{complaint_id} back to your queue: {clean_reason}",
            )

    return await get_gm_ticket_detail(conn, complaint_id, {"role_name": "GM", "user_id": gm_user_id})


async def gm_reassign_vendors(
    conn: asyncpg.Connection,
    complaint_id: int,
    gm_user_id: int,
    current_version: int,
    roles_input: list[dict[str, int]],
    priority: Optional[str] = None,
    due_at: Optional[datetime] = None,
    reason: Optional[str] = None,
) -> dict[str, Any]:
    """GM directly reassigns vendors on an Escalated ticket -> In Progress / Assigned."""
    if not roles_input:
        raise bad_request_exception("At least one trade role and vendor must be specified.")

    async with conn.transaction():
        row = await conn.fetchrow(
            """
            SELECT complaint_id, status, phase::text AS phase, handler::text AS handler,
                   priority::text AS priority, category_id, version, confirmed_by
            FROM complaint
            WHERE complaint_id = $1
            FOR UPDATE
            """,
            complaint_id,
        )
        if not row:
            raise not_found_exception(f"Complaint {complaint_id} not found.")
        if not _is_escalated_desk(row):
            raise HTTPException(
                status_code=422,
                detail=f"GM can reassign only Escalated tickets (current status={row['status']}, handler={row['handler']}).",
            )

        eff_priority = priority or row["priority"]
        if not eff_priority:
            eff_priority = await conn.fetchval(
                "SELECT severity::text FROM complaint_category WHERE category_id = $1",
                row["category_id"],
            ) or "Medium"

        resolved_roles: list[dict[str, Any]] = []
        seen_trades: set[int] = set()
        for r_in in roles_input:
            tr_id = r_in.get("ticket_role_id")
            t_id = r_in.get("trade_id")
            v_id = int(r_in["vendor_id"])

            if tr_id is not None:
                tr_row = await conn.fetchrow(
                    "SELECT tr.trade_id, t.name AS trade_name, tr.complaint_id FROM ticket_role tr JOIN trade t ON t.trade_id = tr.trade_id WHERE tr.ticket_role_id = $1",
                    int(tr_id),
                )
                if not tr_row or tr_row["complaint_id"] != complaint_id:
                    raise StructuredHTTPException(422, "vendor_not_eligible", f"Role {tr_id} does not belong to complaint #{complaint_id}.")
                eff_t_id = int(tr_row["trade_id"])
                eff_t_name = str(tr_row["trade_name"])
            else:
                t_row = await conn.fetchrow("SELECT trade_id, name FROM trade WHERE trade_id = $1", int(t_id))
                if not t_row:
                    raise StructuredHTTPException(422, "vendor_not_eligible", f"Trade {t_id} does not exist.")
                eff_t_id = int(t_row["trade_id"])
                eff_t_name = str(t_row["name"])

            if eff_t_id in seen_trades:
                raise StructuredHTTPException(422, "vendor_not_eligible", f"Duplicate trade role {eff_t_name}.")
            seen_trades.add(eff_t_id)

            v_row = await conn.fetchrow(
                """
                SELECT v.vendor_id, v.company_name, v.is_active, u.is_active AS user_active,
                       COALESCE(v.max_concurrent_jobs, v.capacity, 3) AS max_cap,
                       COALESCE(v.active_load, 0) AS active_load
                FROM vendor v
                JOIN "user" u ON u.user_id = v.vendor_id
                WHERE v.vendor_id = $1
                """,
                v_id,
            )
            if not v_row or not v_row["is_active"] or not v_row["user_active"]:
                raise StructuredHTTPException(422, "vendor_not_eligible", f"Vendor is inactive or does not do {eff_t_name}")
            has_trade = await conn.fetchval(
                "SELECT 1 FROM vendor_trade WHERE vendor_id = $1 AND trade_id = $2",
                v_id,
                eff_t_id,
            )
            if not has_trade:
                raise StructuredHTTPException(422, "vendor_not_eligible", f"Vendor does not do {eff_t_name}")

            resolved_roles.append(
                {
                    "trade_id": eff_t_id,
                    "trade_name": eff_t_name,
                    "vendor_id": v_id,
                    "company_name": str(v_row["company_name"]),
                    "max_cap": int(v_row["max_cap"]),
                    "active_load": int(v_row["active_load"]),
                }
            )

        if row["version"] != current_version:
            raise StructuredHTTPException(409, "version_conflict", "Complaint was modified concurrently. Please refresh.")

        for rr in resolved_roles:
            if rr["active_load"] >= rr["max_cap"]:
                raise StructuredHTTPException(409, "vendor_full", f"Vendor {rr['company_name']} is already at full capacity.")

        # Release any In Progress slots held by old roles on this complaint
        old_in_prog = await conn.fetch(
            "SELECT vendor_id FROM ticket_role WHERE complaint_id = $1 AND role_status = 'In Progress' AND vendor_id IS NOT NULL",
            complaint_id,
        )
        for old_r in old_in_prog:
            await conn.execute(
                "UPDATE vendor SET active_load = GREATEST(0, COALESCE(active_load, 0) - 1) WHERE vendor_id = $1",
                old_r["vendor_id"],
            )

        await conn.execute("DELETE FROM ticket_role WHERE complaint_id = $1", complaint_id)

        offer_h = await get_param_int(
            conn,
            "vendor_reply_critical_h" if eff_priority == "Critical" else "vendor_reply_other_h",
            2 if eff_priority == "Critical" else 12,
        )

        pairs_summary: list[str] = []
        for rr in resolved_roles:
            await conn.execute(
                """
                INSERT INTO ticket_role (
                    complaint_id, trade_id, vendor_id, role_status, assigned_by,
                    offered_at, offer_due_at
                )
                VALUES ($1, $2, $3, 'Open', $4, NOW(), NOW() + make_interval(hours => $5))
                """,
                complaint_id,
                rr["trade_id"],
                rr["vendor_id"],
                gm_user_id,
                offer_h,
            )
            await conn.execute(
                """
                INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
                VALUES ($1, $2, 'STATUS_UPDATE', 'GM Assigned Job Offer', $3)
                """,
                rr["vendor_id"],
                complaint_id,
                f"GM assigned Complaint #{complaint_id} ({rr['trade_name']}, {eff_priority} priority) to you.",
            )
            pairs_summary.append(f"{rr['trade_name']}: {rr['company_name']}")

        await conn.execute(
            """
            UPDATE complaint
            SET status = 'In Progress',
                phase = 'Assigned',
                handler = 'GM',
                escalated_flag = TRUE,
                priority = $2::severity_level,
                resolution = NULL,
                resolution_note = NULL,
                confirm_due_at = NULL,
                dispute_due_at = NULL,
                first_accepted_at = COALESCE(first_accepted_at, NOW()),
                resolution_due_at = COALESCE($3, resolution_due_at),
                confirmed_by = COALESCE(confirmed_by, $4),
                confirmed_at = COALESCE(confirmed_at, NOW()),
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
            eff_priority,
            due_at,
            gm_user_id,
        )

        base_reason = (reason or "").strip() or f"Reassigned vendors directly by GM ({eff_priority} priority)"
        log_reason = f"{base_reason} — {'; '.join(pairs_summary)}" if pairs_summary else base_reason
        await _log_gm_history(
            conn,
            complaint_id,
            "STATUS_CHANGE",
            str(row["status"]),
            "In Progress",
            gm_user_id,
            reason=log_reason,
            from_status_for_tx=str(row["status"]),
            to_status_for_tx="In Progress",
        )

    return await get_gm_ticket_detail(conn, complaint_id, {"role_name": "GM", "user_id": gm_user_id})


async def gm_add_internal_note(
    conn: asyncpg.Connection,
    complaint_id: int,
    gm_user_id: int,
    note: str,
    expected_version: Optional[int] = None,
) -> dict[str, Any]:
    """Record GM internal handling note (Handle Personally workflow) via E5."""
    if not note or not note.strip():
        raise bad_request_exception("Internal note text is required.")

    clean_note = note.strip()
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT complaint_id, status, handler::text AS handler, version FROM complaint WHERE complaint_id = $1 FOR UPDATE",
            complaint_id,
        )
        if not row:
            raise not_found_exception(f"Complaint {complaint_id} not found.")
        if not _is_escalated_desk(row):
            raise HTTPException(
                status_code=422,
                detail=f"GM can add handling notes only on Escalated tickets (current status={row['status']}).",
            )
        if expected_version is not None and row["version"] != expected_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        await conn.execute(
            "UPDATE complaint SET handler = 'GM', version = version + 1 WHERE complaint_id = $1",
            complaint_id,
        )
        await _log_gm_history(
            conn,
            complaint_id,
            "FIELD_CHANGE",
            str(row["status"]),
            "GM Internal Note",
            gm_user_id,
            reason=f"Handled personally by GM: {clean_note}",
        )

    return await get_gm_ticket_detail(conn, complaint_id, {"role_name": "GM", "user_id": gm_user_id})


async def gm_reopen_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    gm_user_id: int,
    reason: str,
    expected_version: Optional[int] = None,
) -> dict[str, Any]:
    """Reopen a Closed ticket within dispute_window_days (read live from parameter table)."""
    if not reason or not reason.strip():
        raise bad_request_exception("A reason is required to reopen a closed ticket.")

    clean_reason = reason.strip()
    async with conn.transaction():
        row = await conn.fetchrow(
            """
            SELECT complaint_id, status, category_id, closed_at, resolved_at,
                   first_accepted_at, version
            FROM complaint
            WHERE complaint_id = $1
            FOR UPDATE
            """,
            complaint_id,
        )
        if not row:
            raise not_found_exception(f"Complaint {complaint_id} not found.")
        if row["status"] != "Closed":
            raise HTTPException(
                status_code=422,
                detail=f"Only Closed tickets can be reopened (current status={row['status']}).",
            )
        if expected_version is not None and row["version"] != expected_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        window_days = await get_param_int(
            conn, "dispute_window_days", 7, category_id=row["category_id"]
        )
        ref_time = row["closed_at"] or row["resolved_at"]
        if ref_time is not None:
            ref_utc = ref_time if ref_time.tzinfo else ref_time.replace(tzinfo=timezone.utc)
            if (_now() - ref_utc) > timedelta(days=window_days):
                raise HTTPException(
                    status_code=422,
                    detail=f"Reopen window ({window_days} days) has expired for this complaint.",
                )

        new_phase = "Assigned" if row["first_accepted_at"] is not None else "Triage"
        await conn.execute(
            """
            UPDATE complaint
            SET status = 'Escalated',
                phase = $2::phase_type,
                handler = 'GM',
                escalated_flag = TRUE,
                resolution = NULL,
                resolution_note = NULL,
                closed_at = NULL,
                confirm_due_at = NULL,
                dispute_due_at = NULL,
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
            new_phase,
        )

        await _log_gm_history(
            conn,
            complaint_id,
            "STATUS_CHANGE",
            "Closed",
            "Escalated",
            gm_user_id,
            reason=f"Reopened by GM: {clean_reason}",
            from_status_for_tx="Closed",
            to_status_for_tx="Escalated",
        )

    return await get_gm_ticket_detail(conn, complaint_id, {"role_name": "GM", "user_id": gm_user_id})


async def gm_handle_dispute_decision(
    conn: asyncpg.Connection,
    complaint_id: int,
    gm_user_id: int,
    decision: str,
    reason: Optional[str] = None,
    expected_version: Optional[int] = None,
) -> dict[str, Any]:
    """Decide a GM-desk Disputed or reopen-limit Escalated dispute (Uphold -> Reported, Reject -> Closed)."""
    norm_dec = decision.strip().lower()
    if norm_dec not in ("uphold", "reject"):
        raise bad_request_exception("Decision must be 'uphold' or 'reject'.")
    if norm_dec == "reject" and (not reason or not reason.strip()):
        raise bad_request_exception("A reason is required when rejecting a dispute.")

    async with conn.transaction():
        row = await conn.fetchrow(
            """
            SELECT complaint_id, status, phase::text AS phase, handler::text AS handler,
                   escalated_flag, reopen_count, resolution::text AS resolution,
                   resolution_note, disputed_at, raised_by, category_id, version
            FROM complaint
            WHERE complaint_id = $1
            FOR UPDATE
            """,
            complaint_id,
        )
        if not row:
            raise not_found_exception(f"Complaint {complaint_id} not found.")

        reopen_limit = await get_param_int(
            conn, "reopen_limit", 2, category_id=row["category_id"]
        )
        is_gm_dispute = (
            (row["status"] == "Disputed" and (row["handler"] == "GM" or row["escalated_flag"]))
            or (
                row["status"] == "Escalated"
                and (row["disputed_at"] is not None or row["reopen_count"] >= reopen_limit)
            )
        )
        if not is_gm_dispute:
            raise HTTPException(
                status_code=422,
                detail=f"GM dispute decision requires an escalated/GM-flagged dispute or reopen-limit escalation (status={row['status']}, handler={row['handler']}).",
            )
        if expected_version is not None and row["version"] != expected_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        old_status = str(row["status"])
        clean_reason = (reason or "").strip()

        if norm_dec == "uphold":
            await conn.execute(
                """
                UPDATE complaint
                SET status = 'Reported',
                    phase = 'Triage',
                    handler = 'ZM',
                    resolution = NULL,
                    resolution_note = NULL,
                    dispute_due_at = NULL,
                    confirm_due_at = NULL,
                    closed_at = NULL,
                    confirmed_by = COALESCE(confirmed_by, $2),
                    confirmed_at = COALESCE(confirmed_at, NOW()),
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                gm_user_id,
            )
            await _log_gm_history(
                conn,
                complaint_id,
                "STATUS_CHANGE",
                old_status,
                "Reported",
                gm_user_id,
                reason=clean_reason or "Dispute upheld by GM",
                from_status_for_tx=old_status,
                to_status_for_tx="Reported",
            )
            notif_msg = f"GM upheld the dispute on Complaint #{complaint_id} and routed it back to the Zone Manager."
        else:
            final_res = row["resolution"] or "Unresolved"
            await conn.execute(
                """
                UPDATE complaint
                SET status = 'Closed',
                    phase = NULL,
                    handler = 'GM',
                    resolution = $2::resolution_type,
                    resolution_note = $3,
                    confirm_due_at = NULL,
                    dispute_due_at = NULL,
                    resolved_at = COALESCE(resolved_at, NOW()),
                    closed_at = NOW(),
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                final_res,
                clean_reason,
            )
            await _log_gm_history(
                conn,
                complaint_id,
                "STATUS_CHANGE",
                old_status,
                "Closed",
                gm_user_id,
                reason=f"Dispute rejected by GM: {clean_reason}",
                from_status_for_tx=old_status,
                to_status_for_tx="Closed",
            )
            notif_msg = f"GM rejected the dispute on Complaint #{complaint_id}: {clean_reason}"

        await conn.execute(
            """
            INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
            VALUES ($1, $2, 'DISPUTE_UPDATE', 'GM Dispute Decision', $3)
            """,
            row["raised_by"],
            complaint_id,
            notif_msg,
        )

    return await get_gm_ticket_detail(conn, complaint_id, {"role_name": "GM", "user_id": gm_user_id})


# ══════════════════════════════════════════════════════════════════════════════
# PART B: DASHBOARD ANALYTICS
# ══════════════════════════════════════════════════════════════════════════════

async def get_gm_dashboard(
    conn: asyncpg.Connection,
    from_dt: Optional[datetime] = None,
    to_dt: Optional[datetime] = None,
) -> dict[str, Any]:
    """Direct SQL analytics aggregations over complaint & ticket_role."""
    conditions = ["1=1"]
    params: list[Any] = []
    if from_dt is not None:
        params.append(from_dt)
        conditions.append(f"c.submitted_at >= ${len(params)}")
    if to_dt is not None:
        params.append(to_dt)
        conditions.append(f"c.submitted_at <= ${len(params)}")
    where_sql = " AND ".join(conditions)

    breach_expr = """
        (
            (c.first_accepted_at IS NULL AND c.status != 'Closed' AND c.response_due_at < NOW())
            OR (c.first_accepted_at IS NOT NULL AND c.first_accepted_at > c.response_due_at)
            OR (c.resolution_due_at IS NOT NULL AND c.status != 'Closed' AND c.resolution_due_at < NOW())
            OR (c.resolution_due_at IS NOT NULL AND COALESCE(c.resolved_at, c.closed_at) > c.resolution_due_at)
        )
    """

    totals = await conn.fetchrow(
        f"""
        SELECT
            COUNT(*)::int AS total_complaints,
            COUNT(*) FILTER (WHERE c.status != 'Closed')::int AS open_complaints,
            COUNT(*) FILTER (WHERE c.status = 'Closed')::int AS closed_complaints,
            COUNT(*) FILTER (WHERE c.status = 'Escalated' OR c.handler = 'GM')::int AS escalated_complaints,
            COUNT(*) FILTER (WHERE c.escalated_flag = TRUE)::int AS escalated_flag_count,
            COUNT(*) FILTER (WHERE c.status = 'Disputed')::int AS disputed_complaints,
            COUNT(*) FILTER (WHERE {breach_expr})::int AS sla_breached_count,
            COUNT(*) FILTER (WHERE c.reopen_count > 0)::int AS rework_count,
            AVG(
                CASE WHEN COALESCE(c.resolved_at, c.closed_at) IS NOT NULL
                THEN EXTRACT(EPOCH FROM (COALESCE(c.resolved_at, c.closed_at) - c.submitted_at)) / 3600.0
                ELSE NULL END
            ) AS avg_resolution_hours
        FROM complaint c
        WHERE {where_sql}
        """,
        *params,
    )

    total_cnt = totals["total_complaints"] or 0
    breach_cnt = totals["sla_breached_count"] or 0
    rework_cnt = totals["rework_count"] or 0

    by_status = await conn.fetch(
        f"""
        SELECT c.status, COUNT(*)::int AS count
        FROM complaint c
        WHERE {where_sql}
        GROUP BY c.status
        ORDER BY count DESC, c.status ASC
        """,
        *params,
    )

    by_category = await conn.fetch(
        f"""
        SELECT
            cat.category_id,
            cat.name AS category_name,
            cat.severity::text AS severity,
            COUNT(c.complaint_id)::int AS total_count,
            COUNT(c.complaint_id) FILTER (WHERE c.status != 'Closed')::int AS open_count,
            COUNT(c.complaint_id) FILTER (WHERE c.complaint_id IS NOT NULL AND {breach_expr})::int AS breached_count
        FROM complaint_category cat
        LEFT JOIN complaint c ON c.category_id = cat.category_id AND {where_sql}
        GROUP BY cat.category_id, cat.name, cat.severity
        HAVING COUNT(c.complaint_id) > 0
        ORDER BY total_count DESC, cat.name ASC
        """,
        *params,
    )

    by_zone = await conn.fetch(
        f"""
        SELECT
            z.zone_id,
            z.name AS zone_name,
            u.full_name AS zm_name,
            COUNT(c.complaint_id)::int AS total_count,
            COUNT(c.complaint_id) FILTER (WHERE c.status != 'Closed')::int AS open_count,
            COUNT(c.complaint_id) FILTER (WHERE c.status = 'Escalated' OR c.handler = 'GM')::int AS escalated_count,
            COUNT(c.complaint_id) FILTER (WHERE c.complaint_id IS NOT NULL AND {breach_expr})::int AS breached_count
        FROM zone z
        LEFT JOIN "user" u ON u.user_id = z.zm_user_id
        LEFT JOIN complaint c ON c.zone_id = z.zone_id AND {where_sql}
        GROUP BY z.zone_id, z.name, u.full_name
        ORDER BY z.name ASC
        """,
        *params,
    )

    trend = await conn.fetch(
        f"""
        SELECT
            TO_CHAR(DATE_TRUNC('day', c.submitted_at AT TIME ZONE 'UTC'), 'YYYY-MM-DD') AS date,
            COUNT(*)::int AS submitted_count,
            COUNT(*) FILTER (WHERE c.status = 'Closed')::int AS closed_count,
            COUNT(*) FILTER (WHERE c.escalated_flag = TRUE)::int AS escalated_count
        FROM complaint c
        WHERE {where_sql}
        GROUP BY 1
        ORDER BY 1 ASC
        """,
        *params,
    )

    hotspots = await conn.fetch(
        f"""
        SELECT
            CASE
                WHEN c.flat_id IS NOT NULL THEN CONCAT(COALESCE(tw.name, 'Tower'), ' - Flat ', f.flat_number)
                ELSE COALESCE(ca.name, 'Common Area')
            END AS place_name,
            z.name AS zone_name,
            cat.name AS category_name,
            COUNT(*)::int AS complaint_count,
            COUNT(*) FILTER (WHERE c.recurring_flag = TRUE)::int AS recurring_marked_count
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        JOIN zone z ON z.zone_id = c.zone_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower tw ON tw.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        WHERE {where_sql}
        GROUP BY 1, z.name, cat.name
        ORDER BY complaint_count DESC, recurring_marked_count DESC, place_name ASC
        LIMIT 10
        """,
        *params,
    )

    v_perf = await conn.fetch(
        f"""
        SELECT
            v.vendor_id,
            v.company_name,
            u.full_name,
            v.is_active,
            COALESCE(v.active_load, 0)::int AS active_load,
            COALESCE(v.max_concurrent_jobs, v.capacity, 3)::int AS max_concurrent_jobs,
            COUNT(tr.ticket_role_id)::int AS total_jobs,
            COUNT(tr.ticket_role_id) FILTER (WHERE tr.role_status = 'Done')::int AS completed_jobs,
            COUNT(tr.ticket_role_id) FILTER (WHERE tr.role_status = 'In Progress')::int AS in_progress_jobs,
            AVG(
                CASE WHEN tr.done_at IS NOT NULL AND COALESCE(tr.accepted_at, tr.offered_at) IS NOT NULL
                THEN EXTRACT(EPOCH FROM (tr.done_at - COALESCE(tr.accepted_at, tr.offered_at))) / 3600.0
                ELSE NULL END
            ) AS avg_completion_hours
        FROM vendor v
        JOIN "user" u ON u.user_id = v.vendor_id
        LEFT JOIN (
            ticket_role tr
            JOIN complaint c ON c.complaint_id = tr.complaint_id AND {where_sql}
        ) ON tr.vendor_id = v.vendor_id
        GROUP BY v.vendor_id, v.company_name, u.full_name, v.is_active, v.active_load, v.max_concurrent_jobs, v.capacity
        ORDER BY completed_jobs DESC, total_jobs DESC, v.company_name ASC
        """,
        *params,
    )

    return {
        "from_date": from_dt,
        "to_date": to_dt,
        "total_complaints": total_cnt,
        "open_complaints": totals["open_complaints"] or 0,
        "closed_complaints": totals["closed_complaints"] or 0,
        "escalated_complaints": totals["escalated_complaints"] or 0,
        "escalated_flag_count": totals["escalated_flag_count"] or 0,
        "disputed_complaints": totals["disputed_complaints"] or 0,
        "sla_breached_count": breach_cnt,
        "sla_breach_rate": round((breach_cnt / total_cnt) * 100.0, 2) if total_cnt > 0 else 0.0,
        "avg_resolution_hours": (
            round(float(totals["avg_resolution_hours"]), 2)
            if totals["avg_resolution_hours"] is not None
            else None
        ),
        "rework_count": rework_cnt,
        "rework_rate": round((rework_cnt / total_cnt) * 100.0, 2) if total_cnt > 0 else 0.0,
        "by_status": [dict(r) for r in by_status],
        "by_category": [dict(r) for r in by_category],
        "by_zone": [dict(r) for r in by_zone],
        "trend": [dict(r) for r in trend],
        "recurring_hotspots": [dict(r) for r in hotspots],
        "vendor_performance": [
            {
                **dict(r),
                "avg_completion_hours": (
                    round(float(r["avg_completion_hours"]), 2)
                    if r["avg_completion_hours"] is not None
                    else None
                ),
            }
            for r in v_perf
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
# PART B: ADMIN CRUD & PARAMETER SETTINGS
# ══════════════════════════════════════════════════════════════════════════════

async def _resolve_role(conn: asyncpg.Connection, role_name: str) -> int:
    role_id = await conn.fetchval('SELECT role_id FROM "role" WHERE LOWER(name) = LOWER($1)', role_name.strip())
    if role_id is None:
        raise bad_request_exception(f"Unknown role '{role_name}'.")
    return int(role_id)


async def _ensure_vendor_can_deactivate(conn: asyncpg.Connection, vendor_id: int) -> None:
    open_jobs = await conn.fetchval(
        """
        SELECT COUNT(*)
        FROM ticket_role tr
        JOIN complaint c ON c.complaint_id = tr.complaint_id
        WHERE tr.vendor_id = $1
          AND tr.role_status IN ('Open', 'In Progress')
          AND c.status != 'Closed'
        """,
        vendor_id,
    ) or 0
    if open_jobs > 0:
        raise HTTPException(
            status_code=422,
            detail=f"Cannot deactivate vendor: vendor has {open_jobs} open job(s) that must be reassigned first.",
        )


# ── Users CRUD ────────────────────────────────────────────────────────────────

async def _clear_zm_assignments(conn: asyncpg.Connection, user_id: int) -> None:
    """Detach a user from any zone they currently manage."""
    await conn.execute(
        """
        UPDATE zone
        SET zm_user_id = NULL, zone_manager_id = NULL
        WHERE zm_user_id = $1 OR zone_manager_id = $1
        """,
        user_id,
    )


async def _set_zone_manager(
    conn: asyncpg.Connection,
    zone_id: int,
    zm_user_id: Optional[int],
) -> None:
    """Assign or clear a zone's ZM while enforcing 1:1 mapping via auto-reassignment."""
    zone_exists = await conn.fetchval("SELECT 1 FROM zone WHERE zone_id = $1", zone_id)
    if not zone_exists:
        raise not_found_exception(f"Zone {zone_id} not found.")

    if zm_user_id is None:
        await conn.execute(
            "UPDATE zone SET zm_user_id = NULL, zone_manager_id = NULL WHERE zone_id = $1",
            zone_id,
        )
        return

    zm_row = await conn.fetchrow(
        'SELECT r.name AS role_name FROM "user" u JOIN role r ON r.role_id = u.role_id WHERE u.user_id = $1',
        zm_user_id,
    )
    if not zm_row:
        raise not_found_exception(f"User {zm_user_id} not found.")
    if zm_row["role_name"] != "ZM":
        raise bad_request_exception("Selected user must have the ZM role.")

    # Auto-reassign: detach this ZM from any previous zone before assigning the target zone.
    await conn.execute(
        """
        UPDATE zone
        SET zm_user_id = NULL, zone_manager_id = NULL
        WHERE (zm_user_id = $1 OR zone_manager_id = $1) AND zone_id != $2
        """,
        zm_user_id,
        zone_id,
    )
    await conn.execute(
        "UPDATE zone SET zm_user_id = $1, zone_manager_id = $1 WHERE zone_id = $2",
        zm_user_id,
        zone_id,
    )


async def admin_list_users(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            u.user_id, u.role_id, r.name AS role, u.full_name, u.email, u.phone,
            u.auth_provider::text AS auth_provider, u.is_active, u.created_at,
            res.flat_id, f.flat_number, tw.name AS tower_name,
            z.zone_id AS managed_zone_id, z.name AS managed_zone_name,
            v.company_name
        FROM "user" u
        JOIN role r ON r.role_id = u.role_id
        LEFT JOIN resident res ON res.resident_id = u.user_id
        LEFT JOIN flat f ON f.flat_id = res.flat_id
        LEFT JOIN tower tw ON tw.tower_id = f.tower_id
        LEFT JOIN zone z ON z.zm_user_id = u.user_id
        LEFT JOIN vendor v ON v.vendor_id = u.user_id
        ORDER BY u.user_id ASC
        """
    )
    return [dict(r) for r in rows]


async def admin_create_user(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    email_clean = payload.email.strip().lower()
    phone_clean = payload.phone.strip()
    if len(phone_clean) < 5:
        raise bad_request_exception("Phone number must be at least 5 characters.")

    role_id = await _resolve_role(conn, payload.role)
    canon_role = await conn.fetchval("SELECT name FROM role WHERE role_id = $1", role_id)

    async with conn.transaction():
        dup = await conn.fetchval('SELECT 1 FROM "user" WHERE LOWER(email) = $1', email_clean)
        if dup:
            raise conflict_exception(f"Email '{email_clean}' is already registered.")

        pw_hash = hash_password(payload.password) if payload.password else None
        if payload.auth_provider == "password" and not pw_hash:
            pw_hash = hash_password("Password123!")

        if canon_role == "Resident":
            if not payload.flat_id:
                raise bad_request_exception("flat_id is required when creating a Resident user.")
            f_ok = await conn.fetchval("SELECT 1 FROM flat WHERE flat_id = $1", payload.flat_id)
            if not f_ok:
                raise not_found_exception(f"Flat id={payload.flat_id} not found.")

        if canon_role == "Vendor":
            max_jobs = payload.max_concurrent_jobs if payload.max_concurrent_jobs is not None else 3
            if max_jobs < 1:
                raise bad_request_exception("max_concurrent_jobs must be at least 1.")
            if not payload.company_name or not payload.company_name.strip():
                raise bad_request_exception("company_name is required when creating a Vendor user.")
            if not payload.trade_ids:
                raise bad_request_exception("trade_ids is required when creating a Vendor user.")

        uid = await conn.fetchval(
            """
            INSERT INTO "user" (role_id, full_name, email, phone, password_hash, auth_provider, is_active)
            VALUES ($1, $2, $3, $4, $5, $6::auth_provider, TRUE)
            RETURNING user_id
            """,
            role_id,
            payload.full_name.strip(),
            email_clean,
            phone_clean,
            pw_hash,
            payload.auth_provider,
        )

        if canon_role == "Resident":
            await conn.execute(
                "INSERT INTO resident (resident_id, flat_id) VALUES ($1, $2)",
                uid,
                payload.flat_id,
            )
        elif canon_role == "Vendor":
            max_jobs = payload.max_concurrent_jobs if payload.max_concurrent_jobs is not None else 3
            await conn.execute(
                """
                INSERT INTO vendor (vendor_id, company_name, capacity, current_load, max_concurrent_jobs, active_load, is_active)
                VALUES ($1, $2, $3, 0, $3, 0, TRUE)
                """,
                uid,
                payload.company_name.strip(),
                max_jobs,
            )
            for tid in set(payload.trade_ids or []):
                t_ok = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", tid)
                if not t_ok:
                    raise bad_request_exception(f"Trade id={tid} does not exist.")
                await conn.execute(
                    "INSERT INTO vendor_trade (vendor_id, trade_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                    uid,
                    tid,
                )
        elif canon_role == "ZM" and payload.zone_id:
            await _set_zone_manager(conn, payload.zone_id, uid)

    rows = await admin_list_users(conn)
    return next(r for r in rows if r["user_id"] == uid)


async def admin_update_user(conn: asyncpg.Connection, user_id: int, payload: Any) -> dict[str, Any]:
    async with conn.transaction():
        existing = await conn.fetchrow(
            'SELECT u.user_id, r.name AS role_name, u.is_active FROM "user" u JOIN role r ON r.role_id = u.role_id WHERE u.user_id = $1 FOR UPDATE',
            user_id,
        )
        if not existing:
            raise not_found_exception(f"User {user_id} not found.")

        if payload.is_active is False and existing["role_name"] == "Vendor":
            await _ensure_vendor_can_deactivate(conn, user_id)

        if payload.email is not None:
            email_clean = payload.email.strip().lower()
            dup = await conn.fetchval('SELECT 1 FROM "user" WHERE LOWER(email) = $1 AND user_id != $2', email_clean, user_id)
            if dup:
                raise conflict_exception(f"Email '{email_clean}' already in use.")
            await conn.execute('UPDATE "user" SET email = $1 WHERE user_id = $2', email_clean, user_id)

        if payload.phone is not None:
            if len(payload.phone.strip()) < 5:
                raise bad_request_exception("Phone number is invalid.")
            await conn.execute('UPDATE "user" SET phone = $1 WHERE user_id = $2', payload.phone.strip(), user_id)

        if payload.full_name is not None:
            await conn.execute('UPDATE "user" SET full_name = $1 WHERE user_id = $2', payload.full_name.strip(), user_id)

        if payload.auth_provider is not None:
            await conn.execute(
                'UPDATE "user" SET auth_provider = $1::auth_provider WHERE user_id = $2',
                payload.auth_provider,
                user_id,
            )

        effective_role: str = existing["role_name"]
        if payload.role is not None:
            new_role_id = await _resolve_role(conn, payload.role)
            effective_role = await conn.fetchval("SELECT name FROM role WHERE role_id = $1", new_role_id)
            await conn.execute('UPDATE "user" SET role_id = $1 WHERE user_id = $2', new_role_id, user_id)

        if "zone_id" in payload.model_fields_set:
            if payload.zone_id is None:
                await _clear_zm_assignments(conn, user_id)
            else:
                await _set_zone_manager(conn, payload.zone_id, user_id)
        elif existing["role_name"] == "ZM" and effective_role != "ZM":
            await _clear_zm_assignments(conn, user_id)

        if payload.flat_id is not None:
            f_ok = await conn.fetchval("SELECT 1 FROM flat WHERE flat_id = $1", payload.flat_id)
            if not f_ok:
                raise not_found_exception(f"Flat {payload.flat_id} not found.")
            await conn.execute(
                "INSERT INTO resident (resident_id, flat_id) VALUES ($1, $2) ON CONFLICT (resident_id) DO UPDATE SET flat_id = EXCLUDED.flat_id",
                user_id,
                payload.flat_id,
            )

        if payload.is_active is not None:
            await conn.execute('UPDATE "user" SET is_active = $1 WHERE user_id = $2', payload.is_active, user_id)
            if existing["role_name"] == "Vendor":
                await conn.execute("UPDATE vendor SET is_active = $1 WHERE vendor_id = $2", payload.is_active, user_id)
            if not payload.is_active:
                await conn.execute("UPDATE user_session SET is_revoked = TRUE WHERE user_id = $1", user_id)

    rows = await admin_list_users(conn)
    return next(r for r in rows if r["user_id"] == user_id)


# ── Zones CRUD ────────────────────────────────────────────────────────────────

async def admin_list_zones(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            z.zone_id, z.name, z.zm_user_id,
            u.full_name AS zm_name, u.email AS zm_email,
            (SELECT COUNT(*)::int FROM tower tw WHERE tw.zone_id = z.zone_id) AS tower_count,
            (SELECT COUNT(*)::int FROM common_area ca WHERE ca.zone_id = z.zone_id) AS area_count
        FROM zone z
        LEFT JOIN "user" u ON u.user_id = z.zm_user_id
        ORDER BY z.name ASC
        """
    )
    return [dict(r) for r in rows]


async def admin_create_zone(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    name = payload.name.strip()
    if not name:
        raise bad_request_exception("Zone name cannot be empty.")
    try:
        async with conn.transaction():
            z_id = await conn.fetchval(
                """
                INSERT INTO zone (name, zm_user_id, zone_manager_id)
                VALUES ($1, NULL, NULL)
                RETURNING zone_id
                """,
                name,
            )
            if payload.zm_user_id is not None:
                await _set_zone_manager(conn, z_id, payload.zm_user_id)
    except asyncpg.UniqueViolationError as exc:
        raise conflict_exception(f"Zone name conflicts with an existing zone: {exc}")
    rows = await admin_list_zones(conn)
    return next(r for r in rows if r["zone_id"] == z_id)


async def admin_update_zone(conn: asyncpg.Connection, zone_id: int, payload: Any) -> dict[str, Any]:
    try:
        async with conn.transaction():
            exists = await conn.fetchval("SELECT 1 FROM zone WHERE zone_id = $1", zone_id)
            if not exists:
                raise not_found_exception(f"Zone {zone_id} not found.")
            if payload.name is not None:
                name = payload.name.strip()
                if not name:
                    raise bad_request_exception("Zone name cannot be empty.")
                await conn.execute("UPDATE zone SET name = $1 WHERE zone_id = $2", name, zone_id)
            if "zm_user_id" in payload.model_fields_set:
                await _set_zone_manager(conn, zone_id, payload.zm_user_id)
    except asyncpg.UniqueViolationError:
        raise HTTPException(status_code=422, detail="Zone name already exists.")
    rows = await admin_list_zones(conn)
    return next(r for r in rows if r["zone_id"] == zone_id)


# ── Towers CRUD ───────────────────────────────────────────────────────────────

async def admin_list_towers(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            tw.tower_id, tw.name, tw.zone_id, z.name AS zone_name,
            (SELECT COUNT(*)::int FROM flat f WHERE f.tower_id = tw.tower_id) AS flat_count
        FROM tower tw
        JOIN zone z ON z.zone_id = tw.zone_id
        ORDER BY tw.name ASC
        """
    )
    return [dict(r) for r in rows]


async def admin_create_tower(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    z_ok = await conn.fetchval("SELECT 1 FROM zone WHERE zone_id = $1", payload.zone_id)
    if not z_ok:
        raise not_found_exception(f"Zone {payload.zone_id} not found.")
    try:
        tid = await conn.fetchval(
            "INSERT INTO tower (name, zone_id) VALUES ($1, $2) RETURNING tower_id",
            payload.name.strip(),
            payload.zone_id,
        )
    except asyncpg.UniqueViolationError:
        raise conflict_exception(f"Tower '{payload.name.strip()}' already exists.")
    rows = await admin_list_towers(conn)
    return next(r for r in rows if r["tower_id"] == tid)


async def admin_update_tower(conn: asyncpg.Connection, tower_id: int, payload: Any) -> dict[str, Any]:
    exists = await conn.fetchval("SELECT 1 FROM tower WHERE tower_id = $1", tower_id)
    if not exists:
        raise not_found_exception(f"Tower {tower_id} not found.")
    try:
        if payload.name is not None:
            await conn.execute("UPDATE tower SET name = $1 WHERE tower_id = $2", payload.name.strip(), tower_id)
        if payload.zone_id is not None:
            z_ok = await conn.fetchval("SELECT 1 FROM zone WHERE zone_id = $1", payload.zone_id)
            if not z_ok:
                raise not_found_exception(f"Zone {payload.zone_id} not found.")
            await conn.execute("UPDATE tower SET zone_id = $1 WHERE tower_id = $2", payload.zone_id, tower_id)
    except asyncpg.UniqueViolationError:
        raise conflict_exception("Tower name already exists.")
    rows = await admin_list_towers(conn)
    return next(r for r in rows if r["tower_id"] == tower_id)


# ── Flats CRUD ────────────────────────────────────────────────────────────────

async def admin_list_flats(conn: asyncpg.Connection, tower_id: Optional[int] = None) -> list[dict[str, Any]]:
    cond = "WHERE f.tower_id = $1" if tower_id is not None else ""
    args = [tower_id] if tower_id is not None else []
    rows = await conn.fetch(
        f"""
        SELECT f.flat_id, f.flat_number, f.tower_id, tw.name AS tower_name, z.zone_id, z.name AS zone_name
        FROM flat f
        JOIN tower tw ON tw.tower_id = f.tower_id
        JOIN zone z ON z.zone_id = tw.zone_id
        {cond}
        ORDER BY tw.name ASC, f.flat_number ASC
        """,
        *args,
    )
    return [dict(r) for r in rows]


async def admin_create_flat(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    t_ok = await conn.fetchval("SELECT 1 FROM tower WHERE tower_id = $1", payload.tower_id)
    if not t_ok:
        raise not_found_exception(f"Tower {payload.tower_id} not found.")
    try:
        fid = await conn.fetchval(
            "INSERT INTO flat (tower_id, flat_number) VALUES ($1, $2) RETURNING flat_id",
            payload.tower_id,
            payload.flat_number.strip(),
        )
    except asyncpg.UniqueViolationError:
        raise conflict_exception("Flat number already exists in this tower.")
    rows = await admin_list_flats(conn)
    return next(r for r in rows if r["flat_id"] == fid)


async def admin_update_flat(conn: asyncpg.Connection, flat_id: int, payload: Any) -> dict[str, Any]:
    exists = await conn.fetchval("SELECT 1 FROM flat WHERE flat_id = $1", flat_id)
    if not exists:
        raise not_found_exception(f"Flat {flat_id} not found.")
    try:
        if payload.tower_id is not None:
            t_ok = await conn.fetchval("SELECT 1 FROM tower WHERE tower_id = $1", payload.tower_id)
            if not t_ok:
                raise not_found_exception(f"Tower {payload.tower_id} not found.")
            await conn.execute("UPDATE flat SET tower_id = $1 WHERE flat_id = $2", payload.tower_id, flat_id)
        if payload.flat_number is not None:
            await conn.execute("UPDATE flat SET flat_number = $1 WHERE flat_id = $2", payload.flat_number.strip(), flat_id)
    except asyncpg.UniqueViolationError:
        raise conflict_exception("Flat number already exists in target tower.")
    rows = await admin_list_flats(conn)
    return next(r for r in rows if r["flat_id"] == flat_id)


# ── Common Areas CRUD ─────────────────────────────────────────────────────────

async def admin_list_areas(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT ca.common_area_id, ca.name, ca.zone_id, z.name AS zone_name
        FROM common_area ca
        JOIN zone z ON z.zone_id = ca.zone_id
        ORDER BY z.name ASC, ca.name ASC
        """
    )
    return [dict(r) for r in rows]


async def admin_create_area(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    z_ok = await conn.fetchval("SELECT 1 FROM zone WHERE zone_id = $1", payload.zone_id)
    if not z_ok:
        raise not_found_exception(f"Zone {payload.zone_id} not found.")
    try:
        aid = await conn.fetchval(
            "INSERT INTO common_area (zone_id, name) VALUES ($1, $2) RETURNING common_area_id",
            payload.zone_id,
            payload.name.strip(),
        )
    except asyncpg.UniqueViolationError:
        raise conflict_exception(f"Common area '{payload.name.strip()}' already exists.")
    rows = await admin_list_areas(conn)
    return next(r for r in rows if r["common_area_id"] == aid)


async def admin_update_area(conn: asyncpg.Connection, area_id: int, payload: Any) -> dict[str, Any]:
    exists = await conn.fetchval("SELECT 1 FROM common_area WHERE common_area_id = $1", area_id)
    if not exists:
        raise not_found_exception(f"Common area {area_id} not found.")
    try:
        if payload.name is not None:
            await conn.execute("UPDATE common_area SET name = $1 WHERE common_area_id = $2", payload.name.strip(), area_id)
        if payload.zone_id is not None:
            z_ok = await conn.fetchval("SELECT 1 FROM zone WHERE zone_id = $1", payload.zone_id)
            if not z_ok:
                raise not_found_exception(f"Zone {payload.zone_id} not found.")
            await conn.execute("UPDATE common_area SET zone_id = $1 WHERE common_area_id = $2", payload.zone_id, area_id)
    except asyncpg.UniqueViolationError:
        raise conflict_exception("Common area name already exists.")
    rows = await admin_list_areas(conn)
    return next(r for r in rows if r["common_area_id"] == area_id)


# ── Categories CRUD ───────────────────────────────────────────────────────────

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


# ── Trades CRUD ───────────────────────────────────────────────────────────────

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


# ── Vendors CRUD ──────────────────────────────────────────────────────────────

async def admin_list_vendors(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT
            v.vendor_id, v.company_name, u.full_name, u.email, u.phone,
            v.is_active,
            COALESCE(v.max_concurrent_jobs, v.capacity, 3) AS max_concurrent_jobs,
            v.capacity,
            COALESCE(v.active_load, 0) AS active_load,
            (
                SELECT COUNT(*)::int
                FROM ticket_role tr
                JOIN complaint c ON c.complaint_id = tr.complaint_id
                WHERE tr.vendor_id = v.vendor_id
                  AND tr.role_status IN ('Open', 'In Progress')
                  AND c.status != 'Closed'
            ) AS open_jobs_count,
            COALESCE(array_agg(DISTINCT t.trade_id ORDER BY t.trade_id) FILTER (WHERE t.trade_id IS NOT NULL), '{}') AS trade_ids,
            COALESCE(array_agg(DISTINCT t.name ORDER BY t.name) FILTER (WHERE t.name IS NOT NULL), '{}') AS trade_names
        FROM vendor v
        JOIN "user" u ON u.user_id = v.vendor_id
        LEFT JOIN vendor_trade vt ON vt.vendor_id = v.vendor_id
        LEFT JOIN trade t ON t.trade_id = vt.trade_id
        GROUP BY v.vendor_id, v.company_name, u.full_name, u.email, u.phone,
                 v.is_active, v.max_concurrent_jobs, v.capacity, v.active_load
        ORDER BY v.is_active DESC, v.company_name ASC
        """
    )
    return [dict(r) for r in rows]


async def admin_create_vendor(conn: asyncpg.Connection, payload: Any) -> dict[str, Any]:
    if payload.max_concurrent_jobs < 1:
        raise bad_request_exception("max_concurrent_jobs must be >= 1.")
    if not payload.trade_ids:
        raise bad_request_exception("At least one trade_id is required.")

    email_clean = payload.email.strip().lower()
    async with conn.transaction():
        dup = await conn.fetchval('SELECT 1 FROM "user" WHERE LOWER(email) = $1', email_clean)
        if dup:
            raise conflict_exception(f"Email '{email_clean}' is already registered.")
        v_role_id = await _resolve_role(conn, "Vendor")
        pw_hash = hash_password(payload.password or "Password123!")

        uid = await conn.fetchval(
            """
            INSERT INTO "user" (role_id, full_name, email, phone, password_hash, auth_provider, is_active)
            VALUES ($1, $2, $3, $4, $5, 'password'::auth_provider, $6)
            RETURNING user_id
            """,
            v_role_id,
            payload.full_name.strip(),
            email_clean,
            payload.phone.strip(),
            pw_hash,
            payload.is_active,
        )
        await conn.execute(
            """
            INSERT INTO vendor (vendor_id, company_name, capacity, current_load, max_concurrent_jobs, active_load, is_active)
            VALUES ($1, $2, $3, 0, $3, 0, $4)
            """,
            uid,
            payload.company_name.strip(),
            payload.max_concurrent_jobs,
            payload.is_active,
        )
        for tid in set(payload.trade_ids):
            t_ok = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", tid)
            if not t_ok:
                raise bad_request_exception(f"Trade id={tid} does not exist.")
            await conn.execute(
                "INSERT INTO vendor_trade (vendor_id, trade_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                uid,
                tid,
            )

    rows = await admin_list_vendors(conn)
    return next(r for r in rows if r["vendor_id"] == uid)


async def admin_update_vendor(conn: asyncpg.Connection, vendor_id: int, payload: Any) -> dict[str, Any]:
    async with conn.transaction():
        v_row = await conn.fetchrow(
            "SELECT vendor_id, is_active, COALESCE(active_load, 0) AS active_load FROM vendor WHERE vendor_id = $1 FOR UPDATE",
            vendor_id,
        )
        if not v_row:
            raise not_found_exception(f"Vendor {vendor_id} not found.")

        if payload.max_concurrent_jobs is not None:
            if payload.max_concurrent_jobs < 1:
                raise bad_request_exception("max_concurrent_jobs must be >= 1.")
            if payload.max_concurrent_jobs < v_row["active_load"]:
                raise HTTPException(
                    status_code=422,
                    detail=f"Cannot set max_concurrent_jobs ({payload.max_concurrent_jobs}) below current active_load ({v_row['active_load']}).",
                )
            await conn.execute(
                "UPDATE vendor SET max_concurrent_jobs = $1, capacity = $1 WHERE vendor_id = $2",
                payload.max_concurrent_jobs,
                vendor_id,
            )

        if payload.company_name is not None:
            await conn.execute(
                "UPDATE vendor SET company_name = $1 WHERE vendor_id = $2",
                payload.company_name.strip(),
                vendor_id,
            )

        if payload.phone is not None:
            await conn.execute('UPDATE "user" SET phone = $1 WHERE user_id = $2', payload.phone.strip(), vendor_id)

        if payload.trade_ids is not None:
            if not payload.trade_ids:
                raise bad_request_exception("Vendor must keep at least one trade.")
            await conn.execute("DELETE FROM vendor_trade WHERE vendor_id = $1", vendor_id)
            for tid in set(payload.trade_ids):
                t_ok = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", tid)
                if not t_ok:
                    raise bad_request_exception(f"Trade id={tid} does not exist.")
                await conn.execute(
                    "INSERT INTO vendor_trade (vendor_id, trade_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
                    vendor_id,
                    tid,
                )

        if payload.is_active is not None:
            if payload.is_active is False:
                await _ensure_vendor_can_deactivate(conn, vendor_id)
            await conn.execute("UPDATE vendor SET is_active = $1 WHERE vendor_id = $2", payload.is_active, vendor_id)
            await conn.execute('UPDATE "user" SET is_active = $1 WHERE user_id = $2', payload.is_active, vendor_id)
            if not payload.is_active:
                await conn.execute("UPDATE user_session SET is_revoked = TRUE WHERE user_id = $1", vendor_id)

    rows = await admin_list_vendors(conn)
    return next(r for r in rows if r["vendor_id"] == vendor_id)


# ── Parameters CRUD ───────────────────────────────────────────────────────────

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
