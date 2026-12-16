from __future__ import annotations

from typing import Any, Optional

import asyncpg
from fastapi import HTTPException

from app.auth.passwords import hash_password
from app.core.exceptions import (
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)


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


async def _clear_zm_assignments(conn: asyncpg.Connection, user_id: int) -> None:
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


async def _sync_vendor_trades(
    conn: asyncpg.Connection,
    vendor_id: int,
    trade_ids: list[int] | set[int],
) -> None:
    for tid in set(trade_ids):
        t_ok = await conn.fetchval("SELECT 1 FROM trade WHERE trade_id = $1", tid)
        if not t_ok:
            raise bad_request_exception(f"Trade id={tid} does not exist.")
        await conn.execute(
            "INSERT INTO vendor_trade (vendor_id, trade_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            vendor_id,
            tid,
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
            await _sync_vendor_trades(conn, uid, payload.trade_ids or [])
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
        await _sync_vendor_trades(conn, uid, payload.trade_ids)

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
            await _sync_vendor_trades(conn, vendor_id, payload.trade_ids)

        if payload.is_active is not None:
            if payload.is_active is False:
                await _ensure_vendor_can_deactivate(conn, vendor_id)
            await conn.execute("UPDATE vendor SET is_active = $1 WHERE vendor_id = $2", payload.is_active, vendor_id)
            await conn.execute('UPDATE "user" SET is_active = $1 WHERE user_id = $2', payload.is_active, vendor_id)
            if not payload.is_active:
                await conn.execute("UPDATE user_session SET is_revoked = TRUE WHERE user_id = $1", vendor_id)

    rows = await admin_list_vendors(conn)
    return next(r for r in rows if r["vendor_id"] == vendor_id)
