from __future__ import annotations

from typing import Any, Optional

import asyncpg

from app.core.exceptions import (
    StructuredHTTPException,
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)
from app.data_access.complaints.zm_queries import (
    _get_zm_scoped_complaint,
    get_complaint_by_id,
)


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


async def _lock_zm_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    zone_id: int,
    columns: str,
) -> asyncpg.Record:
    row = await conn.fetchrow(
        f"SELECT {columns} FROM complaint WHERE complaint_id = $1 AND handler = 'ZM' FOR UPDATE",
        complaint_id,
    )
    if not row or row["zone_id"] != zone_id:
        raise not_found_exception("Complaint not found in your zone.")
    if row["version"] != current_version:
        raise conflict_exception("Complaint was modified concurrently. Please refresh.")
    return row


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


async def zm_take_over(
    conn: asyncpg.Connection,
    complaint_id: int,
    current_version: int,
    user_id: int,
    zone_id: int,
) -> dict[str, Any]:
    async with conn.transaction():
        row = await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, handler, status, phase, zone_id",
        )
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
        await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, confirmed_by, zone_id",
        )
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
        row = await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, send_back_count, zone_id",
        )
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


async def _resolve_and_validate_zm_roles(
    conn: asyncpg.Connection,
    complaint_id: int,
    roles_input: list[dict[str, Any]],
) -> list[dict[str, Any]]:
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
    return resolved_roles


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

        # Validate trade eligibility and active status before version/capacity checks so invalid vendors return 422 even on stale versions.
        resolved_roles = await _resolve_and_validate_zm_roles(conn, complaint_id, roles_input)

        if row["version"] != current_version:
            raise StructuredHTTPException(
                409, "version_conflict", "Complaint was modified concurrently. Please refresh."
            )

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
        row = await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, status, phase, zone_id",
        )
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
        row = await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, reopen_count, phase, zone_id",
        )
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
        await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, status, resolution, zone_id",
        )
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
        row = await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, handler, zone_id",
        )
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
        await _lock_zm_complaint(
            conn,
            complaint_id,
            current_version,
            zone_id,
            "version, zone_id",
        )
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
