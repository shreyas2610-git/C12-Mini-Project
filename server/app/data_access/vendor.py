from __future__ import annotations

"""Vendor-portal data access layer.

Role status values match the DB enum role_status_type:
    'Open'        – assigned, waiting for vendor to accept
    'In Progress' – vendor accepted (and optionally started)
    'Done'        – vendor marked the role complete

Slot field: `active_load` tracks In-Progress roles (with `max_concurrent_jobs`,
falling back to `capacity` when NULL).
Slot is incremented on accept and decremented inside the Done transaction
exactly once when transitioning from 'In Progress' -> 'Done'. A second Done call
changes nothing and releases nothing.
"""

from datetime import datetime, timezone
from typing import Any, Optional

import asyncpg
from fastapi import HTTPException

from app.core.exceptions import bad_request_exception, forbidden_exception, not_found_exception


def _now() -> datetime:
    return datetime.now(timezone.utc)


RS_OPEN = "Open"
RS_IN_PROGRESS = "In Progress"
RS_DONE = "Done"
VENDOR_ROLE_ID = 4


# ── Vendor profile & summary ──────────────────────────────────────────────────

async def get_vendor_profile(conn: asyncpg.Connection, vendor_id: int) -> dict[str, Any]:
    row = await conn.fetchrow(
        """
        SELECT
            v.vendor_id,
            u.full_name,
            u.email,
            u.is_active,
            v.company_name,
            v.capacity,
            COALESCE(v.max_concurrent_jobs, v.capacity, 3) AS max_concurrent_jobs,
            v.current_load,
            COALESCE(v.active_load, 0) AS active_load,
            (COALESCE(v.max_concurrent_jobs, v.capacity, 3) - COALESCE(v.active_load, 0)) AS free_slots,
            COALESCE(
                array_agg(DISTINCT t.name ORDER BY t.name) FILTER (WHERE t.name IS NOT NULL),
                '{}'
            ) AS trade_names,
            COALESCE(
                array_agg(DISTINCT t.trade_id ORDER BY t.trade_id) FILTER (WHERE t.trade_id IS NOT NULL),
                '{}'
            ) AS trade_ids
        FROM vendor v
        JOIN "user" u ON u.user_id = v.vendor_id
        LEFT JOIN vendor_trade vt ON vt.vendor_id = v.vendor_id
        LEFT JOIN trade t ON t.trade_id = vt.trade_id
        WHERE v.vendor_id = $1
        GROUP BY v.vendor_id, u.full_name, u.email, u.is_active,
                 v.company_name, v.capacity, v.max_concurrent_jobs,
                 v.current_load, v.active_load
        """,
        vendor_id,
    )
    if not row:
        raise not_found_exception("Vendor not found.")
    return dict(row)


async def get_vendor_summary(conn: asyncpg.Connection, vendor_id: int) -> dict[str, Any]:
    """Return capacity + load stats plus this-month done count."""
    profile = await get_vendor_profile(conn, vendor_id)

    done_this_month: int = await conn.fetchval(
        """
        SELECT COUNT(*) FROM ticket_role
        WHERE vendor_id = $1
          AND role_status = 'Done'
          AND done_at >= date_trunc('month', now() AT TIME ZONE 'UTC')
        """,
        vendor_id,
    ) or 0

    return {
        "active_load": profile["active_load"],
        "capacity": profile["max_concurrent_jobs"],
        "free_slots": int(profile["free_slots"]),
        "done_this_month": int(done_this_month),
        "company_name": profile["company_name"],
        "trade_names": list(profile["trade_names"]),
        "is_active": profile["is_active"],
    }


# ── Job listing & detail ──────────────────────────────────────────────────────

