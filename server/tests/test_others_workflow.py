"""Verification suite for the 'Others' complaint workflow & resident score hiding.

Runs against the configured PostgreSQL database inside a rolled-back outer
transaction so no persistent rows are modified.

Usage:
    python server/tests/test_others_workflow.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

from httpx import ASGITransport, AsyncClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import app.data_access.session as session_mod
from app.auth.jwt import create_access_token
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
                resident = await conn.fetchrow(
                    """
                    SELECT u.user_id, r.flat_id
                    FROM "user" u
                    JOIN resident r ON r.resident_id = u.user_id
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
                other_cat = await conn.fetchrow(
                    "SELECT category_id FROM complaint_category WHERE LOWER(name) IN ('other', 'others') LIMIT 1"
                )
                std_cat = await conn.fetchrow(
                    "SELECT category_id, severity::text, severity_points, default_trade_id FROM complaint_category WHERE is_active = TRUE AND is_sensitive = FALSE AND LOWER(name) NOT IN ('other', 'others') LIMIT 1"
                )
                sens_cat = await conn.fetchrow(
                    "SELECT category_id FROM complaint_category WHERE is_active = TRUE AND is_sensitive = TRUE LIMIT 1"
                )
                trade = await conn.fetchrow("SELECT trade_id FROM trade LIMIT 1")

                assert resident and coordinator and other_cat and std_cat and sens_cat and trade

                res_token = create_access_token({"sub": str(resident["user_id"]), "role": "Resident"})
                coord_token = create_access_token({"sub": str(coordinator["user_id"]), "role": "Coordinator"})

                async def override_conn():
                    yield conn

                app.dependency_overrides[get_conn] = override_conn

                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    # 1. Resident submits an 'Other' complaint (urgent=True) & a standard complaint
                    r_other = await client.post(
                        "/api/v1/complaints",
                        json={
                            "category_id": other_cat["category_id"],
                            "title": "Main gate RFID reader offline",
                            "description": "Boom barrier stays down for resident cars",
                            "location_type": "COMMON_AREA",
                            "common_area_id": 1,
                            "urgent_flag": True,
                        },
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_other.status_code == 201, r_other.text
                    other_cid = r_other.json()["complaint_id"]

                    r_std = await client.post(
                        "/api/v1/complaints",
                        json={
                            "category_id": std_cat["category_id"],
                            "description": "Standard category test issue",
                            "location_type": "FLAT",
                            "urgent_flag": False,
                        },
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_std.status_code == 201, r_std.text
                    std_cid = r_std.json()["complaint_id"]

                    # 2. Verify Resident NEVER sees priority_score anywhere (list or detail)
                    r_res_list = await client.get(
                        "/api/v1/complaints",
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_res_list.status_code == 200
                    res_items: list[dict[str, Any]] = r_res_list.json()
                    assert all(item["priority_score"] is None for item in res_items), (
                        "Resident must not see priority_score in list"
                    )

                    r_res_detail = await client.get(
                        f"/api/v1/complaints/{std_cid}",
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_res_detail.status_code == 200
                    assert r_res_detail.json()["priority_score"] is None

                    r_res_other_detail = await client.get(
                        f"/api/v1/complaints/{other_cid}",
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_res_other_detail.status_code == 200
                    other_detail = r_res_other_detail.json()
                    assert other_detail["priority_score"] is None
                    assert other_detail["needs_priority_review"] is True
                    assert other_detail["resolution_due_at"] is None

                    # 3. Verify unreviewed 'Other' is NOT in Coordinator Triage Queue, and IS in others_pending
                    r_queue = await client.get(
                        "/api/v1/complaints/queue",
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_queue.status_code == 200
                    q_ids = {x["complaint_id"] for x in r_queue.json()}
                    assert other_cid not in q_ids, "Unreviewed Other must not enter scored Triage Queue"
                    assert std_cid in q_ids

                    r_others = await client.get(
                        "/api/v1/complaints?others_pending=true",
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_others.status_code == 200
                    other_items = r_others.json()
                    assert any(x["complaint_id"] == other_cid for x in other_items)

                    # Verify sorted latest submitted first in others_pending
                    sub_times = [x["submitted_at"] for x in other_items]
                    assert sub_times == sorted(sub_times, reverse=True), "Others queue must be latest submitted first"

                    # 4. Guard: Coordinator cannot confirm/route unreviewed 'Other' complaint
                    r_early_route = await client.post(
                        f"/api/v1/complaints/{other_cid}/confirm",
                        json={},
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_early_route.status_code == 400, r_early_route.text

                    # 5. Coordinator reviews 'Other' complaint: High priority, 12h SLA, trade assigned -> 48 + 15 = 63 pts
                    r_review = await client.post(
                        f"/api/v1/complaints/{other_cid}/review-others",
                        json={
                            "priority": "High",
                            "resolution_sla_h": 12,
                            "trade_id": trade["trade_id"],
                            "note": "Verified gate reader issue",
                        },
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_review.status_code == 200, r_review.text
                    rev_body = r_review.json()
                    assert rev_body["priority"] == "High"
                    assert rev_body["priority_score"] == 63  # 48 (High, 12h SLA) + 15 (urgent)

                    # 6. Now it IS in Coordinator Triage Queue and can be confirmed/routed
                    r_queue_after = await client.get(
                        "/api/v1/complaints/queue",
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_queue_after.status_code == 200
                    assert other_cid in {x["complaint_id"] for x in r_queue_after.json()}

                    r_route = await client.post(
                        f"/api/v1/complaints/{other_cid}/confirm",
                        json={"note": "Routing after review"},
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_route.status_code == 200, r_route.text

                    # 7. Resident still does NOT see priority_score or pts in detail or timeline after Coordinator review!
                    r_res_after = await client.get(
                        f"/api/v1/complaints/{other_cid}",
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_res_after.status_code == 200
                    res_after = r_res_after.json()
                    assert res_after["priority_score"] is None
                    assert res_after["resolution_due_at"] is not None
                    for h in res_after["history"]:
                        assert "pts" not in (h.get("to_value") or "").lower()
                        assert "pts" not in (h.get("reason") or "").lower()

                    # 8. Second 'Other' complaint moved into a sensitive category routes to GM and clears needs_priority_review
                    r_other2 = await client.post(
                        "/api/v1/complaints",
                        json={
                            "category_id": other_cat["category_id"],
                            "title": "Suspicious tailgating incident",
                            "description": "Unauthorized entry reported near Tower B",
                            "location_type": "FLAT",
                            "urgent_flag": False,
                        },
                        headers={"Authorization": f"Bearer {res_token}"},
                    )
                    assert r_other2.status_code == 201
                    other2_cid = r_other2.json()["complaint_id"]

                    r_reclass = await client.patch(
                        f"/api/v1/complaints/{other2_cid}/category",
                        json={"category_id": sens_cat["category_id"]},
                        headers={"Authorization": f"Bearer {coord_token}"},
                    )
                    assert r_reclass.status_code == 200, r_reclass.text

                    row2 = await conn.fetchrow(
                        "SELECT handler::text, needs_priority_review, priority::text, priority_score FROM complaint WHERE complaint_id = $1",
                        other2_cid,
                    )
                    assert row2["handler"] == "GM"
                    assert row2["needs_priority_review"] is False
                    assert row2["priority"] is not None and row2["priority_score"] > 0

                print("ALL OTHERS WORKFLOW & SCORE PRIVACY TESTS PASSED!")
                return 0
            finally:
                app.dependency_overrides.clear()
                await tx.rollback()
    finally:
        await close_db()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_tests()))
