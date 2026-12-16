from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import asyncpg

from app.core.exceptions import bad_request_exception, not_found_exception
from app.data_access.complaints.scoring import _is_other_category_name
from app.data_access.parameters import get_param_int


async def _fetch_owned_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    user_id: int,
    select_cols: str,
    ownership_error: str,
    from_clause: str = "complaint",
) -> asyncpg.Record:
    row = await conn.fetchrow(
        f"SELECT {select_cols} FROM {from_clause} WHERE complaint_id = $1",
        complaint_id,
    )
    if not row:
        raise not_found_exception("Complaint not found.")
    if row["raised_by"] != user_id:
        raise bad_request_exception(ownership_error)
    return row


async def create_complaint(
    conn: asyncpg.Connection,
    user: dict[str, Any],
    payload: Any,
) -> int:
    """Create a new complaint, calculate SLAs, priority score, and default trade."""
    async with conn.transaction():
        flat_id: Optional[int] = None
        common_area_id: Optional[int] = None
        zone_id: int

        if payload.location_type == "COMMON_AREA":
            if not payload.common_area_id:
                raise bad_request_exception("common_area_id is required when location_type is COMMON_AREA.")
            ca_row = await conn.fetchrow(
                "SELECT zone_id FROM common_area WHERE common_area_id = $1",
                payload.common_area_id,
            )
            if not ca_row:
                raise not_found_exception(f"Common area id={payload.common_area_id} not found.")
            common_area_id = payload.common_area_id
            zone_id = ca_row["zone_id"]
        else:
            if not user.get("flat_id"):
                raise bad_request_exception("Current user does not have an assigned flat.")
            flat_id = user["flat_id"]
            zone_id = user["zone_id"]

        cat = await conn.fetchrow(
            """
            SELECT
                category_id,
                name,
                severity,
                level,
                severity_points,
                response_sla_h,
                resolution_sla_h,
                is_sensitive,
                default_trade_id
            FROM complaint_category
            WHERE category_id = $1 AND is_active = TRUE
            """,
            payload.category_id,
        )
        if not cat:
            raise not_found_exception(f"Category id={payload.category_id} not found or inactive.")

        now = datetime.now(timezone.utc)
        is_other = _is_other_category_name(cat["name"])
        response_due_at = now + timedelta(hours=cat["response_sla_h"])

        if is_other:
            # Uncategorized 'Other' requests go to Coordinator's separate Others tab first
            needs_priority_review = True
            priority_val = None
            priority_score = 0
            resolution_due_at = None
        else:
            # Score = (12 * level) + urgent(15)
            needs_priority_review = False
            priority_val = cat["severity"]
            severity_points: int = cat["severity_points"]
            urgent_boost_val = await get_param_int(conn, "urgent_boost", 15, category_id=cat["category_id"])
            urgent_boost = urgent_boost_val if payload.urgent_flag else 0
            priority_score = severity_points + urgent_boost
            resolution_due_at = now + timedelta(hours=cat["resolution_sla_h"])

        # Sensitive complaints bypass Coordinator triage and route straight to the GM.
        handler = "GM" if cat["is_sensitive"] else "Coordinator"
        phase = "Triage"
        status = "Reported"
        title = (payload.title or "").strip() or cat["name"]

        complaint_row = await conn.fetchrow(
            """
            INSERT INTO complaint (
                raised_by,
                title,
                description,
                flat_id,
                common_area_id,
                zone_id,
                category_id,
                priority,
                urgent_flag,
                needs_priority_review,
                status,
                phase,
                handler,
                response_due_at,
                resolution_due_at,
                priority_score
            )
            VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16
            )
            RETURNING complaint_id
            """,
            user["user_id"],
            title,
            payload.description,
            flat_id,
            common_area_id,
            zone_id,
            cat["category_id"],
            priority_val,
            payload.urgent_flag,
            needs_priority_review,
            status,
            phase,
            handler,
            response_due_at,
            resolution_due_at,
            priority_score,
        )
        complaint_id: int = complaint_row["complaint_id"]

        if cat["default_trade_id"]:
            await conn.execute(
                """
                INSERT INTO ticket_role (complaint_id, trade_id, role_status)
                VALUES ($1, $2, 'Open')
                ON CONFLICT (complaint_id, trade_id) DO NOTHING
                """,
                complaint_id,
                cat["default_trade_id"],
            )

        if payload.attachment_url:
            await conn.execute(
                """
                INSERT INTO attachment (complaint_id, uploaded_by, file_ref, caption)
                VALUES ($1, $2, $3, $4)
                """,
                complaint_id,
                user["user_id"],
                payload.attachment_url,
                payload.caption,
            )

        submit_reason = (
            "Complaint submitted by resident under Others (pending priority review)"
            if is_other
            else "Complaint submitted by resident"
        )
        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id,
                event_type,
                from_value,
                to_value,
                actor_role_id,
                actor_user_id,
                reason
            )
            VALUES ($1, 'STATUS_CHANGE', NULL, 'Reported', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            submit_reason,
        )

        return complaint_id