_JOB_SELECT = """
    SELECT
        tr.ticket_role_id,
        tr.complaint_id,
        tr.trade_id,
        t.name                       AS trade_name,
        tr.role_status::text         AS role_status,
        tr.vendor_id,
        tr.offered_at,
        tr.offer_due_at,
        tr.accepted_at,
        tr.started_at,
        tr.done_at,
        tr.done_note,
        c.title,
        c.description,
        c.status                     AS complaint_status,
        c.phase::text                AS phase,
        c.handler::text              AS handler,
        c.priority::text             AS priority,
        c.urgent_flag,
        c.response_due_at,
        c.resolution_due_at,
        c.zone_id,
        z.name                       AS zone_name,
        c.category_id,
        cat.name                     AS category_name,
        cat.severity::text           AS category_severity,
        c.flat_id,
        f.flat_number,
        tower.name                   AS tower_name,
        c.common_area_id,
        ca.name                      AS common_area_name,
        CASE WHEN c.flat_id IS NOT NULL THEN 'Flat' ELSE 'CommonArea' END AS location_type,
        c.reopen_count,
        c.resolution::text           AS resolution,
        zm_user.full_name            AS zm_name,
        res_user.full_name           AS resident_name
    FROM ticket_role tr
    JOIN complaint c ON c.complaint_id = tr.complaint_id
    JOIN trade t ON t.trade_id = tr.trade_id
    LEFT JOIN complaint_category cat ON cat.category_id = c.category_id
    LEFT JOIN zone z ON z.zone_id = c.zone_id
    LEFT JOIN flat f ON f.flat_id = c.flat_id
    LEFT JOIN tower ON tower.tower_id = f.tower_id
    LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
    LEFT JOIN "user" zm_user ON zm_user.user_id = z.zm_user_id
    LEFT JOIN "user" res_user ON res_user.user_id = c.raised_by
"""


async def list_vendor_jobs(
    conn: asyncpg.Connection,
    vendor_id: int,
    status_filter: Optional[str] = None,
) -> list[dict[str, Any]]:
    """List all ticket_roles assigned to this vendor."""
    if status_filter == "new":
        role_statuses = [RS_OPEN]
    elif status_filter == "in_progress":
        role_statuses = [RS_IN_PROGRESS]
    elif status_filter == "done":
        role_statuses = [RS_DONE]
    else:
        role_statuses = [RS_OPEN, RS_IN_PROGRESS, RS_DONE]

    rows = await conn.fetch(
        _JOB_SELECT
        + """
        WHERE tr.vendor_id = $1
          AND tr.role_status = ANY($2::role_status_type[])
        ORDER BY
            CASE tr.role_status::text
                WHEN 'Open'        THEN 1
                WHEN 'In Progress' THEN 2
                WHEN 'Done'        THEN 3
                ELSE 4
            END,
            c.resolution_due_at ASC NULLS LAST,
            tr.offered_at ASC NULLS LAST
        """,
        vendor_id,
        role_statuses,
    )
    return [dict(r) for r in rows]


async def get_vendor_job_detail(
    conn: asyncpg.Connection,
    vendor_id: int,
    ticket_role_id: int,
) -> dict[str, Any]:
    """Return single job detail with history, notes, and attachments. 404 if not owned by vendor."""
    row = await conn.fetchrow(
        _JOB_SELECT + " WHERE tr.ticket_role_id = $1",
        ticket_role_id,
    )
    if not row or row["vendor_id"] != vendor_id:
        raise not_found_exception(f"Job {ticket_role_id} not found.")

    result = dict(row)
    complaint_id = result["complaint_id"]

    history = await conn.fetch(
        """
        SELECT
            sh.history_id,
            sh.event_type::text   AS event_type,
            sh.from_value,
            sh.to_value,
            sh.reason,
            sh.occurred_at,
            r.name                AS actor_role_name
        FROM status_history sh
        JOIN role r ON r.role_id = sh.actor_role_id
        WHERE sh.complaint_id = $1
        ORDER BY sh.occurred_at ASC
        """,
        complaint_id,
    )
    result["history"] = [dict(h) for h in history]

    try:
        notes = await conn.fetch(
            """
            SELECT vn.note_id, vn.note, vn.created_at, u.full_name AS author_name
            FROM vendor_note vn
            JOIN "user" u ON u.user_id = vn.vendor_id
            WHERE vn.ticket_role_id = $1
            ORDER BY vn.created_at ASC
            """,
            ticket_role_id,
        )
        result["notes"] = [dict(n) for n in notes]
    except asyncpg.exceptions.UndefinedTableError:
        result["notes"] = []

    attachments = await conn.fetch(
        """
        SELECT attachment_id, ticket_role_id, file_ref, caption, uploaded_at
        FROM attachment
        WHERE complaint_id = $1
        ORDER BY uploaded_at ASC
        """,
        complaint_id,
    )
    result["attachments"] = [dict(a) for a in attachments]

    return result


