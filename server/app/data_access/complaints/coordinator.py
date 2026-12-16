from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import asyncpg

from app.core.exceptions import bad_request_exception, not_found_exception
from app.data_access.complaints.scoring import (
    _compute_others_priority_score,
    _is_other_category_name,
)


async def _load_coordinator_routing_target(
    conn: asyncpg.Connection,
    complaint_id: int,
    zone_id: Optional[int],
    review_error_msg: str,
) -> tuple[str, int]:
    c = await conn.fetchrow(
        """
        SELECT c.category_id, cat.is_sensitive, c.zone_id, c.needs_priority_review
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        WHERE c.complaint_id = $1
          AND c.handler = 'Coordinator'
        """,
        complaint_id,
    )
    if not c:
        raise not_found_exception("Complaint not found or not on Coordinator's desk.")
    if c["needs_priority_review"]:
        raise bad_request_exception(review_error_msg)

    target_handler = "GM" if c["is_sensitive"] else "ZM"
    target_zone = zone_id or c["zone_id"]
    return target_handler, target_zone


async def coordinator_request_clarification(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    question: str,
) -> None:
    async with conn.transaction():
        c = await conn.fetchrow(
            "SELECT raised_by, status, phase::text as phase, handler::text as handler FROM complaint WHERE complaint_id = $1 AND handler = 'Coordinator'",
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found or not on Coordinator's desk.")
        if c["status"] != "Reported":
            raise bad_request_exception("Clarification can only be requested on Reported tickets.")

        due_at = datetime.now(timezone.utc) + timedelta(hours=72)

        await conn.execute(
            """
            UPDATE complaint
            SET
                phase = 'Awaiting Resident',
                clarification_question = $1,
                clarification_due_at = $2
            WHERE complaint_id = $3
            """,
            question,
            due_at,
            complaint_id,
        )

        # Record a hold period so SLA tracking pauses while awaiting the resident's reply.
        await conn.execute(
            """
            INSERT INTO resident_hold (complaint_id, hold_type, started_at)
            VALUES ($1, 'AWAITING_RESIDENT', NOW())
            """,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
            VALUES ($1, $2, 'CLARIFICATION_REQUEST', 'Clarification Requested', $3)
            """,
            c["raised_by"],
            complaint_id,
            question,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'PHASE_CHANGE', 'Triage', 'Awaiting Resident', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            question,
        )


async def coordinator_close_invalid(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    reason: str,
) -> None:
    async with conn.transaction():
        await conn.execute(
            """
            UPDATE complaint
            SET
                status = 'Closed',
                resolution = 'Invalid',
                resolution_note = $1,
                phase = NULL,
                closed_at = NOW(),
                dispute_due_at = NOW() + INTERVAL '7 days'
            WHERE complaint_id = $2
              AND handler = 'Coordinator'
            """,
            reason,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'STATUS_CHANGE', 'Reported', 'Closed', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            f"Marked Invalid by Coordinator: {reason}",
        )


async def coordinator_close_duplicate(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    duplicate_of: int,
    reason: Optional[str] = None,
) -> None:
    async with conn.transaction():
        await conn.execute(
            """
            UPDATE complaint
            SET
                status = 'Closed',
                resolution = 'Duplicate',
                duplicate_of = $1,
                resolution_note = $2,
                phase = NULL,
                closed_at = NOW(),
                dispute_due_at = NOW() + INTERVAL '7 days'
            WHERE complaint_id = $3
              AND handler = 'Coordinator'
            """,
            duplicate_of,
            reason or f"Duplicate of ticket #{duplicate_of}",
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'STATUS_CHANGE', 'Reported', 'Closed', $2, $3, $4)
            """,
            complaint_id,
            user["role_id"],
            user["user_id"],
            reason or f"Marked as duplicate of ticket #{duplicate_of}",
        )


async def coordinator_confirm_and_route(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    zone_id: Optional[int] = None,
    note: Optional[str] = None,
) -> None:
    async with conn.transaction():
        target_handler, target_zone = await _load_coordinator_routing_target(
            conn,
            complaint_id,
            zone_id,
            "Please review this 'Other' complaint and assign a category or priority before routing.",
        )

        await conn.execute(
            """
            UPDATE complaint
            SET
                confirmed_by = $1,
                confirmed_at = NOW(),
                handler = $2,
                zone_id = $3,
                phase = 'Triage'
            WHERE complaint_id = $4
            """,
            user["user_id"],
            target_handler,
            target_zone,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'HANDLER_CHANGE', 'Coordinator', $2, $3, $4, $5)
            """,
            complaint_id,
            target_handler,
            user["role_id"],
            user["user_id"],
            note or f"Confirmed genuine and routed to {target_handler}",
        )


async def coordinator_hand_off(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    zone_id: Optional[int] = None,
    note: Optional[str] = None,
) -> None:
    """T5: Hand off a ticket to the ZM/GM without confirming it.
    Only changes the handler; confirmed_by/confirmed_at stay empty so the ZM can confirm later."""
    async with conn.transaction():
        target_handler, target_zone = await _load_coordinator_routing_target(
            conn,
            complaint_id,
            zone_id,
            "Please review this 'Other' complaint and assign a category or priority before handing off.",
        )

        await conn.execute(
            """
            UPDATE complaint
            SET
                handler = $1,
                zone_id = $2
            WHERE complaint_id = $3
            """,
            target_handler,
            target_zone,
            complaint_id,
        )

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'HANDLER_CHANGE', 'Coordinator', $2, $3, $4, $5)
            """,
            complaint_id,
            target_handler,
            user["role_id"],
            user["user_id"],
            note or f"Handed off to {target_handler}",
        )


