"""Automated acceptance test suite for Trade-Filtered Vendor Assignment (Checks 1 to 11).

Runs inside a single rolled-back outer DB transaction against live Neon PostgreSQL
so no persistent seed data is altered.

Usage:
    python server/tests/test_eligible_vendors_assign.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from typing import Any

from httpx import ASGITransport, AsyncClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app.data_access.session as session_mod
from app.auth.jwt import create_access_token
from app.auth.passwords import hash_password
from app.data_access.session import close_db, get_conn, init_db
from app.main import app


async def run_tests() -> int:
    await init_db()
    pool = session_mod._pool
    assert pool is not None

    try:
        async with pool.acquire() as conn:
            tx = conn.transaction()
            await tx.start()
            try:
                async def override_conn():
                    yield conn

                app.dependency_overrides[get_conn] = override_conn

                # Load seeded actors across Zone 1 & Zone 2
                zms = await conn.fetch(
                    """
                    SELECT u.user_id, z.zone_id, z.name
                    FROM zone z
                    JOIN "user" u ON u.user_id = z.zm_user_id
                    ORDER BY z.zone_id ASC
                    """
                )
                assert len(zms) >= 2
                zm_a, zm_b = zms[0], zms[1]

                resident_a = await conn.fetchrow(
                    """
                    SELECT u.user_id, r.flat_id
                    FROM resident r
                    JOIN "user" u ON u.user_id = r.resident_id
                    JOIN flat f ON f.flat_id = r.flat_id
                    JOIN tower tw ON tw.tower_id = f.tower_id
                    WHERE tw.zone_id = $1
                    LIMIT 1
                    """,
                    zm_a["zone_id"],
                )
                if not resident_a:
                    flat_a = await conn.fetchrow(
                        "SELECT f.flat_id FROM flat f JOIN tower tw ON tw.tower_id = f.tower_id WHERE tw.zone_id = $1 LIMIT 1",
                        zm_a["zone_id"],
                    )
                    res_uid = await conn.fetchval(
                        """
                        INSERT INTO "user" (role_id, full_name, email, phone, password_hash, auth_provider)
                        VALUES (1, 'Zone A Res', $1, '+91-9111111111', $2, 'password')
                        RETURNING user_id
                        """,
                        f"zres_{os.getpid()}@society.com",
                        hash_password("Password123!"),
                    )
                    await conn.execute("INSERT INTO resident (resident_id, flat_id) VALUES ($1, $2)", res_uid, flat_a["flat_id"])
                    resident_a = {"user_id": res_uid, "flat_id": flat_a["flat_id"]}

                coord = await conn.fetchrow('SELECT u.user_id FROM "user" u JOIN role r ON r.role_id = u.role_id WHERE r.name = \'Coordinator\' LIMIT 1')
                gm = await conn.fetchrow('SELECT u.user_id FROM "user" u JOIN role r ON r.role_id = u.role_id WHERE r.name = \'GM\' LIMIT 1')

                plumbing_id = await conn.fetchval("SELECT trade_id FROM trade WHERE name = 'Plumbing'")
                electrical_id = await conn.fetchval("SELECT trade_id FROM trade WHERE name = 'Electrical'")
                painting_id = await conn.fetchval("SELECT trade_id FROM trade WHERE name = 'Painting'")
                plumb_cat_id = await conn.fetchval(
                    "SELECT category_id FROM complaint_category WHERE default_trade_id = $1 LIMIT 1",
                    plumbing_id,
                )
                sens_cat_id = await conn.fetchval(
                    "SELECT category_id FROM complaint_category WHERE default_trade_id IS NULL AND is_sensitive = TRUE LIMIT 1"
                )
                assert plumbing_id and electrical_id and painting_id and plumb_cat_id and sens_cat_id

                # Isolated trade with ZERO active vendors for Check 8
                empty_trade_id = await conn.fetchval("INSERT INTO trade (name) VALUES ('ZeroVendorTestTrade') RETURNING trade_id")
                empty_trade_cat_id = await conn.fetchval(
                    """
                    INSERT INTO complaint_category (name, severity, level, severity_points, response_sla_h, resolution_sla_h, default_trade_id)
                    VALUES ('Empty Trade Cat', 'Medium', 2, 24, 6, 48, $1)
                    RETURNING category_id
                    """,
                    empty_trade_id,
                )

                pw_h = hash_password("Password123!")

                async def mk_vendor(tag: str, company: str, trades_ids: list[int], active_load: int = 0, max_jobs: int = 5, is_active: bool = True) -> int:
                    uid = await conn.fetchval(
                        """
                        INSERT INTO "user" (role_id, full_name, email, phone, password_hash, auth_provider, is_active)
                        VALUES (4, $1, $2, '+91-9000112233', $3, 'password', $4)
                        RETURNING user_id
                        """,
                        company,
                        f"v_{tag}_{os.getpid()}@society.com",
                        pw_h,
                        is_active,
                    )
                    await conn.execute(
                        "INSERT INTO vendor (vendor_id, company_name, capacity, current_load, max_concurrent_jobs, active_load, is_active) VALUES ($1, $2, $3, 0, $3, $4, $5)",
                        uid, company, max_jobs, active_load, is_active,
                    )
                    for tid in trades_ids:
                        await conn.execute("INSERT INTO vendor_trade (vendor_id, trade_id) VALUES ($1, $2)", uid, tid)
                    return int(uid)

                v_plumb_only = await mk_vendor("pl1", "Alpha Plumbers Only", [plumbing_id], active_load=1, max_jobs=5)
                v_elec_only = await mk_vendor("el1", "Sparky Electricians Only", [electrical_id], active_load=0, max_jobs=5)
                v_dual_pp = await mk_vendor("du1", "Dual Plumbing & Painting Co", [plumbing_id, painting_id], active_load=2, max_jobs=5)
                v_inactive = await mk_vendor("in1", "Ghost Inactive Plumbers", [plumbing_id], active_load=0, max_jobs=5, is_active=False)
                v_full = await mk_vendor("fu1", "Full Booked Plumbers", [plumbing_id], active_load=5, max_jobs=5)
                v_load4 = await mk_vendor("l4", "Busy Plumbers L4", [plumbing_id], active_load=4, max_jobs=5)

                zm_a_tok = create_access_token({"sub": str(zm_a["user_id"]), "role": "ZM"})
                zm_b_tok = create_access_token({"sub": str(zm_b["user_id"]), "role": "ZM"})
                coord_tok = create_access_token({"sub": str(coord["user_id"]), "role": "Coordinator"})
                gm_tok = create_access_token({"sub": str(gm["user_id"]), "role": "GM"})
                res_tok = create_access_token({"sub": str(resident_a["user_id"]), "role": "Resident"})

                # Plumbing ticket in Zone A (with NO initial ticket_role row yet to verify Check/Req 1!)
                cid_plumb = await conn.fetchval(
                    """
                    INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, response_due_at, version)
                    VALUES ($1, 'Pipe Burst Test', 'Kitchen pipe burst', $2, $3, $4, 'High', 'Reported', 'Triage', 'ZM', NOW() + INTERVAL '4 hours', 1)
                    RETURNING complaint_id
                    """,
                    resident_a["user_id"], resident_a["flat_id"], zm_a["zone_id"], plumb_cat_id,
                )

                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

                    # ── Check 9: Zone B ZM -> 404; other roles -> 403 ───────────
                    assert (await client.get(f"/api/v1/complaints/{cid_plumb}/eligible-vendors", headers={"Authorization": f"Bearer {zm_b_tok}"})).status_code == 404
                    assert (await client.post(f"/api/v1/complaints/{cid_plumb}/roles", json={"trade_id": painting_id}, headers={"Authorization": f"Bearer {zm_b_tok}"})).status_code == 404
                    for tok, lbl in [(coord_tok, "Coord"), (res_tok, "Resident"), (gm_tok, "GM")]:
                        r_403 = await client.get(f"/api/v1/complaints/{cid_plumb}/eligible-vendors", headers={"Authorization": f"Bearer {tok}"})
                        assert r_403.status_code == 403, f"{lbl} got {r_403.status_code}"
                        assert (await client.post(f"/api/v1/complaints/{cid_plumb}/roles", json={"trade_id": painting_id}, headers={"Authorization": f"Bearer {tok}"})).status_code == 403

                    # ── Checks 1, 2, 4, 5, 10: Eligible vendors content & ordering ──
                    r_el = await client.get(f"/api/v1/complaints/{cid_plumb}/eligible-vendors", headers={"Authorization": f"Bearer {zm_a_tok}"})
                    assert r_el.status_code == 200, r_el.text
                    body = r_el.json()
                    assert len(body["roles"]) == 1
                    plumb_role = body["roles"][0]
                    assert plumb_role["trade_id"] == plumbing_id
                    vendor_ids = [v["vendor_id"] for v in plumb_role["vendors"]]

                    # Check 1: Electrical-only absent; Plumbing present
                    assert v_plumb_only in vendor_ids
                    assert v_elec_only not in vendor_ids
                    # Check 2: Multi-trade Plumbing+Painting present on Plumbing
                    assert v_dual_pp in vendor_ids
                    # Check 4: Inactive vendor absent
                    assert v_inactive not in vendor_ids
                    # Check 5: Full vendor present and flagged is_full=True
                    full_obj = next(v for v in plumb_role["vendors"] if v["vendor_id"] == v_full)
                    assert full_obj["is_full"] is True and full_obj["free_slots"] == 0
                    # Check 10: Ordering among load 1 (4 free), load 2 (3 free), load 4 (1 free)
                    pos_1 = vendor_ids.index(v_plumb_only)
                    pos_2 = vendor_ids.index(v_dual_pp)
                    pos_4 = vendor_ids.index(v_load4)
                    pos_f = vendor_ids.index(v_full)
                    assert pos_1 < pos_2 < pos_4 < pos_f, f"Bad order: loads 1,2,4,full indices={(pos_1, pos_2, pos_4, pos_f)}"

                    # ── Check 3: Direct API call assigning electrician -> 422 vendor_not_eligible + saves nothing ──
                    # Even with wrong version 999 -> must fail at Step 1 (422) BEFORE version check (409)!
                    r_wrong_trade = await client.patch(
                        f"/api/v1/complaints/{cid_plumb}/assign",
                        json={"version": 999, "roles": [{"ticket_role_id": plumb_role["ticket_role_id"], "vendor_id": v_elec_only}]},
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_wrong_trade.status_code == 422, r_wrong_trade.text
                    err_j = r_wrong_trade.json()
                    assert err_j["error"]["code"] == 422
                    assert err_j["error"]["reason"] == "vendor_not_eligible"
                    assert "Plumbing" in err_j["error"]["message"]
                    # Verify nothing was saved
                    assert await conn.fetchval("SELECT vendor_id FROM ticket_role WHERE ticket_role_id = $1", plumb_role["ticket_role_id"]) is None
                    assert await conn.fetchval("SELECT version FROM complaint WHERE complaint_id = $1", cid_plumb) == 1

                    # ── Check 4 & 5: Assigning inactive vendor -> 422; assigning full vendor -> 409 vendor_full; stale version -> 409 version_conflict ──
                    r_inact = await client.patch(
                        f"/api/v1/complaints/{cid_plumb}/assign",
                        json={"version": 1, "roles": [{"ticket_role_id": plumb_role["ticket_role_id"], "vendor_id": v_inactive}]},
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_inact.status_code == 422 and r_inact.json()["error"]["reason"] == "vendor_not_eligible"

                    r_stale = await client.patch(
                        f"/api/v1/complaints/{cid_plumb}/assign",
                        json={"version": 999, "roles": [{"ticket_role_id": plumb_role["ticket_role_id"], "vendor_id": v_plumb_only}]},
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_stale.status_code == 409 and r_stale.json()["error"]["reason"] == "version_conflict"

                    r_full = await client.patch(
                        f"/api/v1/complaints/{cid_plumb}/assign",
                        json={"version": 1, "roles": [{"ticket_role_id": plumb_role["ticket_role_id"], "vendor_id": v_full}]},
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_full.status_code == 409 and r_full.json()["error"]["reason"] == "vendor_full"

                    # ── Check 2 & 6: Add second trade (Painting), verify two lists, Dual appears on both, cross-trade rejected, valid assign succeeds & writes history ──
                    r_add_paint = await client.post(
                        f"/api/v1/complaints/{cid_plumb}/roles",
                        json={"trade_id": painting_id},
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_add_paint.status_code == 200, r_add_paint.text

                    r_el2 = await client.get(f"/api/v1/complaints/{cid_plumb}/eligible-vendors", headers={"Authorization": f"Bearer {zm_a_tok}"})
                    assert r_el2.status_code == 200
                    roles2 = r_el2.json()["roles"]
                    assert len(roles2) == 2
                    p_role = next(r for r in roles2 if r["trade_id"] == plumbing_id)
                    paint_role = next(r for r in roles2 if r["trade_id"] == painting_id)
                    assert v_dual_pp in [v["vendor_id"] for v in p_role["vendors"]]
                    assert v_dual_pp in [v["vendor_id"] for v in paint_role["vendors"]]
                    assert v_plumb_only not in [v["vendor_id"] for v in paint_role["vendors"]]

                    # Cross-trade assign fails (Plumbing-only vendor placed on Painting role)
                    r_cross = await client.patch(
                        f"/api/v1/complaints/{cid_plumb}/assign",
                        json={
                            "version": 1,
                            "roles": [
                                {"ticket_role_id": p_role["ticket_role_id"], "vendor_id": v_plumb_only},
                                {"ticket_role_id": paint_role["ticket_role_id"], "vendor_id": v_plumb_only},
                            ],
                        },
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_cross.status_code == 422 and r_cross.json()["error"]["reason"] == "vendor_not_eligible"

                    # Valid 2-role assign (without passing priority, using Req 6 payload shape!)
                    r_ok = await client.patch(
                        f"/api/v1/complaints/{cid_plumb}/assign",
                        json={
                            "version": 1,
                            "roles": [
                                {"ticket_role_id": p_role["ticket_role_id"], "vendor_id": v_plumb_only},
                                {"ticket_role_id": paint_role["ticket_role_id"], "vendor_id": v_dual_pp},
                            ],
                        },
                        headers={"Authorization": f"Bearer {zm_a_tok}"},
                    )
                    assert r_ok.status_code == 200, r_ok.text
                    hist_reason = await conn.fetchval(
                        "SELECT reason FROM status_history WHERE complaint_id = $1 ORDER BY history_id DESC LIMIT 1",
                        cid_plumb,
                    )
                    assert hist_reason and "Plumbing" in hist_reason and "Alpha Plumbers Only" in hist_reason
                    assert "Painting" in hist_reason and "Dual Plumbing & Painting Co" in hist_reason

                    # ── Check 7: Category with no default trade -> handled_by_gm, no picker ──
                    cid_sens = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, response_due_at, version)
                        VALUES ($1, 'Sensitive Issue', 'No default trade', $2, $3, $4, 'Critical', 'Reported', 'Triage', 'ZM', NOW() + INTERVAL '2 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident_a["user_id"], resident_a["flat_id"], zm_a["zone_id"], sens_cat_id,
                    )
                    r_sens = await client.get(f"/api/v1/complaints/{cid_sens}/eligible-vendors", headers={"Authorization": f"Bearer {zm_a_tok}"})
                    assert r_sens.status_code == 200
                    sens_body = r_sens.json()
                    assert sens_body["handled_by_gm"] is True and sens_body["roles"] == []
                    assert sens_body["message"] == "This category is handled by the GM"

                    # ── Check 8: Trade with no active vendor -> empty vendors list ──
                    cid_empty = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, response_due_at, version)
                        VALUES ($1, 'Empty Trade Test', 'Need rare vendor', $2, $3, $4, 'Medium', 'Reported', 'Triage', 'ZM', NOW() + INTERVAL '6 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident_a["user_id"], resident_a["flat_id"], zm_a["zone_id"], empty_trade_cat_id,
                    )
                    r_empty = await client.get(f"/api/v1/complaints/{cid_empty}/eligible-vendors", headers={"Authorization": f"Bearer {zm_a_tok}"})
                    assert r_empty.status_code == 200
                    emp_body = r_empty.json()
                    assert len(emp_body["roles"]) == 1 and emp_body["roles"][0]["vendors"] == []

                    # ── Check 11: < 300ms response with 100 vendors ──────────────
                    perf_trade_id = await conn.fetchval("INSERT INTO trade (name) VALUES ('Perf100Trade') RETURNING trade_id")
                    perf_cat_id = await conn.fetchval(
                        """
                        INSERT INTO complaint_category (name, severity, level, severity_points, response_sla_h, resolution_sla_h, default_trade_id)
                        VALUES ('Perf 100 Cat', 'Medium', 2, 24, 6, 48, $1)
                        RETURNING category_id
                        """,
                        perf_trade_id,
                    )
                    user_rows = await conn.fetch(
                        """
                        INSERT INTO "user" (role_id, full_name, email, phone, password_hash, auth_provider, is_active)
                        SELECT 4, 'PerfVendor ' || g, 'perfv_' || g || '_' || $1 || '@society.com', '+91-9999000' || LPAD(g::text, 3, '0'), $2, 'password', TRUE
                        FROM generate_series(1, 100) AS g
                        RETURNING user_id
                        """,
                        str(os.getpid()),
                        pw_h,
                    )
                    perf_uids = [r["user_id"] for r in user_rows]
                    await conn.execute(
                        """
                        INSERT INTO vendor (vendor_id, company_name, capacity, current_load, max_concurrent_jobs, active_load, is_active)
                        SELECT u, 'PerfCo ' || idx, 5, 0, 5, (idx % 5), TRUE
                        FROM unnest($1::int[]) WITH ORDINALITY AS t(u, idx)
                        """,
                        perf_uids,
                    )
                    await conn.execute(
                        """
                        INSERT INTO vendor_trade (vendor_id, trade_id)
                        SELECT u, $2 FROM unnest($1::int[]) AS u
                        """,
                        perf_uids,
                        perf_trade_id,
                    )
                    cid_perf = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, response_due_at, version)
                        VALUES ($1, 'Perf 100 Ticket', 'Speed benchmark', $2, $3, $4, 'Medium', 'Reported', 'Triage', 'ZM', NOW() + INTERVAL '6 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident_a["user_id"], resident_a["flat_id"], zm_a["zone_id"], perf_cat_id,
                    )
                    # Warm connection first so TLS handshake is excluded
                    await client.get(f"/api/v1/complaints/{cid_perf}/eligible-vendors", headers={"Authorization": f"Bearer {zm_a_tok}"})
                    t0 = time.perf_counter()
                    r_perf = await client.get(f"/api/v1/complaints/{cid_perf}/eligible-vendors", headers={"Authorization": f"Bearer {zm_a_tok}"})
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    assert r_perf.status_code == 200
                    assert len(r_perf.json()["roles"][0]["vendors"]) == 100
                    assert elapsed_ms < 300.0, f"Latency {elapsed_ms:.1f}ms exceeded 300ms target"

                    print(f"[PASS] All 11 Trade-Filtered Assign acceptance checks passed (100-vendor query={elapsed_ms:.1f}ms)")

                return 0
            finally:
                app.dependency_overrides.clear()
                await tx.rollback()
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_tests()))