async def resolve_ticket_role_for_complaint(
    conn: asyncpg.Connection,
    vendor_id: int,
    complaint_id: int,
) -> int:
    """Resolve ticket_role_id for /complaints/{id}/* vendor endpoints. Raises 404 if missing complaint or 403 if not assigned to vendor."""
    c_exists = await conn.fetchval(
        "SELECT 1 FROM complaint WHERE complaint_id = $1", complaint_id
    )
    if not c_exists:
        raise not_found_exception(f"Complaint {complaint_id} not found.")

    tr_id = await conn.fetchval(
        """
        SELECT ticket_role_id
        FROM ticket_role
        WHERE complaint_id = $1 AND vendor_id = $2
        ORDER BY CASE role_status::text WHEN 'In Progress' THEN 1 WHEN 'Open' THEN 2 ELSE 3 END
        LIMIT 1
        """,
        complaint_id,
        vendor_id,
    )
    if not tr_id:
        raise forbidden_exception
    return int(tr_id)


async def _log_vendor_history(
    conn: asyncpg.Connection,
    complaint_id: int,
    ticket_role_id: int,
    event_type: str,
    from_value: Optional[str],
    to_value: str,
    vendor_id: int,
    reason: Optional[str] = None,
) -> None:
    await conn.execute(
        """
        INSERT INTO status_history (
            complaint_id, ticket_role_id, event_type, from_value, to_value,
            actor_role_id, actor_user_id, reason, occurred_at
        )
        VALUES ($1, $2, $3::event_type, $4, $5, $6, $7, $8, NOW())
        """,
        complaint_id,
        ticket_role_id,
        event_type,
        from_value,
        to_value,
        VENDOR_ROLE_ID,
        vendor_id,
        reason,
    )


# ── Accept ────────────────────────────────────────────────────────────────────

