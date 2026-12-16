from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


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
    else:
        base = 18 if resolution_sla_h <= 48 else (16 if resolution_sla_h <= 72 else (12 if resolution_sla_h <= 120 else 10))
        default_resp_h = 12
    return base + (15 if urgent_flag else 0), default_resp_h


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
    return round(10.0 + 10.0 * (u - 1.0) + w, 3)