async def resident_reply(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    reply_text: str,
) -> None:
    async with conn.transaction():
        c = await _fetch_owned_complaint(
            conn,
            complaint_id,
            user["user_id"],
            "raised_by, phase::text as phase",
            "You can only reply to your own complaints.",
        )
        if c["phase"] != "Awaiting Resident":
            raise bad_request_exception("Complaint is not currently awaiting resident clarification.")

        await conn.execute(
            """
            UPDATE complaint
            SET
                clarification_reply = $1,
                phase = 'Triage',
                clarification_due_at = NULL
            WHERE complaint_id = $2
            """,
            reply_text,
            complaint_id,
        )

        await conn.execute(
            """
            UPDATE resident_hold
            SET ended_at = NOW()
            WHERE complaint_id = $1 AND ended_at IS NULL
            """,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'PHASE_CHANGE', 'Awaiting Resident', 'Triage', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            f"Resident provided clarification: {reply_text}",
        )


async def resident_withdraw(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
) -> None:
    async with conn.transaction():
        c = await _fetch_owned_complaint(
            conn,
            complaint_id,
            user["user_id"],
            "raised_by, status",
            "You can only withdraw your own complaints.",
        )
        if c["status"] != "Reported":
            raise bad_request_exception("Complaints can only be withdrawn while in Reported status.")

        await conn.execute(
            """
            UPDATE complaint
            SET
                status = 'Closed',
                resolution = 'Withdrawn',
                phase = NULL,
                closed_at = NOW()
            WHERE complaint_id = $1
            """,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'STATUS_CHANGE', 'Reported', 'Closed', $2, $3, 'Withdrawn by resident')
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
        )


async def resident_confirm_fix(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    note: Optional[str] = None,
) -> None:
    async with conn.transaction():
        c = await _fetch_owned_complaint(
            conn,
            complaint_id,
            user["user_id"],
            "raised_by, status, phase::text as phase",
            "You can only confirm fixes for your own complaints.",
        )
        if c["phase"] != "Confirming" and c["status"] not in ("Under Review", "Completed"):
            raise bad_request_exception("Complaint is not currently awaiting confirmation.")

        await conn.execute(
            """
            UPDATE complaint
            SET
                status = 'Closed',
                resolution = 'Fixed',
                phase = NULL,
                confirm_due_at = NULL,
                confirmed_by = $1,
                confirmed_at = NOW(),
                closed_at = NOW(),
                resolution_note = $2
            WHERE complaint_id = $3
            """,
            user["user_id"],
            note or "Resident confirmed fix.",
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'CONFIRMED', 'Under Review', 'Closed', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            note or "Resident confirmed fix.",
        )


async def resident_reject_fix(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    reason: str,
) -> None:
    async with conn.transaction():
        c = await _fetch_owned_complaint(
            conn,
            complaint_id,
            user["user_id"],
            "raised_by, phase::text as phase, reopen_count, level",
            "You can only reject fixes on your own complaints.",
            from_clause="complaint c JOIN complaint_category cat ON cat.category_id = c.category_id",
        )
        if c["phase"] != "Confirming":
            raise bad_request_exception("Complaint is not currently awaiting confirmation.")

        reopen_count = c["reopen_count"] + 1

        if reopen_count > 2:
            # Reopen limit exceeded: escalate directly to GM without exceeding CHECK (reopen_count <= 2)
            await conn.execute(
                """
                UPDATE complaint
                SET
                    status = 'Escalated',
                    handler = 'GM',
                    escalated_flag = TRUE,
                    reopen_count = 2,
                    phase = 'Working',
                    confirm_due_at = NULL
                WHERE complaint_id = $1
                """,
                complaint_id,
            )
            to_val = "Escalated to GM (rework limit reached)"
        else:
            await conn.execute(
                """
                UPDATE complaint
                SET
                    status = 'In Progress',
                    phase = 'Assigned',
                    reopen_count = $1,
                    confirm_due_at = NULL,
                    priority_score = priority_score + 5
                WHERE complaint_id = $2
                """,
                reopen_count,
                complaint_id,
            )
            to_val = "In Progress (Rework)"

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'STATUS_CHANGE', 'Under Review', $2, $3, $4, $5)
            """,
            complaint_id,
            to_val,
            user["role_id"],
            user["user_id"],
            f"Resident rejected fix: {reason}",
        )


async def resident_dispute(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    reason: str,
) -> None:
    async with conn.transaction():
        c = await _fetch_owned_complaint(
            conn,
            complaint_id,
            user["user_id"],
            "raised_by, status, resolution::text as resolution, closed_at, handler::text as handler, category_id",
            "You can only dispute closures on your own complaints.",
        )
        if c["status"] != "Closed" or c["resolution"] not in ("Duplicate", "Invalid", "Unresolved"):
            raise bad_request_exception("Only Duplicate, Invalid, or Unresolved closures can be disputed.")
        dispute_window_days = await get_param_int(conn, "dispute_window_days", 7, category_id=c["category_id"])
        if c["closed_at"] and (datetime.now(timezone.utc) - c["closed_at"]) > timedelta(days=dispute_window_days):
            raise bad_request_exception(f"Dispute window ({dispute_window_days} days) has expired.")

        target_handler = "GM" if c["handler"] == "GM" else "ZM"

        await conn.execute(
            """
            UPDATE complaint
            SET
                status = 'Disputed',
                handler = $1,
                phase = NULL,
                disputed_at = NOW()
            WHERE complaint_id = $2
            """,
            target_handler,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'STATUS_CHANGE', 'Closed', 'Disputed', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            f"Resident disputed closure: {reason}",
        )