async def vendor_accept_job(
    conn: asyncpg.Connection,
    vendor_id: int,
    ticket_role_id: int,
) -> dict[str, Any]:
    """Accept an offered role (Open -> In Progress). 403 if unassigned to caller."""
    async with conn.transaction():
        role = await conn.fetchrow(
            """
            SELECT tr.ticket_role_id, tr.vendor_id, tr.role_status::text AS role_status,
                   tr.complaint_id,
                   c.status AS complaint_status, c.phase::text AS phase, c.version,
                   c.first_accepted_at,
                   COALESCE(v.active_load, 0) AS active_load,
                   COALESCE(v.max_concurrent_jobs, v.capacity, 3) AS max_concurrent_jobs
            FROM ticket_role tr
            JOIN complaint c ON c.complaint_id = tr.complaint_id
            LEFT JOIN vendor v ON v.vendor_id = tr.vendor_id
            WHERE tr.ticket_role_id = $1
            FOR UPDATE OF tr, c
            """,
            ticket_role_id,
        )
        if not role:
            raise not_found_exception(f"Job {ticket_role_id} not found.")
        if role["vendor_id"] != vendor_id:
            raise forbidden_exception

        if role["complaint_status"] == "Closed":
            raise HTTPException(status_code=422, detail="Cannot act on a Closed complaint.")

        rs = role["role_status"]
        if rs in (RS_IN_PROGRESS, RS_DONE):
            return {"message": "Already accepted.", "role_status": rs}

        if role["active_load"] >= role["max_concurrent_jobs"]:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot accept: you are at full capacity ({role['max_concurrent_jobs']} jobs).",
            )

        now = _now()

        await conn.execute(
            """
            UPDATE ticket_role
            SET role_status = 'In Progress', accepted_at = $1
            WHERE ticket_role_id = $2
            """,
            now,
            ticket_role_id,
        )

        await conn.execute(
            "UPDATE vendor SET active_load = COALESCE(active_load, 0) + 1 WHERE vendor_id = $1",
            vendor_id,
        )

        complaint_status = role["complaint_status"]
        new_version = role["version"] + 1
        if complaint_status == "Reported":
            await conn.execute(
                """
                UPDATE complaint
                SET status = 'In Progress',
                    phase = 'Accepted',
                    first_accepted_at = COALESCE(first_accepted_at, $1),
                    version = $2
                WHERE complaint_id = $3
                """,
                now,
                new_version,
                role["complaint_id"],
            )
            await _log_vendor_history(
                conn,
                role["complaint_id"],
                ticket_role_id,
                "STATUS_CHANGE",
                "Reported",
                "In Progress",
                vendor_id,
                "Vendor accepted job offer",
            )
        elif complaint_status in ("In Progress", "Escalated") and role["phase"] in ("Assigned", "Triage"):
            target_phase = "Accepted" if complaint_status == "In Progress" else role["phase"]
            await conn.execute(
                """
                UPDATE complaint
                SET phase = $1::phase_type,
                    first_accepted_at = COALESCE(first_accepted_at, $2),
                    version = $3
                WHERE complaint_id = $4
                """,
                target_phase,
                now,
                new_version,
                role["complaint_id"],
            )
            await _log_vendor_history(
                conn,
                role["complaint_id"],
                ticket_role_id,
                "ROLE_EVENT",
                "Open",
                "In Progress",
                vendor_id,
                "Vendor accepted job role",
            )
        else:
            await _log_vendor_history(
                conn,
                role["complaint_id"],
                ticket_role_id,
                "ROLE_EVENT",
                "Open",
                "In Progress",
                vendor_id,
                "Vendor accepted job role",
            )

        return {"message": "Job accepted.", "role_status": RS_IN_PROGRESS}


# ── Start ─────────────────────────────────────────────────────────────────────

async def vendor_start_job(
    conn: asyncpg.Connection,
    vendor_id: int,
    ticket_role_id: int,
) -> dict[str, Any]:
    """Start work on an accepted role. Records started_at; moves ticket phase to Working."""
    async with conn.transaction():
        role = await conn.fetchrow(
            """
            SELECT tr.ticket_role_id, tr.vendor_id,
                   tr.role_status::text AS role_status,
                   tr.started_at,
                   tr.complaint_id,
                   c.status AS complaint_status, c.phase::text AS phase, c.version
            FROM ticket_role tr
            JOIN complaint c ON c.complaint_id = tr.complaint_id
            WHERE tr.ticket_role_id = $1
            FOR UPDATE OF tr, c
            """,
            ticket_role_id,
        )
        if not role:
            raise not_found_exception(f"Job {ticket_role_id} not found.")
        if role["vendor_id"] != vendor_id:
            raise forbidden_exception

        if role["complaint_status"] == "Closed":
            raise HTTPException(status_code=422, detail="Cannot act on a Closed complaint.")

        rs = role["role_status"]
        if rs == RS_IN_PROGRESS and role["started_at"]:
            return {"message": "Already started.", "role_status": rs}
        if rs == RS_DONE:
            raise HTTPException(status_code=422, detail="Role is already done.")
        if rs != RS_IN_PROGRESS:
            raise HTTPException(
                status_code=422,
                detail=f"Cannot start from status '{rs}'. Accept the job first.",
            )

        now = _now()
        await conn.execute(
            "UPDATE ticket_role SET started_at = $1 WHERE ticket_role_id = $2",
            now,
            ticket_role_id,
        )

        if role["phase"] != "Working":
            new_version = role["version"] + 1
            await conn.execute(
                """
                UPDATE complaint
                SET phase = 'Working', version = $1
                WHERE complaint_id = $2
                """,
                new_version,
                role["complaint_id"],
            )
            await _log_vendor_history(
                conn,
                role["complaint_id"],
                ticket_role_id,
                "PHASE_CHANGE",
                role["phase"],
                "Working",
                vendor_id,
                "Vendor started work on site",
            )
        else:
            await _log_vendor_history(
                conn,
                role["complaint_id"],
                ticket_role_id,
                "ROLE_EVENT",
                "Accepted",
                "Working",
                vendor_id,
                "Vendor started role work",
            )

        return {"message": "Work started.", "role_status": RS_IN_PROGRESS}


