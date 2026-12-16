from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import asyncpg
from fastapi import HTTPException

from app.core.exceptions import conflict_exception, not_found_exception

GM_ROLE_ID = 5

_PRIORITY_RANK_SQL = """
    CASE COALESCE(c.priority::text, cat.severity::text, 'Low')
        WHEN 'Critical' THEN 4
        WHEN 'High'     THEN 3
        WHEN 'Medium'   THEN 2
        ELSE 1
    END
"""

_SEVERITY_DEFAULTS: dict[str, tuple[int, int]] = {
    "Low": (1, 12),
    "Medium": (2, 24),
    "High": (4, 48),
    "Critical": (5, 60),
}

_POSITIVE_PARAM_KEYS = {
    "aging_max_points",
    "dispute_window_days",
    "escalation_multiplier",
    "otp_expiry_minutes",
    "otp_max_attempts",
    "recurring_limit",
    "recurring_window_days",
    "rework_limit",
    "severity_step",
    "sla_job_minutes",
    "confirm_window_h",
    "dispute_decision_h",
    "clarify_window_h",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_escalated_desk(row: asyncpg.Record | dict[str, Any]) -> bool:
    """E5 rule: GM acts only on tickets on the escalation/GM desk (not Closed)."""
    status = str(row["status"])
    if status == "Closed":
        return False
    return status == "Escalated" or str(row["handler"]) == "GM"


async def _lookup_transition_id(
    conn: asyncpg.Connection,
    from_status: Optional[str],
    to_status: str,
) -> Optional[int]:
    if not from_status:
        return None
    return await conn.fetchval(
        """
        SELECT transition_id
        FROM transition
        WHERE from_status = $1 AND to_status = $2 AND actor_role_id = $3
        LIMIT 1
        """,
        from_status,
        to_status,
        GM_ROLE_ID,
    )


async def _log_gm_history(
    conn: asyncpg.Connection,
    complaint_id: int,
    event_type: str,
    from_value: Optional[str],
    to_value: str,
    gm_user_id: int,
    reason: Optional[str] = None,
    from_status_for_tx: Optional[str] = None,
    to_status_for_tx: Optional[str] = None,
) -> None:
    tx_id = None
    if from_status_for_tx and to_status_for_tx:
        tx_id = await _lookup_transition_id(conn, from_status_for_tx, to_status_for_tx)
    await conn.execute(
        """
        INSERT INTO status_history (
            complaint_id, event_type, from_value, to_value,
            actor_role_id, actor_user_id, transition_id, reason, occurred_at
        )
        VALUES ($1, $2::event_type, $3, $4, $5, $6, $7, $8, NOW())
        """,
        complaint_id,
        event_type,
        from_value,
        to_value,
        GM_ROLE_ID,
        gm_user_id,
        tx_id,
        reason,
    )


def _derive_escalation_reasons(
    row: dict[str, Any],
    history_reasons: list[str],
    reopen_limit: int,
    escalation_mult: float,
) -> list[str]:
    """Derive human-readable escalation reasons from live fields + status_history."""
    reasons: list[str] = []
    joined_hist = " | ".join(r.lower() for r in history_reasons if r)

    if str(row.get("status")) == "Disputed" or row.get("disputed_at") is not None or "disput" in joined_hist:
        reasons.append("disputed flagged ticket")

    if int(row.get("reopen_count") or 0) >= reopen_limit or "reopen limit" in joined_hist or "rework limit" in joined_hist:
        reasons.append("reopen limit reached")

    if int(row.get("send_back_count") or 0) >= 2 or "second send-back" in joined_hist:
        reasons.append("second send-back")

    eff_sev = str(row.get("priority") or row.get("category_severity") or "")
    if bool(row.get("is_sensitive")) or (bool(row.get("recurring_flag")) and eff_sev == "Critical"):
        reasons.append("recurring Critical/sensitive")

    sla_breached_1_5x = "1.5" in joined_hist
    res_sla_h = row.get("resolution_sla_h")
    sub_at = row.get("submitted_at")
    if not sla_breached_1_5x and res_sla_h and sub_at:
        sub_utc = sub_at if sub_at.tzinfo else sub_at.replace(tzinfo=timezone.utc)
        elapsed_h = (_now() - sub_utc).total_seconds() / 3600.0
        if elapsed_h >= escalation_mult * float(res_sla_h):
            sla_breached_1_5x = True
    if sla_breached_1_5x:
        reasons.append("1.5x SLA")

    if not reasons or "manual" in joined_hist or "escalated to gm" in joined_hist:
        if "manual" not in reasons and not reasons:
            reasons.append("manual")
        elif "escalated to gm" in joined_hist and "manual" not in reasons:
            reasons.append("manual")

    return reasons


async def _lock_escalated_complaint(
    conn: asyncpg.Connection,
    complaint_id: int,
    columns: str,
    non_escalated_detail_fn: Any,
    expected_version: Optional[int] = None,
) -> asyncpg.Record:
    row = await conn.fetchrow(
        f"SELECT {columns} FROM complaint WHERE complaint_id = $1 FOR UPDATE",
        complaint_id,
    )
    if not row:
        raise not_found_exception(f"Complaint {complaint_id} not found.")
    if not _is_escalated_desk(row):
        raise HTTPException(status_code=422, detail=non_escalated_detail_fn(row))
    if expected_version is not None and row["version"] != expected_version:
        raise conflict_exception("Complaint was modified concurrently. Please refresh.")
    return row


async def _release_in_progress_vendor_slots(
    conn: asyncpg.Connection,
    complaint_id: int,
) -> None:
    in_prog_vendors = await conn.fetch(
        "SELECT vendor_id FROM ticket_role WHERE complaint_id = $1 AND role_status = 'In Progress' AND vendor_id IS NOT NULL",
        complaint_id,
    )
    for row in in_prog_vendors:
        await conn.execute(
            "UPDATE vendor SET active_load = GREATEST(0, COALESCE(active_load, 0) - 1) WHERE vendor_id = $1",
            row["vendor_id"],
        )