async def coordinator_change_category(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    new_category_id: int,
) -> None:
    async with conn.transaction():
        cat = await conn.fetchrow(
            """
            SELECT category_id, name, severity::text AS severity, level, severity_points,
                   response_sla_h, resolution_sla_h, is_sensitive, default_trade_id
            FROM complaint_category
            WHERE category_id = $1 AND is_active = TRUE
            """,
            new_category_id,
        )
        if not cat:
            raise not_found_exception("New category not found.")

        c = await conn.fetchrow(
            "SELECT urgent_flag, submitted_at, needs_priority_review FROM complaint WHERE complaint_id = $1 AND handler = 'Coordinator' FOR UPDATE",
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found or not on Coordinator's desk.")

        now = datetime.now(timezone.utc)
        is_other = _is_other_category_name(cat["name"])
        base_time = now if c["needs_priority_review"] else c["submitted_at"]

        if is_other:
            new_score = 0
            new_priority = None
            new_needs_review = True
            new_response_due = base_time + timedelta(hours=cat["response_sla_h"])
            new_resolution_due = None
            target_handler = "Coordinator"
        else:
            urgent_boost = 15 if c["urgent_flag"] else 0
            new_score = int(cat["severity_points"]) + urgent_boost
            new_priority = cat["severity"]
            new_needs_review = False
            new_response_due = base_time + timedelta(hours=cat["response_sla_h"])
            new_resolution_due = base_time + timedelta(hours=cat["resolution_sla_h"])
            target_handler = "GM" if cat["is_sensitive"] else "Coordinator"

        await conn.execute(
            """
            UPDATE complaint
            SET
                category_id = $1,
                priority = $2::severity_level,
                priority_score = $3,
                response_due_at = $4,
                resolution_due_at = $5,
                needs_priority_review = $6,
                handler = $7::handler_type,
                version = version + 1
            WHERE complaint_id = $8
            """,
            new_category_id,
            new_priority,
            new_score,
            new_response_due,
            new_resolution_due,
            new_needs_review,
            target_handler,
            complaint_id,
        )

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

        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'FIELD_CHANGE', 'category', $2, $3, $4, 'Category updated by Coordinator')
            """,
            complaint_id,
            cat["name"],
            user["role_id"],
            user["user_id"],
        )


async def coordinator_review_others(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    priority: str,
    resolution_sla_h: int,
    response_sla_h: Optional[int] = None,
    trade_id: Optional[int] = None,
    is_sensitive: bool = False,
    note: Optional[str] = None,
) -> dict[str, Any]:
    """Review an uncategorized 'Other' complaint: set priority, resolution SLA, optional trade,
    compute priority_score, and move it into the Coordinator triage queue (or GM if sensitive)."""
    async with conn.transaction():
        c = await conn.fetchrow(
            """
            SELECT complaint_id, urgent_flag, status, handler::text AS handler, needs_priority_review
            FROM complaint
            WHERE complaint_id = $1 AND handler = 'Coordinator'
            FOR UPDATE
            """,
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found or not on Coordinator's desk.")
        if c["status"] != "Reported":
            raise bad_request_exception("Only Reported complaints can be reviewed in Others triage.")

        if trade_id is not None:
            t_exists = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", trade_id)
            if not t_exists:
                raise not_found_exception(f"Trade id={trade_id} not found.")

        new_score, default_resp_h = _compute_others_priority_score(
            priority,
            resolution_sla_h,
            bool(c["urgent_flag"]),
        )
        eff_resp_h = response_sla_h if response_sla_h is not None else default_resp_h
        now = datetime.now(timezone.utc)
        new_response_due = now + timedelta(hours=eff_resp_h)
        new_resolution_due = now + timedelta(hours=resolution_sla_h)
        target_handler = "GM" if is_sensitive else "Coordinator"

        await conn.execute(
            """
            UPDATE complaint
            SET
                priority = $1::severity_level,
                priority_score = $2,
                response_due_at = $3,
                resolution_due_at = $4,
                needs_priority_review = FALSE,
                handler = $5::handler_type,
                version = version + 1
            WHERE complaint_id = $6
            """,
            priority,
            new_score,
            new_response_due,
            new_resolution_due,
            target_handler,
            complaint_id,
        )

        if trade_id is not None:
            await conn.execute(
                """
                INSERT INTO ticket_role (complaint_id, trade_id, role_status, assigned_by)
                VALUES ($1, $2, 'Open', $3)
                ON CONFLICT (complaint_id, trade_id) DO NOTHING
                """,
                complaint_id,
                trade_id,
                user["user_id"],
            )

        review_reason = (note or "").strip() or (
            f"Assessed Other complaint: {priority} priority, {resolution_sla_h}h resolution SLA"
        )
        await conn.execute(
            """
            INSERT INTO status_history (
                complaint_id, event_type, from_value, to_value, actor_role_id, actor_user_id, reason
            )
            VALUES ($1, 'FIELD_CHANGE', 'Others Review', $2, $3, $4, $5)
            """,
            complaint_id,
            f"{priority} ({new_score} pts, {resolution_sla_h}h SLA)",
            user["role_id"],
            user["user_id"],
            review_reason,
        )

    return {
        "complaint_id": complaint_id,
        "priority": priority,
        "priority_score": new_score,
        "response_sla_h": eff_resp_h,
        "resolution_sla_h": resolution_sla_h,
        "handler": target_handler,
    }
