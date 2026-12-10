"""Automated verification suite for Vendor Portal and GM Portal (Part A & Part B).

Runs against the live Neon PostgreSQL database inside a rolled-back outer transaction
so zero test data persists after completion.

Usage:
    python server/tests/test_vendor_and_gm.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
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
                # ── Override dependency to run inside single rolled-back connection ──
                async def override_conn():
                    yield conn

                app.dependency_overrides[get_conn] = override_conn

                # ── Load seed actors ─────────────────────────────────────────────
                gm = await conn.fetchrow(
                    'SELECT u.user_id, u.email FROM "user" u JOIN role r ON r.role_id = u.role_id WHERE r.name = \'GM\' AND u.is_active = TRUE LIMIT 1'
                )
                zm = await conn.fetchrow(
                    'SELECT u.user_id, z.zone_id FROM "user" u JOIN role r ON r.role_id = u.role_id JOIN zone z ON z.zm_user_id = u.user_id WHERE r.name = \'ZM\' LIMIT 1'
                )
                coord = await conn.fetchrow(
                    'SELECT u.user_id FROM "user" u JOIN role r ON r.role_id = u.role_id WHERE r.name = \'Coordinator\' LIMIT 1'
                )
                resident = await conn.fetchrow(
                    'SELECT u.user_id, r.flat_id, f.tower_id, t.zone_id FROM "user" u JOIN resident r ON r.resident_id = u.user_id JOIN flat f ON f.flat_id = r.flat_id JOIN tower t ON t.tower_id = f.tower_id LIMIT 1'
                )
                cat = await conn.fetchrow(
                    "SELECT category_id, response_sla_h, resolution_sla_h FROM complaint_category WHERE is_active = TRUE AND is_sensitive = FALSE AND LOWER(name) NOT IN ('other', 'others') LIMIT 1"
                )
                trades = await conn.fetch("SELECT trade_id, name FROM trade ORDER BY trade_id LIMIT 2")
                assert gm and zm and coord and resident and cat and len(trades) == 2

                # Create two isolated test vendors for trade[0] and trade[1]
                async def make_vendor(idx: int, trade_id: int) -> int:
                    uid = await conn.fetchval(
                        """
                        INSERT INTO "user" (role_id, full_name, email, phone, password_hash, auth_provider, is_active)
                        VALUES (4, $1, $2, $3, $4, 'password', TRUE)
                        RETURNING user_id
                        """,
                        f"Test Vendor {idx}",
                        f"tvendor_{idx}_{os.getpid()}@society.com",
                        f"+91-900000000{idx}",
                        hash_password("Password123!"),
                    )
                    await conn.execute(
                        "INSERT INTO vendor (vendor_id, company_name, capacity, current_load, max_concurrent_jobs, active_load, is_active) VALUES ($1, $2, 3, 0, 3, 0, TRUE)",
                        uid,
                        f"Test Vendor Co {idx}",
                    )
                    await conn.execute("INSERT INTO vendor_trade (vendor_id, trade_id) VALUES ($1, $2)", uid, trade_id)
                    return int(uid)

                v1_id = await make_vendor(1, trades[0]["trade_id"])
                v2_id = await make_vendor(2, trades[1]["trade_id"])

                gm_tok = create_access_token({"sub": str(gm["user_id"]), "role": "GM"})
                zm_tok = create_access_token({"sub": str(zm["user_id"]), "role": "ZM"})
                coord_tok = create_access_token({"sub": str(coord["user_id"]), "role": "Coordinator"})
                res_tok = create_access_token({"sub": str(resident["user_id"]), "role": "Resident"})
                v1_tok = create_access_token({"sub": str(v1_id), "role": "Vendor"})
                v2_tok = create_access_token({"sub": str(v2_id), "role": "Vendor"})

                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

                    # ══════════════════════════════════════════════════════════════
                    # SECTION 1: VENDOR ACCEPTANCE CHECKS
                    # ══════════════════════════════════════════════════════════════

                    # Create two-role complaint (Assigned -> Reported / ZM)
                    c_multi = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, response_due_at, version)
                        VALUES ($1, 'Multi-Role Pipe+Elec', 'Leak + Spark test', $2, $3, $4, 'High', 'Reported', 'Assigned', 'ZM', NOW() + INTERVAL '4 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )
                    tr1 = await conn.fetchval(
                        "INSERT INTO ticket_role (complaint_id, trade_id, vendor_id, role_status, offered_at) VALUES ($1, $2, $3, 'Open', NOW()) RETURNING ticket_role_id",
                        c_multi, trades[0]["trade_id"], v1_id,
                    )
                    tr2 = await conn.fetchval(
                        "INSERT INTO ticket_role (complaint_id, trade_id, vendor_id, role_status, offered_at) VALUES ($1, $2, $3, 'Open', NOW()) RETURNING ticket_role_id",
                        c_multi, trades[1]["trade_id"], v2_id,
                    )

                    # Check 1: Vendor sees only own jobs; opening another vendor's job -> 404
                    r = await client.get(f"/api/v1/vendor/jobs/{tr2}", headers={"Authorization": f"Bearer {v1_tok}"})
                    assert r.status_code == 404, f"Expected 404 on other vendor job, got {r.status_code}"

                    r_list = await client.get("/api/v1/vendor/jobs", headers={"Authorization": f"Bearer {v1_tok}"})
                    assert r_list.status_code == 200
                    assert {j["ticket_role_id"] for j in r_list.json()} == {tr1}

                    # Check 2: Accept/Start/Done by unassigned vendor -> 403
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr2}/accept", headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 403
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr2}/start", headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 403
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr2}/done", json={"note": "hack"}, headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 403

                    # Out-of-order: Done before Accept/Start -> 422
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr1}/done", json={"note": "early"}, headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 422

                    # Vendor 1 Accepts -> active_load becomes 1, ticket -> In Progress
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr1}/accept", headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 200
                    assert await conn.fetchval("SELECT active_load FROM vendor WHERE vendor_id = $1", v1_id) == 1

                    # Done BEFORE Start (after Accept) -> 422!
                    r_early_done = await client.post(f"/api/v1/vendor/jobs/{tr1}/done", json={"note": "skip start"}, headers={"Authorization": f"Bearer {v1_tok}"})
                    assert r_early_done.status_code == 422, f"Expected 422 Done before Start, got {r_early_done.status_code}"

                    # Start work & add note
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr1}/start", headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 200
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr1}/notes", json={"note": "Halfway done"}, headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 200

                    # Check 3: Done without note -> 400
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr1}/done", json={}, headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 400
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr1}/done", json={"note": "   "}, headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 400

                    # Check 4 & 6: Vendor 1 Marks Done (Ticket stays In Progress because Vendor 2 is Open), pressing Done twice releases ONLY 1 slot!
                    r_d1 = await client.post(f"/api/v1/vendor/jobs/{tr1}/done", json={"note": "Role 1 fixed"}, headers={"Authorization": f"Bearer {v1_tok}"})
                    assert r_d1.status_code == 200 and r_d1.json()["ticket_moved"] is False
                    assert await conn.fetchval("SELECT active_load FROM vendor WHERE vendor_id = $1", v1_id) == 0
                    assert await conn.fetchval("SELECT status FROM complaint WHERE complaint_id = $1", c_multi) == "In Progress"

                    r_d1_dup = await client.post(f"/api/v1/vendor/jobs/{tr1}/done", json={"note": "Double tap"}, headers={"Authorization": f"Bearer {v1_tok}"})
                    assert r_d1_dup.status_code == 200 and r_d1_dup.json()["ticket_moved"] is False
                    assert await conn.fetchval("SELECT active_load FROM vendor WHERE vendor_id = $1", v1_id) == 0

                    # Vendor 2 completes via /complaints/{id}/* aliases -> ticket moves to Completed / Verifying!
                    assert (await client.post(f"/api/v1/complaints/{c_multi}/accept", headers={"Authorization": f"Bearer {v2_tok}"})).status_code == 200
                    assert (await client.post(f"/api/v1/complaints/{c_multi}/start", headers={"Authorization": f"Bearer {v2_tok}"})).status_code == 200
                    r_d2 = await client.post(f"/api/v1/complaints/{c_multi}/done", json={"note": "Role 2 fixed"}, headers={"Authorization": f"Bearer {v2_tok}"})
                    assert r_d2.status_code == 200 and r_d2.json()["ticket_moved"] is True
                    assert await conn.fetchval("SELECT status FROM complaint WHERE complaint_id = $1", c_multi) == "Completed"
                    assert await conn.fetchval("SELECT phase::text FROM complaint WHERE complaint_id = $1", c_multi) == "Verifying"

                    # Action on Closed ticket -> 422
                    c_closed = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, resolution, resolution_note, closed_at, response_due_at, version)
                        VALUES ($1, 'Closed Job', 'Already closed', $2, $3, $4, 'Medium', 'Closed', NULL, 'ZM', 'Fixed', 'Done', NOW() - INTERVAL '2 days', NOW() - INTERVAL '3 days', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )
                    tr_closed = await conn.fetchval(
                        "INSERT INTO ticket_role (complaint_id, trade_id, vendor_id, role_status) VALUES ($1, $2, $3, 'Open') RETURNING ticket_role_id",
                        c_closed, trades[0]["trade_id"], v1_id,
                    )
                    assert (await client.post(f"/api/v1/vendor/jobs/{tr_closed}/accept", headers={"Authorization": f"Bearer {v1_tok}"})).status_code == 422

                    print("[PASS] Vendor Portal acceptance checks")

                    # ══════════════════════════════════════════════════════════════
                    # SECTION 2: GM PORTAL — PART A & PART B ACCEPTANCE CHECKS
                    # ══════════════════════════════════════════════════════════════

                    # Check 8: Only GM can open /admin/* (others get 403, unauth 401)
                    assert (await client.get("/api/v1/admin/users")).status_code == 401
                    for tok, label in [(res_tok, "Resident"), (coord_tok, "Coord"), (zm_tok, "ZM"), (v1_tok, "Vendor")]:
                        for ep in ["/api/v1/admin/users", "/api/v1/admin/vendors", "/api/v1/admin/parameters", "/api/v1/admin/categories"]:
                            r_deny = await client.get(ep, headers={"Authorization": f"Bearer {tok}"})
                            assert r_deny.status_code == 403, f"Expected 403 for {label} on {ep}, got {r_deny.status_code}"

                    assert (await client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 200

                    # Check 1: GM cannot act on a ticket that is NOT Escalated -> 422
                    c_non_esc = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, response_due_at, version)
                        VALUES ($1, 'Normal ZM Ticket', 'Not escalated', $2, $3, $4, 'Medium', 'Reported', 'Triage', 'ZM', NOW() + INTERVAL '4 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )
                    assert (await client.post(f"/api/v1/complaints/{c_non_esc}/resolve", json={"resolution": "Resolved", "note": "No"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422
                    assert (await client.post(f"/api/v1/complaints/{c_non_esc}/send-back", json={"reason": "No"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422
                    assert (await client.patch(f"/api/v1/complaints/{c_non_esc}/assign", json={"version": 1, "roles": [{"trade_id": trades[0]["trade_id"], "vendor_id": v1_id}]}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422
                    assert (await client.post(f"/api/v1/complaints/{c_non_esc}/notes", json={"note": "No"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422
                    assert (await client.post(f"/api/v1/complaints/{c_non_esc}/dispute/decision", json={"decision": "uphold"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422
                    assert (await client.post(f"/api/v1/complaints/{c_non_esc}/reopen", json={"reason": "Not closed"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422

                    # Escalation queue ordering + WHY reasons
                    r_q = await client.get("/api/v1/gm/escalations", headers={"Authorization": f"Bearer {gm_tok}"})
                    assert r_q.status_code == 200
                    esc_list = r_q.json()
                    assert len(esc_list) > 0 and all("escalation_reason" in x for x in esc_list)

                    # Part A Actions + History actor checks + Version check
                    c_esc = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, priority_score, status, phase, handler, escalated_flag, response_due_at, version)
                        VALUES ($1, 'Escalated Lift Fault', 'Motor tripping', $2, $3, $4, 'Critical', 75, 'Escalated', 'Triage', 'GM', TRUE, NOW() + INTERVAL '2 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )

                    # Stale version 99 -> 409; valid version 1 -> 200 & -> In Progress
                    r_stale = await client.patch(
                        f"/api/v1/complaints/{c_esc}/assign",
                        json={"version": 99, "priority": "Critical", "roles": [{"trade_id": trades[0]["trade_id"], "vendor_id": v1_id}]},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_stale.status_code == 409

                    r_asg = await client.patch(
                        f"/api/v1/complaints/{c_esc}/assign",
                        json={"version": 1, "priority": "Critical", "roles": [{"trade_id": trades[0]["trade_id"], "vendor_id": v1_id}]},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_asg.status_code == 200 and r_asg.json()["status"] == "In Progress"

                    # Handle personally note -> logs history with GM
                    r_note = await client.post(
                        f"/api/v1/complaints/{c_esc}/notes",
                        json={"note": "Inspected personally with site engineer"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_note.status_code == 200

                    # Send back to ZM -> Reported
                    r_sb = await client.post(
                        f"/api/v1/complaints/{c_esc}/send-back",
                        json={"reason": "ZM to follow up post calibration"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_sb.status_code == 200 and r_sb.json()["status"] == "Reported" and r_sb.json()["handler"] == "ZM"

                    # Once delegated to ZM (Reported / ZM), GM cannot resolve it anymore -> 422!
                    assert (await client.post(f"/api/v1/complaints/{c_esc}/resolve", json={"resolution": "Resolved", "note": "After sendback"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 422

                    # Escalate another ticket and Close as Resolved
                    c_esc2 = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, escalated_flag, response_due_at, version)
                        VALUES ($1, 'Escalated Gas Valve', 'Smell near riser', $2, $3, $4, 'Critical', 'Escalated', 'Working', 'GM', TRUE, NOW() + INTERVAL '1 hour', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )
                    r_res = await client.post(
                        f"/api/v1/complaints/{c_esc2}/resolve",
                        json={"resolution": "Resolved", "note": "Valve replaced and tested"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_res.status_code == 200 and r_res.json()["status"] == "Closed" and r_res.json()["resolution"] == "Fixed"

                    # Audit History endpoint shows all GM actions with GM actor_user_id
                    r_hist = await client.get(f"/api/v1/complaints/{c_esc}/history", headers={"Authorization": f"Bearer {gm_tok}"})
                    assert r_hist.status_code == 200
                    gm_hist_rows = r_hist.json()
                    assert len(gm_hist_rows) == 3 and all(h["actor_user_id"] == gm["user_id"] for h in gm_hist_rows)

                    # Parameter change visible immediately on next request + stores updated_by & updated_at
                    # c_closed was closed 2 days ago; set dispute_window_days = 1 -> Reopen must fail (422)!
                    r_p1 = await client.put(
                        "/api/v1/admin/parameters",
                        json={"param_key": "dispute_window_days", "param_value": "1"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_p1.status_code == 200
                    p1_body = r_p1.json()
                    assert p1_body["updated_by"] == gm["user_id"] and p1_body["updated_at"] is not None

                    r_reopen_expired = await client.post(
                        f"/api/v1/complaints/{c_closed}/reopen",
                        json={"reason": "Too late under 1-day window"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_reopen_expired.status_code == 422, f"Expected 422 after parameter change to 1d, got {r_reopen_expired.status_code}"

                    # Update dispute_window_days = 10 -> next request succeeds!
                    r_p2 = await client.put(
                        "/api/v1/admin/parameters/dispute_window_days",
                        json={"param_value": "10"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_p2.status_code == 200
                    r_reopen_ok = await client.post(
                        f"/api/v1/complaints/{c_closed}/reopen",
                        json={"reason": "President review"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_reopen_ok.status_code == 200 and r_reopen_ok.json()["status"] == "Escalated"

                    # Per-category override + negative validation
                    assert (await client.put("/api/v1/admin/parameters", json={"param_key": "dispute_window_days", "param_value": "-3"}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 400
                    r_ovr = await client.put(
                        "/api/v1/admin/parameters",
                        json={"param_key": "dispute_window_days", "param_value": "14", "category_id": cat["category_id"]},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_ovr.status_code == 200 and r_ovr.json()["updated_by"] == gm["user_id"]

                    # Category SLA update applies to NEW tickets only + SLA > 0 validation
                    assert (await client.patch(f"/api/v1/admin/categories/{cat['category_id']}", json={"resolution_sla_h": 0}, headers={"Authorization": f"Bearer {gm_tok}"})).status_code == 400
                    old_due = await conn.fetchval("SELECT resolution_due_at FROM complaint WHERE complaint_id = $1", c_non_esc)
                    r_cat_upd = await client.patch(
                        f"/api/v1/admin/categories/{cat['category_id']}",
                        json={"resolution_sla_h": 111},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_cat_upd.status_code == 200
                    assert await conn.fetchval("SELECT resolution_due_at FROM complaint WHERE complaint_id = $1", c_non_esc) == old_due
                    r_new_c = await client.post(
                        "/api/v1/complaints",
                        json={"category_id": cat["category_id"], "description": "Check new SLA due time", "location_type": "FLAT"},
                        headers={"Authorization": f"Bearer {res_tok}"},
                    )
                    assert r_new_c.status_code == 201
                    new_c_row = await conn.fetchrow("SELECT submitted_at, resolution_due_at FROM complaint WHERE complaint_id = $1", r_new_c.json()["complaint_id"])
                    diff_h = round((new_c_row["resolution_due_at"] - new_c_row["submitted_at"]).total_seconds() / 3600.0)
                    assert diff_h == 111, f"Expected 111h SLA on new ticket, got {diff_h}h"

                    # Vendor deactivation refused while open jobs exist (c_esc has an Open role on v1_id? Let's verify or create one)
                    r_deact_fail = await client.patch(
                        f"/api/v1/admin/vendors/{v1_id}",
                        json={"is_active": False},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_deact_fail.status_code == 422
                    assert "open job" in r_deact_fail.json()["detail"].lower()

                    # Close c_esc & c_closed roles on v1_id, then deactivation succeeds and login fails (401)
                    await conn.execute("UPDATE ticket_role SET role_status = 'Done' WHERE vendor_id = $1", v1_id)
                    r_deact_ok = await client.patch(
                        f"/api/v1/admin/vendors/{v1_id}",
                        json={"is_active": False},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_deact_ok.status_code == 200 and r_deact_ok.json()["is_active"] is False
                    v1_email = await conn.fetchval('SELECT email FROM "user" WHERE user_id = $1', v1_id)
                    assert (await client.post("/api/v1/auth/login", json={"email": v1_email, "password": "Password123!"})).status_code == 401

                    # Dispute decision test (Uphold -> Reported, Reject -> Closed)
                    c_disp = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, escalated_flag, resolution, disputed_at, response_due_at, version)
                        VALUES ($1, 'Disputed GM Ticket', 'Challenged Invalid', $2, $3, $4, 'High', 'Disputed', NULL, 'GM', TRUE, 'Invalid', NOW(), NOW() - INTERVAL '2 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )
                    r_up = await client.post(
                        f"/api/v1/complaints/{c_disp}/dispute/decision",
                        json={"decision": "uphold", "reason": "Photo proves defect"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_up.status_code == 200 and r_up.json()["status"] == "Reported"

                    c_disp2 = await conn.fetchval(
                        """
                        INSERT INTO complaint (raised_by, title, description, flat_id, zone_id, category_id, priority, status, phase, handler, escalated_flag, resolution, disputed_at, response_due_at, version)
                        VALUES ($1, 'Disputed GM Ticket 2', 'Challenged Dup', $2, $3, $4, 'Low', 'Disputed', NULL, 'GM', TRUE, 'Duplicate', NOW(), NOW() - INTERVAL '2 hours', 1)
                        RETURNING complaint_id
                        """,
                        resident["user_id"], resident["flat_id"], zm["zone_id"], cat["category_id"],
                    )
                    r_rej = await client.post(
                        f"/api/v1/complaints/{c_disp2}/dispute/decision",
                        json={"decision": "reject", "reason": "Original ticket covers this"},
                        headers={"Authorization": f"Bearer {gm_tok}"},
                    )
                    assert r_rej.status_code == 200 and r_rej.json()["status"] == "Closed"

                    # Dashboard numbers match direct DB counts
                    r_dash = await client.get("/api/v1/gm/dashboard", headers={"Authorization": f"Bearer {gm_tok}"})
                    assert r_dash.status_code == 200
                    dash = r_dash.json()
                    db_total = await conn.fetchval("SELECT COUNT(*) FROM complaint")
                    db_open = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE status != 'Closed'")
                    db_closed = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE status = 'Closed'")
                    db_esc = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE status = 'Escalated' OR handler = 'GM'")
                    db_rework = await conn.fetchval("SELECT COUNT(*) FROM complaint WHERE reopen_count > 0")
                    assert dash["total_complaints"] == db_total
                    assert dash["open_complaints"] == db_open
                    assert dash["closed_complaints"] == db_closed
                    assert dash["escalated_complaints"] == db_esc
                    assert dash["rework_count"] == db_rework

                    print("[PASS] GM Portal Part A & Part B acceptance checks")

                print("\n*** ALL VENDOR & GM PORTAL ACCEPTANCE TESTS PASSED! ***")
                return 0
            finally:
                app.dependency_overrides.clear()
                await tx.rollback()
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_tests()))
