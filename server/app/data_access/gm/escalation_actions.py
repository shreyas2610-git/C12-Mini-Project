from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import asyncpg
from fastapi import HTTPException

from app.core.exceptions import (
    StructuredHTTPException,
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)
from app.data_access.gm.escalations import get_gm_ticket_detail
from app.data_access.gm.shared import (
    _lock_escalated_complaint,
    _log_gm_history,
    _now,
    _release_in_progress_vendor_slots,
)
from app.data_access.parameters import get_param_int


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
        row = await _lock_escalated_complaint(
            conn,
            complaint_id,
            "complaint_id, status, phase::text AS phase, handler::text AS handler, category_id, raised_by, version",
            lambda r: f"GM can act only on Escalated tickets (current status={r['status']}, handler={r['handler']}).",
            expected_version=expected_version,
        )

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

        # Release active vendor capacity slots held by still-open roles before closing.
        await _release_in_progress_vendor_slots(conn, complaint_id)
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
        row = await _lock_escalated_complaint(
            conn,
            complaint_id,
            "complaint_id, status, phase::text AS phase, handler::text AS handler, zone_id, version",
            lambda r: f"GM can send back only Escalated tickets (current status={r['status']}, handler={r['handler']}).",
            expected_version=expected_version,
        )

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


async def _resolve_and_validate_gm_roles(
    conn: asyncpg.Connection,
    complaint_id: int,
    roles_input: list[dict[str, int]],
) -> list[dict[str, Any]]:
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
    return resolved_roles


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
        row = await _lock_escalated_complaint(
            conn,
            complaint_id,
            "complaint_id, status, phase::text AS phase, handler::text AS handler, priority::text AS priority, category_id, version, confirmed_by",
            lambda r: f"GM can reassign only Escalated tickets (current status={r['status']}, handler={r['handler']}).",
            expected_version=None,
        )

        eff_priority = priority or row["priority"]
        if not eff_priority:
            eff_priority = await conn.fetchval(
                "SELECT severity::text FROM complaint_category WHERE category_id = $1",
                row["category_id"],
            ) or "Medium"

        # Validate trade/vendor eligibility before checking version or capacity so invalid vendors fail with 422.
        resolved_roles = await _resolve_and_validate_gm_roles(conn, complaint_id, roles_input)

        if row["version"] != current_version:
            raise StructuredHTTPException(409, "version_conflict", "Complaint was modified concurrently. Please refresh.")

        for rr in resolved_roles:
            if rr["active_load"] >= rr["max_cap"]:
                raise StructuredHTTPException(409, "vendor_full", f"Vendor {rr['company_name']} is already at full capacity.")

        await _release_in_progress_vendor_slots(conn, complaint_id)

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
        row = await _lock_escalated_complaint(
            conn,
            complaint_id,
            "complaint_id, status, handler::text AS handler, version",
            lambda r: f"GM can add handling notes only on Escalated tickets (current status={r['status']}).",
            expected_version=expected_version,
        )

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
