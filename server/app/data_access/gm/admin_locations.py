from __future__ import annotations

from typing import Any, Optional

import asyncpg
from fastapi import HTTPException

from app.core.exceptions import (
    bad_request_exception,
    conflict_exception,
    not_found_exception,
)
from app.data_access.gm.admin_users import _set_zone_manager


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
