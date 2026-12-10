from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
import asyncpg
from app.core.exceptions import (
    StructuredHTTPException,
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)
from app.data_access.parameters import get_param_int


# -- Lookups -------------------------------------------------------------------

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


# -- Others & Priority Scoring Helpers -----------------------------------------

def _is_other_category_name(name: str | None) -> bool:
    return (name or "").strip().lower() in ("other", "others")


def _derive_effective_severity_and_level(row: dict[str, Any]) -> tuple[str, int]:
    """Return effective (severity, level) accounting for reviewed/unreviewed 'Other' complaints."""
    if row.get("needs_priority_review"):
        return "Pending Review", 0

    if _is_other_category_name(row.get("category_name")) and row.get("priority"):
        p = str(row["priority"])
        score = int(row.get("priority_score") or 0)
        lvl_map = {
            "Critical": 5,
            "High": 4,
            "Medium": 3 if score >= 30 else 2,
            "Low": 1,
        }
        return p, lvl_map.get(p, 2)

    return str(row["severity"]), int(row["level"])


def _compute_others_priority_score(
    priority: str,
    resolution_sla_h: int,
    urgent_flag: bool,
) -> tuple[int, int]:
    """Compute (priority_score, default_response_sla_h) for an 'Other' complaint from priority + resolution SLA."""
    if priority == "Critical":
        base = 60 if resolution_sla_h <= 4 else (58 if resolution_sla_h <= 12 else (56 if resolution_sla_h <= 24 else 54))
        default_resp_h = 1
    elif priority == "High":
        base = 48 if resolution_sla_h <= 12 else (46 if resolution_sla_h <= 24 else (44 if resolution_sla_h <= 48 else 42))
        default_resp_h = 2
    elif priority == "Medium":
        base = 36 if resolution_sla_h <= 24 else (32 if resolution_sla_h <= 48 else (24 if resolution_sla_h <= 72 else 20))
        default_resp_h = 6
    else:  # Low
        base = 18 if resolution_sla_h <= 48 else (16 if resolution_sla_h <= 72 else (12 if resolution_sla_h <= 120 else 10))
        default_resp_h = 12
    return base + (15 if urgent_flag else 0), default_resp_h


# -- Complaint Intake ----------------------------------------------------------

async def create_complaint(
    conn: asyncpg.Connection,
    user: dict[str, Any],
    payload: Any,
) -> int:
    """Create a new complaint, calculate SLAs, priority score, and default trade."""
    async with conn.transaction():
        # 1. Resolve Location & Zone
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
            # Flat location
            if not user.get("flat_id"):
                raise bad_request_exception("Current user does not have an assigned flat.")
            flat_id = user["flat_id"]
            zone_id = user["zone_id"]

        # 2. Resolve Category & SLA details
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

        # 3. Calculate initial Priority Score & SLAs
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

        # 4. Routing & Initial State
        handler = "GM" if cat["is_sensitive"] else "Coordinator"
        phase = "Triage"
        status = "Reported"
        title = (payload.title or "").strip() or cat["name"]

        # 5. Insert Complaint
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

        # 6. Create default Ticket Role if trade assigned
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

        # 7. Attachment if provided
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

        # 8. Initial Status History record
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


# -- Listing Complaints --------------------------------------------------------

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
    p_idx = 1

    if raised_by is not None:
        query += f" AND c.raised_by = ${p_idx}"
        params.append(raised_by)
        p_idx += 1

    if handler is not None:
        query += f" AND c.handler::text = ${p_idx}"
        params.append(handler)
        p_idx += 1

    if status is not None:
        query += f" AND c.status = ${p_idx}"
        params.append(status)
        p_idx += 1

    if phase is not None:
        query += f" AND c.phase::text = ${p_idx}"
        params.append(phase)
        p_idx += 1

    if zone_id is not None:
        query += f" AND c.zone_id = ${p_idx}"
        params.append(zone_id)
        p_idx += 1

    if others_pending is not None:
        query += f" AND c.needs_priority_review = ${p_idx}"
        params.append(others_pending)
        p_idx += 1

    if queue_mode:
        # Coordinator Triage Queue: excludes unreviewed Others tickets until prioritized
        query += " AND c.needs_priority_review = FALSE ORDER BY c.priority_score DESC, c.response_due_at ASC, c.submitted_at DESC"
    else:
        query += " ORDER BY c.submitted_at DESC"

    rows = await conn.fetch(query, *params)
    complaints = [dict(r) for r in rows]

    if not complaints:
        return []

    # Attach Ticket Roles in bulk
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