# ── Add note ──────────────────────────────────────────────────────────────────

async def vendor_add_note(
    conn: asyncpg.Connection,
    vendor_id: int,
    ticket_role_id: int,
    note: Optional[str],
) -> dict[str, Any]:
    """Insert a timestamped vendor progress note."""
    if not note or not note.strip():
        raise bad_request_exception("Note text cannot be empty.")

    role = await conn.fetchrow(
        """
        SELECT tr.vendor_id, tr.role_status::text AS role_status, tr.complaint_id, c.status AS complaint_status
        FROM ticket_role tr
        JOIN complaint c ON c.complaint_id = tr.complaint_id
        WHERE tr.ticket_role_id = $1
        """,
        ticket_role_id,
    )
    if not role:
        raise not_found_exception(f"Job {ticket_role_id} not found.")
    if role["vendor_id"] != vendor_id:
        raise forbidden_exception
    if role["complaint_status"] == "Closed":
        raise HTTPException(status_code=422, detail="Cannot act on a Closed complaint.")
    if role["role_status"] != RS_IN_PROGRESS:
        raise HTTPException(status_code=422, detail="Notes can only be added on In Progress roles.")

    clean_note = note.strip()
    note_id: int = await conn.fetchval(
        """
        INSERT INTO vendor_note (vendor_id, ticket_role_id, note, created_at)
        VALUES ($1, $2, $3, $4)
        RETURNING note_id
        """,
        vendor_id,
        ticket_role_id,
        clean_note,
        _now(),
    )
    await _log_vendor_history(
        conn,
        role["complaint_id"],
        ticket_role_id,
        "ROLE_EVENT",
        "Note",
        "Progress Note",
        vendor_id,
        clean_note,
    )
    return {"note_id": note_id, "message": "Note added."}


# ── Mark done ─────────────────────────────────────────────────────────────────

