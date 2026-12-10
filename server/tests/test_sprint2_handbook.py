"""Sprint 2 Handbook — 17-case automated verification suite (TC-E1-01 to TC-E5-03).

Runs directly against the live PostgreSQL (Neon) database configured in `.env`.
All database-mutating test cases execute inside outer transactions/savepoints that
roll back on completion so existing database rows remain unmodified.

Usage:
    python server/tests/test_sprint2_handbook.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable
from unittest.mock import patch

import asyncpg
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app.data_access.session as session_mod
from app.api.schemas.complaints import SendBackRequest
from app.auth.jwt import create_access_token
from app.data_access.complaints import (
    _compute_queue_score,
    coordinator_confirm_and_route,
    get_zm_queue,
    resident_reject_fix,
    zm_assign_vendors,
    zm_send_back,
)
from app.data_access.session import close_db, get_conn, init_db
from app.main import app


@dataclass
class CaseResult:
    test_id: str
    passed: bool
    detail: str


async def _load_fixtures(pool: asyncpg.Pool) -> dict[str, Any]:
    """Fetch existing reference records from Neon DB needed across test cases."""
    async with pool.acquire() as conn:
        resident = await conn.fetchrow(
            """
            SELECT u.user_id, r.flat_id, f.tower_id, t.zone_id
            FROM "user" u
            JOIN resident r ON r.resident_id = u.user_id
            JOIN flat f ON f.flat_id = r.flat_id
            JOIN tower t ON t.tower_id = f.tower_id
            LIMIT 1
            """
        )
        coordinator = await conn.fetchrow(
            """
            SELECT u.user_id
            FROM "user" u
            JOIN role r ON r.role_id = u.role_id
            WHERE r.name = 'Coordinator'
            LIMIT 1
            """
        )
        zm = await conn.fetchrow(
            """
            SELECT u.user_id, z.zone_id, u.email
            FROM "user" u
            JOIN zone z ON z.zm_user_id = u.user_id
            LIMIT 1
            """
        )
        vendor = await conn.fetchrow(
            """
            SELECT v.vendor_id, vt.trade_id
            FROM vendor v
            JOIN vendor_trade vt ON vt.vendor_id = v.vendor_id
            WHERE v.is_active = TRUE AND v.current_load < v.capacity
            LIMIT 1
            """
        )
        category = await conn.fetchrow(
            """
            SELECT category_id, response_sla_h
            FROM complaint_category
            WHERE is_active = TRUE AND is_sensitive = FALSE
            LIMIT 1
            """
        )
        crit_cat = await conn.fetchrow(
            "SELECT category_id FROM complaint_category WHERE severity = 'Critical' AND is_sensitive = FALSE LIMIT 1"
        )
        low_cat = await conn.fetchrow(
            "SELECT category_id FROM complaint_category WHERE severity = 'Low' LIMIT 1"
        )
        coord_ticket = await conn.fetchrow(
            "SELECT complaint_id, zone_id, version FROM complaint WHERE handler = 'Coordinator' AND status = 'Reported' LIMIT 1"
        )

    assert resident and coordinator and zm and vendor and category and crit_cat and low_cat and coord_ticket, (
        "Required seed records missing in database; run seed scripts first."
    )

    return {
        "resident": dict(resident),
        "coordinator": dict(coordinator),
        "zm": dict(zm),
        "vendor": dict(vendor),
        "category": dict(category),
        "crit_cat_id": crit_cat["category_id"],
        "low_cat_id": low_cat["category_id"],
        "coord_ticket": dict(coord_ticket),
        "res_token": create_access_token({"sub": str(resident["user_id"]), "role": "Resident"}),
        "coord_token": create_access_token({"sub": str(coordinator["user_id"]), "role": "Coordinator"}),
        "zm_token": create_access_token({"sub": str(zm["user_id"]), "role": "ZM"}),
    }


async def _insert_zm_triage_ticket(
    conn: asyncpg.Connection,
    fx: dict[str, Any],
    *,
    title: str = "ZM Triage Test",
) -> int:
    """Insert a temporary Reported/Triage/ZM complaint inside the active rollback tx."""
    now = datetime.now(timezone.utc)
    return await conn.fetchval(
        """
        INSERT INTO complaint (
            raised_by, title, description, flat_id, zone_id, category_id,
            priority, status, phase, handler, response_due_at, version
        )
        VALUES ($1, $2, 'Automated Sprint 2 test ticket', $3, $4, $5, 'High', 'Reported', 'Triage', 'ZM', $6, 1)
        RETURNING complaint_id
        """,
        fx["resident"]["user_id"],
        title,
        fx["resident"]["flat_id"],
        fx["zm"]["zone_id"],
        fx["category"]["category_id"],
        now + timedelta(hours=4),
    )


async def _run_case(
    test_id: str,
    fn: Callable[[], Awaitable[str]],
) -> CaseResult:
    """Execute one test case and capture pass/fail status with exact output."""
    try:
        detail = await fn()
        print(f"[PASS] {test_id}: {detail}")
        return CaseResult(test_id, True, detail)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        print(f"[FAIL] {test_id}: {detail}")
        return CaseResult(test_id, False, detail)


async def _run_in_rollback(
    pool: asyncpg.Pool,
    fn: Callable[[asyncpg.Connection], Awaitable[str]],
) -> str:
    """Acquire a DB connection, open an outer transaction, run fn, and always roll back."""
    async with pool.acquire() as conn:
        tx = conn.transaction()
        await tx.start()
        try:
            return await fn(conn)
        finally:
            app.dependency_overrides.clear()
            await tx.rollback()


async def run_all_tests() -> int:
    """Run all 17 Sprint 2 handbook test cases and return process exit code."""
    await init_db()
    pool = session_mod._pool
    assert pool is not None

    try:
        fx = await _load_fixtures(pool)
        results: list[CaseResult] = []

        # ── E1: Triage & Queue Scoring ────────────────────────────────────────
        async def tc_e1_01() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                now = datetime.now(timezone.utc)
                c_crit = await conn.fetchval(
                    """
                    INSERT INTO complaint (
                        raised_by, title, description, flat_id, zone_id, category_id,
                        priority, status, phase, handler, submitted_at, response_due_at
                    )
                    VALUES ($1, 'Test Crit', 'Fresh critical issue', $2, $3, $4, 'Critical', 'Reported', 'Triage', 'ZM', $5, $6)
                    RETURNING complaint_id
                    """,
                    fx["resident"]["user_id"],
                    fx["resident"]["flat_id"],
                    fx["zm"]["zone_id"],
                    fx["crit_cat_id"],
                    now - timedelta(hours=1),
                    now + timedelta(hours=3),
                )
                c_low = await conn.fetchval(
                    """
                    INSERT INTO complaint (
                        raised_by, title, description, flat_id, zone_id, category_id,
                        priority, status, phase, handler, submitted_at, response_due_at
                    )
                    VALUES ($1, 'Test Breached Low', 'Overdue low issue', $2, $3, $4, 'Low', 'Reported', 'Triage', 'ZM', $5, $6)
                    RETURNING complaint_id
                    """,
                    fx["resident"]["user_id"],
                    fx["resident"]["flat_id"],
                    fx["zm"]["zone_id"],
                    fx["low_cat_id"],
                    now - timedelta(hours=60),
                    now - timedelta(hours=12),
                )
                queue = await get_zm_queue(conn, zone_id=fx["zm"]["zone_id"], limit=100)
                picked = [(x["complaint_id"], x["title"], x["queue_score"]) for x in queue if x["complaint_id"] in (c_crit, c_low)]
                assert len(picked) == 2 and picked[0][0] == c_low and picked[1][0] == c_crit, f"Unexpected order: {picked}"
                assert picked[0][2] > picked[1][2], f"Expected breached score > fresh score: {picked}"
                return f"ordered={picked}"

            return await _run_in_rollback(pool, body)

        async def tc_e1_02() -> str:
            naive = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=2)
            s_zero = _compute_queue_score(naive, 0, None, "Medium")
            s_none = _compute_queue_score(naive, None, None, "Medium")
            assert s_zero == s_none and s_zero > 0
            return f"zero_sla={s_zero}, none_sla={s_none}"

        async def tc_e1_03() -> str:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/complaints",
                    json={
                        "category_id": fx["category"]["category_id"],
                        "description": "Valid test description",
                        "location_type": "COMMON_AREA",
                        "common_area_id": 999999,
                    },
                    headers={"Authorization": f"Bearer {fx['res_token']}"},
                )
                assert resp.status_code == 404, f"Expected 404, got {resp.status_code}: {resp.text}"
                return f"{resp.status_code} {resp.json()}"

        async def tc_e1_04() -> str:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Warm up pool connections before timing concurrent requests.
                await client.get("/api/v1/complaints/queue?limit=50", headers={"Authorization": f"Bearer {fx['zm_token']}"})
                latencies: list[float] = []

                async def hit() -> int:
                    t0 = time.perf_counter()
                    r = await client.get(
                        "/api/v1/complaints/queue?limit=50",
                        headers={"Authorization": f"Bearer {fx['zm_token']}"},
                    )
                    latencies.append((time.perf_counter() - t0) * 1000.0)
                    return r.status_code

                codes = await asyncio.gather(*[hit() for _ in range(25)])
                latencies.sort()
                p95 = latencies[int(0.95 * len(latencies)) - 1]
                assert set(codes) == {200}, f"Non-200 responses: {set(codes)}"
                assert p95 < 300.0, f"p95={p95:.1f}ms exceeded 300ms SLA (max={max(latencies):.1f}ms)"
                return f"codes={set(codes)}, p95={p95:.1f}ms, max={max(latencies):.1f}ms"

        # ── E2: Record, Audit & Transactions ──────────────────────────────────
        async def tc_e2_01() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                cid = fx["coord_ticket"]["complaint_id"]
                await coordinator_confirm_and_route(
                    conn,
                    cid,
                    {"user_id": fx["coordinator"]["user_id"], "role_id": 2},
                    zone_id=1,
                    note="Sprint 2 automated tx test",
                )
                row_after = await conn.fetchrow(
                    "SELECT handler::text, zone_id, phase::text, confirmed_by FROM complaint WHERE complaint_id = $1",
                    cid,
                )
                hist = await conn.fetchrow(
                    "SELECT event_type::text, from_value, to_value FROM status_history WHERE complaint_id = $1 ORDER BY history_id DESC LIMIT 1",
                    cid,
                )
                assert row_after["handler"] == "ZM" and row_after["zone_id"] == 1 and row_after["phase"] == "Triage"
                assert hist["event_type"] == "HANDLER_CHANGE" and hist["to_value"] == "ZM"
                return f"complaint={dict(row_after)}, history={dict(hist)}"

            return await _run_in_rollback(pool, body)

        async def tc_e2_02() -> str:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                r_422 = await client.post(
                    "/api/v1/complaints",
                    json={"category_id": fx["category"]["category_id"], "description": "bad"},
                    headers={"Authorization": f"Bearer {fx['res_token']}"},
                )
                assert r_422.status_code == 422, f"Expected 422, got {r_422.status_code}"

            sb_err = None
            try:
                SendBackRequest(version=1, reason_code="BadCode", reason="test")
            except ValidationError as exc:
                sb_err = exc.errors()[0]["msg"]
            assert sb_err is not None
            return f"API 422 ({r_422.json()['detail'][0]['msg']}) | Model ValidationError ({sb_err})"

        async def tc_e2_03() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                before_cnt = await conn.fetchval("SELECT count(*) FROM complaint")
                caught: str | None = None
                try:
                    async with conn.transaction():
                        await conn.execute(
                            """
                            INSERT INTO complaint (
                                raised_by, title, description, flat_id, common_area_id,
                                zone_id, category_id, status, phase, handler, response_due_at
                            )
                            VALUES ($1, 'XOR Test', 'Invalid dual location', $2, 1, 1, $3, 'Reported', 'Triage', 'Coordinator', NOW() + INTERVAL '4 hours')
                            """,
                            fx["resident"]["user_id"],
                            fx["resident"]["flat_id"],
                            fx["category"]["category_id"],
                        )
                except asyncpg.CheckViolationError as exc:
                    caught = exc.constraint_name
                after_cnt = await conn.fetchval("SELECT count(*) FROM complaint")
                assert caught == "i7_location_xor" and before_cnt == after_cnt, (
                    f"caught={caught}, before={before_cnt}, after={after_cnt}"
                )
                return f"CheckViolationError({caught}), count_unchanged={before_cnt == after_cnt}"

            return await _run_in_rollback(pool, body)

        # ── E3: Resource Guard & Concurrency ──────────────────────────────────
        async def tc_e3_01() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                cid = await _insert_zm_triage_ticket(conn, fx, title="Assign Vendor Test")
                out = await zm_assign_vendors(
                    conn,
                    cid,
                    1,
                    "High",
                    [{"trade_id": fx["vendor"]["trade_id"], "vendor_id": fx["vendor"]["vendor_id"]}],
                    fx["zm"]["user_id"],
                    fx["zm"]["zone_id"],
                )
                assert out["version"] == 2
                return f"assigned complaint #{cid}, version={out['version']}"

            return await _run_in_rollback(pool, body)

        async def tc_e3_02() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                cid = await _insert_zm_triage_ticket(conn, fx, title="Inactive Vendor Test")
                inact_vid = await conn.fetchval(
                    """
                    INSERT INTO "user" (role_id, full_name, email, phone, password_hash)
                    VALUES (4, 'Inactive V', 'inact_v_suite@society.com', '9999999999', 'x')
                    RETURNING user_id
                    """
                )
                await conn.execute(
                    "INSERT INTO vendor (vendor_id, company_name, capacity, is_active) VALUES ($1, 'Dead Co', 3, FALSE)",
                    inact_vid,
                )
                try:
                    await zm_assign_vendors(
                        conn,
                        cid,
                        1,
                        "High",
                        [{"trade_id": fx["vendor"]["trade_id"], "vendor_id": inact_vid}],
                        fx["zm"]["user_id"],
                        fx["zm"]["zone_id"],
                    )
                except HTTPException as exc:
                    assert exc.status_code == 422, f"Expected 422, got {exc.status_code}: {exc.detail}"
                    return f"rejected with {exc.status_code}: {exc.detail}"
                raise AssertionError("Inactive vendor assignment unexpectedly succeeded")

            return await _run_in_rollback(pool, body)

        async def tc_e3_03() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                cid = await _insert_zm_triage_ticket(conn, fx, title="Stale Version Test")
                try:
                    await zm_assign_vendors(
                        conn,
                        cid,
                        999,  # stale version (row is at version 1)
                        "High",
                        [{"trade_id": fx["vendor"]["trade_id"], "vendor_id": fx["vendor"]["vendor_id"]}],
                        fx["zm"]["user_id"],
                        fx["zm"]["zone_id"],
                    )
                except HTTPException as exc:
                    assert exc.status_code == 409, f"Expected 409, got {exc.status_code}"
                    return f"returned {exc.status_code}: {exc.detail}"
                raise AssertionError("Stale version update unexpectedly succeeded")

            return await _run_in_rollback(pool, body)

        async def tc_e3_04() -> str:
            attempts = 0
            saved_pool = session_mod._pool

            async def fake_pool(*_args: Any, **_kwargs: Any) -> None:
                nonlocal attempts
                attempts += 1
                raise OSError(11001, "Simulated transient failure")

            async def fast_sleep(_sec: float) -> None:
                return None

            session_mod._pool = None
            try:
                with (
                    patch.object(session_mod.asyncpg, "create_pool", side_effect=fake_pool),
                    patch.object(session_mod.asyncio, "sleep", side_effect=fast_sleep),
                ):
                    try:
                        await session_mod.init_db()
                    except OSError as exc:
                        assert attempts == 6, f"Expected 6 attempts, got {attempts}"
                        return f"attempts={attempts}, raised={exc}"
                raise AssertionError("init_db did not raise after simulated failures")
            finally:
                session_mod._pool = saved_pool

        # ── E4: Web Interface, Auth & RBAC ────────────────────────────────────
        async def tc_e4_01() -> str:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {fx['zm_token']}"})
                assert resp.status_code == 200
                body = resp.json()
                assert body["role"] == "ZM" and body["zone_id"] == fx["zm"]["zone_id"]
                return f"200 {body}"

        async def tc_e4_02() -> str:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                r_no = await client.get("/api/v1/complaints/queue")
                r_res = await client.get(
                    "/api/v1/complaints/dashboard",
                    headers={"Authorization": f"Bearer {fx['res_token']}"},
                )
                r_coord = await client.post(
                    "/api/v1/complaints",
                    json={"category_id": fx["category"]["category_id"], "description": "Valid complaint text"},
                    headers={"Authorization": f"Bearer {fx['coord_token']}"},
                )
                assert r_no.status_code == 401 and r_res.status_code == 403 and r_coord.status_code == 403
                return f"no_token={r_no.status_code}, res_dash={r_res.status_code}, coord_post={r_coord.status_code}"

        async def tc_e4_03() -> str:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                r_unk = await client.post(
                    "/api/v1/auth/login",
                    json={"email": "nonexistent_999@society.com", "password": "Password123!"},
                )
                r_bad = await client.post(
                    "/api/v1/auth/login",
                    json={"email": fx["zm"]["email"], "password": "WrongPassword!"},
                )

            async def inactive_login(conn: asyncpg.Connection) -> str:
                await conn.execute('UPDATE "user" SET is_active = FALSE WHERE user_id = $1', fx["zm"]["user_id"])

                async def override_conn():
                    yield conn

                app.dependency_overrides[get_conn] = override_conn
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    r_inact = await client.post(
                        "/api/v1/auth/login",
                        json={"email": fx["zm"]["email"], "password": "Password123!"},
                    )
                assert r_unk.status_code == 401 and r_bad.status_code == 401 and r_inact.status_code == 401
                assert r_unk.json() == r_bad.json() == r_inact.json()
                return f"identical 401 responses: {r_inact.json()}"

            return await _run_in_rollback(pool, inactive_login)

        # ── E5: State Machine & Rule Enforcement ──────────────────────────────
        async def tc_e5_01() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                cid = await _insert_zm_triage_ticket(conn, fx, title="Send Back Test")
                res = await zm_send_back(
                    conn,
                    cid,
                    1,
                    "Wrong zone",
                    "Test send back",
                    fx["zm"]["user_id"],
                    fx["zm"]["zone_id"],
                )
                assert res["handler"] == "Coordinator" and res["send_back_count"] == 1 and res["confirmed_at"] is None
                return f"handler={res['handler']}, send_back_count={res['send_back_count']}, confirmed_at={res['confirmed_at']}"

            return await _run_in_rollback(pool, body)

        async def tc_e5_02() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                now = datetime.now(timezone.utc)
                rej_cid = await conn.fetchval(
                    """
                    INSERT INTO complaint (
                        raised_by, title, description, flat_id, zone_id, category_id,
                        priority, status, phase, handler, reopen_count,
                        resolved_at, confirm_due_at, response_due_at
                    )
                    VALUES ($1, 'Rej Test', 'Test 3rd fix rejection', $2, $3, $4, 'High', 'Under Review', 'Confirming', 'ZM', 2, $5, $6, $5)
                    RETURNING complaint_id
                    """,
                    fx["resident"]["user_id"],
                    fx["resident"]["flat_id"],
                    fx["zm"]["zone_id"],
                    fx["category"]["category_id"],
                    now,
                    now + timedelta(hours=48),
                )
                await resident_reject_fix(
                    conn,
                    rej_cid,
                    {"user_id": fx["resident"]["user_id"], "role_id": 1},
                    "Still leaking",
                )
                row = await conn.fetchrow("SELECT status, handler::text, reopen_count FROM complaint WHERE complaint_id = $1", rej_cid)
                assert row["handler"] == "GM" and row["reopen_count"] <= 2
                return f"escalated cleanly: {dict(row)}"

            return await _run_in_rollback(pool, body)

        async def tc_e5_03() -> str:
            async def body(conn: asyncpg.Connection) -> str:
                cid = await _insert_zm_triage_ticket(conn, fx, title="Out of Desk Bypass")
                # Move handler to Coordinator via send-back, then test out-of-desk ZM verify & out-of-phase Resident confirm-fix
                await zm_send_back(conn, cid, 1, "Wrong zone", "Move to Coordinator", fx["zm"]["user_id"], fx["zm"]["zone_id"])

                async def override_conn():
                    yield conn

                app.dependency_overrides[get_conn] = override_conn
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    r_zm = await client.post(
                        f"/api/v1/complaints/{cid}/verify",
                        json={"version": 2},
                        headers={"Authorization": f"Bearer {fx['zm_token']}"},
                    )
                    r_res = await client.post(
                        f"/api/v1/complaints/{cid}/confirm-fix",
                        json={"note": "skip"},
                        headers={"Authorization": f"Bearer {fx['res_token']}"},
                    )
                assert r_zm.status_code == 404 and r_res.status_code == 400
                return f"zm_verify={r_zm.status_code} ({r_zm.json()['detail']}), res_confirm={r_res.status_code} ({r_res.json()['detail']})"

            return await _run_in_rollback(pool, body)

        cases: list[tuple[str, Callable[[], Awaitable[str]]]] = [
            ("TC-E1-01", tc_e1_01),
            ("TC-E1-02", tc_e1_02),
            ("TC-E1-03", tc_e1_03),
            ("TC-E1-04", tc_e1_04),
            ("TC-E2-01", tc_e2_01),
            ("TC-E2-02", tc_e2_02),
            ("TC-E2-03", tc_e2_03),
            ("TC-E3-01", tc_e3_01),
            ("TC-E3-02", tc_e3_02),
            ("TC-E3-03", tc_e3_03),
            ("TC-E3-04", tc_e3_04),
            ("TC-E4-01", tc_e4_01),
            ("TC-E4-02", tc_e4_02),
            ("TC-E4-03", tc_e4_03),
            ("TC-E5-01", tc_e5_01),
            ("TC-E5-02", tc_e5_02),
            ("TC-E5-03", tc_e5_03),
        ]

        for test_id, fn in cases:
            results.append(await _run_case(test_id, fn))

        passed_cnt = sum(1 for r in results if r.passed)
        failed_cnt = len(results) - passed_cnt
        print(f"\nSummary: {passed_cnt}/{len(results)} passed, {failed_cnt} failed")
        return 0 if failed_cnt == 0 else 1
    finally:
        app.dependency_overrides.clear()
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_all_tests()))