# -- Complaint Detail ----------------------------------------------------------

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

    # Roles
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

    # Attachments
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

    # Status History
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


# -- Resident Actions ----------------------------------------------------------

async def resident_reply(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    reply_text: str,
) -> None:
    async with conn.transaction():
        c = await conn.fetchrow(
            "SELECT raised_by, phase::text as phase FROM complaint WHERE complaint_id = $1",
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found.")
        if c["raised_by"] != user["user_id"]:
            raise bad_request_exception("You can only reply to your own complaints.")
        if c["phase"] != "Awaiting Resident":
            raise bad_request_exception("Complaint is not currently awaiting resident clarification.")

        # Update complaint: set reply, clear question, transition back to Triage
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

        # End resident hold
        await conn.execute(
            """
            UPDATE resident_hold
            SET ended_at = NOW()
            WHERE complaint_id = $1 AND ended_at IS NULL
            """,
            complaint_id,
        )

        # Log History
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
        c = await conn.fetchrow(
            "SELECT raised_by, status FROM complaint WHERE complaint_id = $1",
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found.")
        if c["raised_by"] != user["user_id"]:
            raise bad_request_exception("You can only withdraw your own complaints.")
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
        c = await conn.fetchrow(
            "SELECT raised_by, status, phase::text as phase FROM complaint WHERE complaint_id = $1",
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found.")
        if c["raised_by"] != user["user_id"]:
            raise bad_request_exception("You can only confirm fixes for your own complaints.")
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
        c = await conn.fetchrow(
            "SELECT raised_by, phase::text as phase, reopen_count, level FROM complaint c JOIN complaint_category cat ON cat.category_id = c.category_id WHERE complaint_id = $1",
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found.")
        if c["raised_by"] != user["user_id"]:
            raise bad_request_exception("You can only reject fixes on your own complaints.")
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
            # Return to In Progress / Assigned for vendor rework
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
        c = await conn.fetchrow(
            """
            SELECT raised_by, status, resolution::text as resolution, closed_at, handler::text as handler, category_id
            FROM complaint
            WHERE complaint_id = $1
            """,
            complaint_id,
        )
        if not c:
            raise not_found_exception("Complaint not found.")
        if c["raised_by"] != user["user_id"]:
            raise bad_request_exception("You can only dispute closures on your own complaints.")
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


# -- Coordinator Actions -------------------------------------------------------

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

        now = datetime.now(timezone.utc)
        due_at = now + timedelta(hours=72)

        # 1. Update Complaint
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

        # 2. Resident Hold
        await conn.execute(
            """
            INSERT INTO resident_hold (complaint_id, hold_type, started_at)
            VALUES ($1, 'AWAITING_RESIDENT', NOW())
            """,
            complaint_id,
        )

        # 3. Notification to Resident
        await conn.execute(
            """
            INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
            VALUES ($1, $2, 'CLARIFICATION_REQUEST', 'Clarification Requested', $3)
            """,
            c["raised_by"],
            complaint_id,
            question,
        )

        # 4. Status History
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
            raise bad_request_exception("Please review this 'Other' complaint and assign a category or priority before routing.")

        target_handler = "GM" if c["is_sensitive"] else "ZM"
        target_zone = zone_id or c["zone_id"]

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
            raise bad_request_exception("Please review this 'Other' complaint and assign a category or priority before handing off.")

        target_handler = "GM" if c["is_sensitive"] else "ZM"
        target_zone = zone_id or c["zone_id"]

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

        # Update or insert default trade if not present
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


async def _get_zm_scoped_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    zm_user_id: int,
    zm_zone_id: Optional[int],
    for_update: bool = False,
) -> dict[str, Any]:
    """Fetch complaint deriving zone from flat->tower or common_area. Raises 404 if outside ZM zone."""
    eff_zm_zone = zm_zone_id
    if eff_zm_zone is None:
        eff_zm_zone = await conn.fetchval(
            "SELECT zone_id FROM zone WHERE zm_user_id = $1",
            zm_user_id,
        )
    if eff_zm_zone is None:
        raise not_found_exception("Complaint not found in your zone.")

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
    if not row or row["derived_zone_id"] != int(eff_zm_zone):
        raise not_found_exception("Complaint not found in your zone.")
    return dict(row)


async def get_eligible_vendors_for_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    zm_user_id: int,
    zm_zone_id: Optional[int],
) -> dict[str, Any]:
    """Ensure initial TicketRole from default_trade_id and fetch eligible active vendors in 1 DB round-trip."""
    eff_zm_zone = zm_zone_id
    if eff_zm_zone is None:
        eff_zm_zone = await conn.fetchval(
            "SELECT zone_id FROM zone WHERE zm_user_id = $1",
            zm_user_id,
        )
    if eff_zm_zone is None:
        raise not_found_exception("Complaint not found in your zone.")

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
        int(eff_zm_zone),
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


async def add_ticket_role(
    conn: asyncpg.Connection,
    complaint_id: int,
    user: dict[str, Any],
    trade_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        comp = await _get_zm_scoped_complaint(
            conn,
            complaint_id,
            user["user_id"],
            user.get("zone_id"),
            for_update=True,
        )
        if comp["status"] == "Closed":
            raise bad_request_exception("Cannot add trade roles to a Closed complaint.")

        t_row = await conn.fetchrow("SELECT trade_id, name FROM trade WHERE trade_id = $1", trade_id)
        if not t_row:
            raise not_found_exception(f"Trade id={trade_id} not found.")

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
        tr_row = await conn.fetchrow(
            """
            SELECT tr.ticket_role_id, tr.trade_id, t.name AS trade_name, tr.role_status::text AS role_status
            FROM ticket_role tr
            JOIN trade t ON t.trade_id = tr.trade_id
            WHERE tr.complaint_id = $1 AND tr.trade_id = $2
            """,
            complaint_id,
            trade_id,
        )
        return {**dict(tr_row), "message": f"Trade role '{t_row['name']}' added to complaint."}



# ── Zone Manager Specialized Data Access ──────────────────────────────────────

def _compute_queue_score(
    submitted_at: datetime,
    response_sla_h: int | None,
    priority: str | None,
    category_severity: str | None,
) -> float:
    """Compute queue score S based on Rule C11."""
    eff_sev = priority or category_severity or "Medium"
    w_map = {"Low": 1.0, "Medium": 2.0, "High": 3.0, "Critical": 4.0}
    w = w_map.get(eff_sev, 2.0)

    target_h = float(response_sla_h or 24)
    now = datetime.now(timezone.utc)
    if submitted_at.tzinfo is None:
        sub_utc = submitted_at.replace(tzinfo=timezone.utc)
    else:
        sub_utc = submitted_at

    elapsed_h = max(0.0, (now - sub_utc).total_seconds() / 3600.0)
    u = elapsed_h / target_h if target_h > 0 else 1.0

    if u < 1.0:
        return round(w * (1.0 + u), 3)
    else:
        return round(10.0 + 10.0 * (u - 1.0) + w, 3)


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

    if status:
        params.append(status)
        conditions.append(f"c.status = ${len(params)}")
    if phase:
        params.append(phase)
        conditions.append(f"c.phase::text = ${len(params)}")
    if handler:
        params.append(handler)
        conditions.append(f"c.handler::text = ${len(params)}")
    if priority:
        params.append(priority)
        conditions.append(f"c.priority::text = ${len(params)}")

    where_clause = " AND ".join(conditions)

    count_sql = f"SELECT COUNT(*) FROM complaint c WHERE {where_clause}"
    total = await conn.fetchval(count_sql, *params)

    offset = (page - 1) * page_size
    params.extend([page_size, offset])

    sql = f"""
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

    sql = f"""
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
        WHERE {where_clause}
    """
    row = await conn.fetchrow(sql, *params)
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


async def log_status_history(
    conn: asyncpg.Connection,
    complaint_id: int,
    event_type: str,
    from_value: str | None,
    to_value: str | None,
    actor_user_id: int,
    actor_role_id: int = 3,
    reason: str | None = None,
    ticket_role_id: int | None = None,
) -> None:
    await conn.execute(
        """
        INSERT INTO status_history (
            complaint_id, ticket_role_id, event_type, from_value, to_value,
            actor_role_id, actor_user_id, reason, occurred_at
        ) VALUES ($1, $2, $3::event_type, $4, $5, $6, $7, $8, NOW())
        """,
        complaint_id,
        ticket_role_id,
        event_type,
        from_value,
        to_value,
        actor_role_id,
        actor_user_id,
        reason,
    )


async def zm_take_over(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, handler, status, phase, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        from_handler = str(row["handler"])
        await conn.execute(
            """
            UPDATE complaint 
            SET handler = 'ZM',
                zm_acted_at = COALESCE(zm_acted_at, NOW()),
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
        )
        await log_status_history(conn, complaint_id, "HANDLER_CHANGE", from_handler, "ZM", user_id, reason="ZM Take Over")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_confirm(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, confirmed_by, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        await conn.execute(
            """
            UPDATE complaint 
            SET confirmed_by = $2,
                confirmed_at = NOW(),
                zm_acted_at = COALESCE(zm_acted_at, NOW()),
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
            user_id,
        )
        await log_status_history(conn, complaint_id, "CONFIRMED", None, str(user_id), user_id, reason="ZM Confirmed")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_send_back(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    reason_code: str,
    reason: str,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, send_back_count, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        count = row["send_back_count"]
        if count == 0:
            await conn.execute(
                """
                UPDATE complaint 
                SET send_back_count = 1,
                    send_back_reason = $2::sendback_reason,
                    handler = 'Coordinator',
                    confirmed_by = NULL,
                    confirmed_at = NULL,
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                reason_code,
            )
            await log_status_history(conn, complaint_id, "HANDLER_CHANGE", "ZM", "Coordinator", user_id, reason=f"Send back: {reason_code} - {reason}")
        else:
            await conn.execute(
                """
                UPDATE complaint 
                SET send_back_count = send_back_count + 1,
                    handler = 'GM',
                    escalated_flag = TRUE,
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
            )
            await log_status_history(conn, complaint_id, "HANDLER_CHANGE", "ZM", "GM", user_id, reason=f"Escalated (second send-back): {reason}")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_assign_vendors(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    priority: Optional[str],
    roles_input: list[dict[str, Any]],
    user_id: int,
    zone_id: Optional[int],
) -> dict[str, Any]:
    if not roles_input:
        raise StructuredHTTPException(422, "vendor_not_eligible", "At least one role assignment is required.")

    async with conn.transaction():
        row = await _get_zm_scoped_complaint(conn, complaint_id, user_id, zone_id, for_update=True)
        if row["status"] == "Closed":
            raise StructuredHTTPException(422, "invalid_state", "Cannot assign vendors on a Closed complaint.")
        if row["handler"] == "GM":
            raise StructuredHTTPException(422, "invalid_state", "Complaint is on the GM's desk.")

        # STEP 1 (before version check & job counter check): resolve trades + enforce VendorTrade & active check
        resolved_roles: list[dict[str, Any]] = []
        seen_trades: set[int] = set()
        for r_in in roles_input:
            tr_id = r_in.get("ticket_role_id")
            t_id = r_in.get("trade_id")
            v_id = int(r_in["vendor_id"])

            if tr_id is not None:
                tr_row = await conn.fetchrow(
                    """
                    SELECT tr.ticket_role_id, tr.trade_id, t.name AS trade_name, tr.complaint_id
                    FROM ticket_role tr
                    JOIN trade t ON t.trade_id = tr.trade_id
                    WHERE tr.ticket_role_id = $1
                    """,
                    int(tr_id),
                )
                if not tr_row or tr_row["complaint_id"] != complaint_id:
                    raise StructuredHTTPException(
                        422, "vendor_not_eligible", f"Ticket role {tr_id} does not belong to complaint #{complaint_id}."
                    )
                if t_id is not None and int(t_id) != tr_row["trade_id"]:
                    raise StructuredHTTPException(
                        422, "vendor_not_eligible", "Role trade_id does not match ticket_role_id."
                    )
                eff_trade_id = int(tr_row["trade_id"])
                eff_trade_name = str(tr_row["trade_name"])
            else:
                t_row = await conn.fetchrow("SELECT trade_id, name FROM trade WHERE trade_id = $1", int(t_id))
                if not t_row:
                    raise StructuredHTTPException(422, "vendor_not_eligible", f"Trade {t_id} does not exist.")
                eff_trade_id = int(t_row["trade_id"])
                eff_trade_name = str(t_row["name"])

            if eff_trade_id in seen_trades:
                raise StructuredHTTPException(
                    422, "vendor_not_eligible", f"Duplicate trade role for {eff_trade_name}."
                )
            seen_trades.add(eff_trade_id)

            v_row = await conn.fetchrow(
                """
                SELECT v.vendor_id, v.company_name, v.is_active, u.is_active AS user_active,
                       COALESCE(v.max_concurrent_jobs, v.capacity, 3) AS max_cap,
                       COALESCE(v.active_load, v.current_load, 0) AS active_load
                FROM vendor v
                JOIN "user" u ON u.user_id = v.vendor_id
                WHERE v.vendor_id = $1
                """,
                v_id,
            )
            if not v_row or not v_row["is_active"] or not v_row["user_active"]:
                raise StructuredHTTPException(
                    422,
                    "vendor_not_eligible",
                    f"Vendor is inactive or does not do {eff_trade_name}",
                )

            does_trade = await conn.fetchval(
                "SELECT 1 FROM vendor_trade WHERE vendor_id = $1 AND trade_id = $2",
                v_id,
                eff_trade_id,
            )
            if not does_trade:
                raise StructuredHTTPException(
                    422,
                    "vendor_not_eligible",
                    f"Vendor does not do {eff_trade_name}",
                )

            resolved_roles.append(
                {
                    "ticket_role_id": int(tr_id) if tr_id is not None else None,
                    "trade_id": eff_trade_id,
                    "trade_name": eff_trade_name,
                    "vendor_id": v_id,
                    "company_name": str(v_row["company_name"]),
                    "max_cap": int(v_row["max_cap"]),
                    "active_load": int(v_row["active_load"]),
                }
            )

        # STEP 2: version check
        if row["version"] != current_version:
            raise StructuredHTTPException(
                409, "version_conflict", "Complaint was modified concurrently. Please refresh."
            )

        # STEP 3: vendor job counter check
        for rr in resolved_roles:
            if rr["active_load"] >= rr["max_cap"]:
                raise StructuredHTTPException(
                    409,
                    "vendor_full",
                    f"Vendor {rr['company_name']} is at full capacity ({rr['active_load']} of {rr['max_cap']}).",
                )

        eff_priority = priority or row["priority"] or row["category_severity"] or "Medium"

        await conn.execute(
            """
            UPDATE complaint
            SET priority = $2::severity_level,
                phase = 'Assigned',
                handler = 'ZM',
                zm_acted_at = COALESCE(zm_acted_at, NOW()),
                confirmed_by = COALESCE(confirmed_by, $3),
                confirmed_at = COALESCE(confirmed_at, NOW()),
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
            eff_priority,
            user_id,
        )

        # Release active_load slots only if replacing an In Progress role assigned to another vendor
        existing_roles = await conn.fetch(
            "SELECT ticket_role_id, trade_id, vendor_id, role_status::text AS role_status FROM ticket_role WHERE complaint_id = $1",
            complaint_id,
        )
        new_vendor_by_trade = {rr["trade_id"]: rr["vendor_id"] for rr in resolved_roles}
        for er in existing_roles:
            if (
                er["role_status"] == "In Progress"
                and er["vendor_id"] is not None
                and er["trade_id"] in new_vendor_by_trade
                and new_vendor_by_trade[er["trade_id"]] != er["vendor_id"]
            ):
                await conn.execute(
                    "UPDATE vendor SET active_load = GREATEST(0, COALESCE(active_load, 0) - 1) WHERE vendor_id = $1",
                    er["vendor_id"],
                )

        offer_interval = "2 hours" if eff_priority == "Critical" else "12 hours"
        history_pairs: list[str] = []
        for rr in resolved_roles:
            await conn.execute(
                f"""
                INSERT INTO ticket_role (
                    complaint_id, trade_id, vendor_id, role_status, assigned_by,
                    offered_at, offer_due_at
                ) VALUES ($1, $2, $3, 'Open', $4, NOW(), NOW() + INTERVAL '{offer_interval}')
                ON CONFLICT (complaint_id, trade_id) DO UPDATE SET
                    vendor_id = EXCLUDED.vendor_id,
                    role_status = 'Open',
                    assigned_by = EXCLUDED.assigned_by,
                    offered_at = NOW(),
                    offer_due_at = EXCLUDED.offer_due_at,
                    accepted_at = NULL,
                    started_at = NULL,
                    done_at = NULL,
                    done_note = NULL
                """,
                complaint_id,
                rr["trade_id"],
                rr["vendor_id"],
                user_id,
            )
            await conn.execute(
                """
                INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
                VALUES ($1, $2, 'STATUS_UPDATE', 'New Job Offer Assigned', $3)
                """,
                rr["vendor_id"],
                complaint_id,
                f"You have been assigned to Complaint #{complaint_id} ({rr['trade_name']}, {eff_priority} priority).",
            )
            history_pairs.append(f"{rr['trade_name']}: {rr['company_name']}")

        history_note = f"Assigned ({eff_priority}) — " + "; ".join(history_pairs)
        await log_status_history(
            conn,
            complaint_id,
            "PHASE_CHANGE",
            str(row["phase"]),
            "Assigned",
            user_id,
            actor_role_id=3,
            reason=history_note,
        )

    return await get_complaint_by_id(conn, complaint_id, row["derived_zone_id"])  # type: ignore


async def zm_verify(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    user_id: int,
    zone_id: int,
    note: str | None = None,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, status, phase, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        await conn.execute(
            """
            UPDATE complaint 
            SET status = 'Under Review',
                phase = 'Confirming',
                resolved_at = NOW(),
                confirm_due_at = NOW() + INTERVAL '48 hours',
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
        )
        await log_status_history(conn, complaint_id, "PHASE_CHANGE", str(row["phase"]), "Confirming", user_id, reason=note or "Work verified by ZM")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_rework(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    reason: str,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, reopen_count, phase, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        reopens = row["reopen_count"] + 1
        if reopens <= 2:
            await conn.execute(
                """
                UPDATE complaint 
                SET status = 'In Progress',
                    phase = 'Assigned',
                    reopen_count = $2,
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                reopens,
            )
            reopen_roles = await conn.fetch(
                "SELECT vendor_id, role_status::text AS role_status FROM ticket_role WHERE complaint_id = $1 AND vendor_id IS NOT NULL",
                complaint_id,
            )
            await conn.execute(
                "UPDATE ticket_role SET role_status = 'Open', accepted_at = NULL, started_at = NULL, done_at = NULL WHERE complaint_id = $1",
                complaint_id,
            )
            for rr in reopen_roles:
                if rr["role_status"] == "In Progress":
                    await conn.execute(
                        "UPDATE vendor SET active_load = GREATEST(0, COALESCE(active_load, 0) - 1) WHERE vendor_id = $1",
                        rr["vendor_id"],
                    )
                await conn.execute(
                    """
                    INSERT INTO notification (user_id, complaint_id, notification_type, title, message)
                    VALUES ($1, $2, 'STATUS_UPDATE', 'Rework Requested', $3)
                    """,
                    rr["vendor_id"],
                    complaint_id,
                    f"Rework requested on Complaint #{complaint_id}: {reason}",
                )
            await log_status_history(conn, complaint_id, "PHASE_CHANGE", str(row["phase"]), "Assigned", user_id, reason=f"Rework ordered: {reason}")
        else:
            await conn.execute(
                """
                UPDATE complaint 
                SET reopen_count = 2,
                    handler = 'GM',
                    escalated_flag = TRUE,
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
            )
            await log_status_history(conn, complaint_id, "HANDLER_CHANGE", "ZM", "GM", user_id, reason=f"Escalated (Reopen limit reached): {reason}")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_handle_dispute(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    decision: str,
    user_id: int,
    zone_id: int,
    reason: str | None = None,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, status, resolution, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        if decision == "uphold":
            await conn.execute(
                """
                UPDATE complaint 
                SET status = 'Reported',
                    phase = 'Triage',
                    handler = 'ZM',
                    resolution = NULL,
                    resolution_note = NULL,
                    confirmed_by = $2,
                    confirmed_at = NOW(),
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                user_id,
            )
            await log_status_history(conn, complaint_id, "STATUS_CHANGE", "Disputed", "Reported", user_id, reason=reason or "Dispute upheld by ZM")
        else:
            await conn.execute(
                """
                UPDATE complaint 
                SET status = 'Closed',
                    resolution_note = $2,
                    version = version + 1
                WHERE complaint_id = $1
                """,
                complaint_id,
                reason or "Dispute rejected by ZM",
            )
            await log_status_history(conn, complaint_id, "STATUS_CHANGE", "Disputed", "Closed", user_id, reason=reason or "Dispute rejected by ZM")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_escalate(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    reason: str,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, handler, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        from_handler = str(row["handler"])
        await conn.execute(
            """
            UPDATE complaint 
            SET handler = 'GM',
                escalated_flag = TRUE,
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
        )
        await log_status_history(conn, complaint_id, "HANDLER_CHANGE", from_handler, "GM", user_id, reason=f"Escalated to GM: {reason}")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


async def zm_close_duplicate(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    original_id: int,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await conn.fetchrow(
            "SELECT version, zone_id FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
            complaint_id,
        )
        if not row or row["zone_id"] != zone_id:
            raise not_found_exception("Complaint not found in your zone.")
        if row["version"] != current_version:
            raise conflict_exception("Complaint was modified concurrently. Please refresh.")

        orig = await conn.fetchrow(
            "SELECT complaint_id, status FROM complaint WHERE complaint_id = $1",
            original_id,
        )
        if not orig:
            raise bad_request_exception(f"Original ticket #{original_id} does not exist.")

        await conn.execute(
            """
            UPDATE complaint 
            SET status = 'Closed',
                phase = NULL,
                resolution = 'Duplicate',
                duplicate_of = $2,
                closed_at = NOW(),
                dispute_due_at = NOW() + INTERVAL '7 days',
                version = version + 1
            WHERE complaint_id = $1
            """,
            complaint_id,
            original_id,
        )
        await log_status_history(conn, complaint_id, "STATUS_CHANGE", "Reported", "Closed", user_id, reason=f"Marked duplicate of #{original_id}")

    return await get_complaint_by_id(conn, complaint_id, zone_id)  # type: ignore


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