async def vendor_mark_done(
    conn: asyncpg.Connection,
    vendor_id: int,
    ticket_role_id: int,
    note: Optional[str],
    attachment_url: Optional[str] = None,
) -> dict[str, Any]:
    """Mark role done. Mandatory note -> 400 if empty.

    Idempotent: 2nd Done call releases 0 slots and changes nothing.
    Must be started first -> 422 if Done before Start.
    """
    if not note or not note.strip():
        raise bad_request_exception("A completion note is required to mark a job done.")

    async with conn.transaction():
        role = await conn.fetchrow(
            """
            SELECT tr.ticket_role_id, tr.vendor_id,
                   tr.role_status::text AS role_status,
                   tr.done_at,
                   tr.complaint_id,
                   tr.started_at,
                   c.status AS complaint_status, c.phase::text AS phase,
                   c.handler::text AS handler, c.version, c.zone_id
            FROM ticket_role tr
            JOIN complaint c ON c.complaint_id = tr.complaint_id
            WHERE tr.ticket_role_id = $1
            FOR UPDATE OF tr, c
            """,
            ticket_role_id,
        )
        if not role:
            raise not_found_exception(f"Job {ticket_role_id} not found.")
        if role["vendor_id"] != vendor_id:
            raise forbidden_exception

        rs = role["role_status"]

        if role["complaint_status"] == "Closed":
            raise HTTPException(status_code=422, detail="Cannot act on a Closed complaint.")

        # Idempotent: second Done must change nothing and release nothing
        if rs == RS_DONE:
            return {
                "message": "Already done. No slot released.",
                "role_status": rs,
                "ticket_moved": False,
            }

        if rs == RS_OPEN:
            raise HTTPException(status_code=422, detail="Must Accept and Start the job before marking Done.")
        if rs != RS_IN_PROGRESS:
            raise HTTPException(status_code=422, detail=f"Cannot mark done from status '{rs}'.")
        if not role["started_at"]:
            raise HTTPException(status_code=422, detail="Must Start work before marking Done.")

        now = _now()
        clean_note = note.strip()

        await conn.execute(
            """
            UPDATE ticket_role
            SET role_status = 'Done', done_at = $1, done_note = $2
            WHERE ticket_role_id = $3
            """,
            now,
            clean_note,
            ticket_role_id,
        )

        # Release exactly one slot inside same transaction
        await conn.execute(
            """
            UPDATE vendor
            SET active_load = GREATEST(0, COALESCE(active_load, 0) - 1)
            WHERE vendor_id = $1
            """,
            vendor_id,
        )

        if attachment_url and attachment_url.strip():
            await conn.execute(
                """
                INSERT INTO attachment (complaint_id, ticket_role_id, file_ref, uploaded_by, uploaded_at)
                VALUES ($1, $2, $3, $4, $5)
                """,
                role["complaint_id"],
                ticket_role_id,
                attachment_url.strip(),
                vendor_id,
                now,
            )

        await _log_vendor_history(
            conn,
            role["complaint_id"],
            ticket_role_id,
            "ROLE_EVENT",
            "In Progress",
            "Done",
            vendor_id,
            clean_note,
        )

        pending_count: int = await conn.fetchval(
            """
            SELECT COUNT(*) FROM ticket_role
            WHERE complaint_id = $1 AND role_status != 'Done'
            """,
            role["complaint_id"],
        ) or 0

        ticket_moved = False
        if pending_count == 0:
            new_version = role["version"] + 1
            # Keep handler GM if currently on GM desk; otherwise ZM verifies
            next_status = "Escalated" if role["complaint_status"] == "Escalated" else "Completed"
            await conn.execute(
                """
                UPDATE complaint
                SET status = $1, phase = 'Verifying', version = $2
                WHERE complaint_id = $3
                """,
                next_status,
                new_version,
                role["complaint_id"],
            )
            await _log_vendor_history(
                conn,
                role["complaint_id"],
                ticket_role_id,
                "STATUS_CHANGE",
                role["complaint_status"],
                next_status,
                vendor_id,
                "All vendor roles completed; awaiting verification",
            )
            ticket_moved = True

        return {
            "message": "Role marked done.",
            "role_status": RS_DONE,
            "ticket_moved": ticket_moved,
        }


# ── Vendor Notifications ──────────────────────────────────────────────────────

async def list_vendor_notifications(
    conn: asyncpg.Connection,
    vendor_id: int,
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT notification_id, complaint_id, notification_type::text AS notification_type,
               title, message, created_at, read_at
        FROM notification
        WHERE user_id = $1
        ORDER BY created_at DESC
        LIMIT 50
        """,
        vendor_id,
    )
    return [dict(r) for r in rows]


async def mark_vendor_notification_read(
    conn: asyncpg.Connection,
    vendor_id: int,
    notification_id: int,
) -> dict[str, Any]:
    row = await conn.fetchrow(
        """
        UPDATE notification
        SET read_at = COALESCE(read_at, NOW())
        WHERE notification_id = $1 AND user_id = $2
        RETURNING notification_id, read_at
        """,
        notification_id,
        vendor_id,
    )
    if not row:
        raise not_found_exception("Notification not found.")
    return dict(row)
