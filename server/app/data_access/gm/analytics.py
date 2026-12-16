from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

import asyncpg


async def get_gm_dashboard(
    conn: asyncpg.Connection,
    from_dt: Optional[datetime] = None,
    to_dt: Optional[datetime] = None,
) -> dict[str, Any]:
    conditions = ["1=1"]
    params: list[Any] = []
    if from_dt is not None:
        params.append(from_dt)
        conditions.append(f"c.submitted_at >= ${len(params)}")
    if to_dt is not None:
        params.append(to_dt)
        conditions.append(f"c.submitted_at <= ${len(params)}")
    where_sql = " AND ".join(conditions)

    breach_expr = """
        (
            (c.first_accepted_at IS NULL AND c.status != 'Closed' AND c.response_due_at < NOW())
            OR (c.first_accepted_at IS NOT NULL AND c.first_accepted_at > c.response_due_at)
            OR (c.resolution_due_at IS NOT NULL AND c.status != 'Closed' AND c.resolution_due_at < NOW())
            OR (c.resolution_due_at IS NOT NULL AND COALESCE(c.resolved_at, c.closed_at) > c.resolution_due_at)
        )
    """

    totals = await conn.fetchrow(
        f"""
        SELECT
            COUNT(*)::int AS total_complaints,
            COUNT(*) FILTER (WHERE c.status != 'Closed')::int AS open_complaints,
            COUNT(*) FILTER (WHERE c.status = 'Closed')::int AS closed_complaints,
            COUNT(*) FILTER (WHERE c.status = 'Escalated' OR c.handler = 'GM')::int AS escalated_complaints,
            COUNT(*) FILTER (WHERE c.escalated_flag = TRUE)::int AS escalated_flag_count,
            COUNT(*) FILTER (WHERE c.status = 'Disputed')::int AS disputed_complaints,
            COUNT(*) FILTER (WHERE {breach_expr})::int AS sla_breached_count,
            COUNT(*) FILTER (WHERE c.reopen_count > 0)::int AS rework_count,
            AVG(
                CASE WHEN COALESCE(c.resolved_at, c.closed_at) IS NOT NULL
                THEN EXTRACT(EPOCH FROM (COALESCE(c.resolved_at, c.closed_at) - c.submitted_at)) / 3600.0
                ELSE NULL END
            ) AS avg_resolution_hours
        FROM complaint c
        WHERE {where_sql}
        """,
        *params,
    )

    total_cnt = totals["total_complaints"] or 0
    breach_cnt = totals["sla_breached_count"] or 0
    rework_cnt = totals["rework_count"] or 0

    by_status = await conn.fetch(
        f"""
        SELECT c.status, COUNT(*)::int AS count
        FROM complaint c
        WHERE {where_sql}
        GROUP BY c.status
        ORDER BY count DESC, c.status ASC
        """,
        *params,
    )

    by_category = await conn.fetch(
        f"""
        SELECT
            cat.category_id,
            cat.name AS category_name,
            cat.severity::text AS severity,
            COUNT(c.complaint_id)::int AS total_count,
            COUNT(c.complaint_id) FILTER (WHERE c.status != 'Closed')::int AS open_count,
            COUNT(c.complaint_id) FILTER (WHERE c.complaint_id IS NOT NULL AND {breach_expr})::int AS breached_count
        FROM complaint_category cat
        LEFT JOIN complaint c ON c.category_id = cat.category_id AND {where_sql}
        GROUP BY cat.category_id, cat.name, cat.severity
        HAVING COUNT(c.complaint_id) > 0
        ORDER BY total_count DESC, cat.name ASC
        """,
        *params,
    )

    by_zone = await conn.fetch(
        f"""
        SELECT
            z.zone_id,
            z.name AS zone_name,
            u.full_name AS zm_name,
            COUNT(c.complaint_id)::int AS total_count,
            COUNT(c.complaint_id) FILTER (WHERE c.status != 'Closed')::int AS open_count,
            COUNT(c.complaint_id) FILTER (WHERE c.status = 'Escalated' OR c.handler = 'GM')::int AS escalated_count,
            COUNT(c.complaint_id) FILTER (WHERE c.complaint_id IS NOT NULL AND {breach_expr})::int AS breached_count
        FROM zone z
        LEFT JOIN "user" u ON u.user_id = z.zm_user_id
        LEFT JOIN complaint c ON c.zone_id = z.zone_id AND {where_sql}
        GROUP BY z.zone_id, z.name, u.full_name
        ORDER BY z.name ASC
        """,
        *params,
    )

    trend = await conn.fetch(
        f"""
        SELECT
            TO_CHAR(DATE_TRUNC('day', c.submitted_at AT TIME ZONE 'UTC'), 'YYYY-MM-DD') AS date,
            COUNT(*)::int AS submitted_count,
            COUNT(*) FILTER (WHERE c.status = 'Closed')::int AS closed_count,
            COUNT(*) FILTER (WHERE c.escalated_flag = TRUE)::int AS escalated_count
        FROM complaint c
        WHERE {where_sql}
        GROUP BY 1
        ORDER BY 1 ASC
        """,
        *params,
    )

    hotspots = await conn.fetch(
        f"""
        SELECT
            CASE
                WHEN c.flat_id IS NOT NULL THEN CONCAT(COALESCE(tw.name, 'Tower'), ' - Flat ', f.flat_number)
                ELSE COALESCE(ca.name, 'Common Area')
            END AS place_name,
            z.name AS zone_name,
            cat.name AS category_name,
            COUNT(*)::int AS complaint_count,
            COUNT(*) FILTER (WHERE c.recurring_flag = TRUE)::int AS recurring_marked_count
        FROM complaint c
        JOIN complaint_category cat ON cat.category_id = c.category_id
        JOIN zone z ON z.zone_id = c.zone_id
        LEFT JOIN flat f ON f.flat_id = c.flat_id
        LEFT JOIN tower tw ON tw.tower_id = f.tower_id
        LEFT JOIN common_area ca ON ca.common_area_id = c.common_area_id
        WHERE {where_sql}
        GROUP BY 1, z.name, cat.name
        ORDER BY complaint_count DESC, recurring_marked_count DESC, place_name ASC
        LIMIT 10
        """,
        *params,
    )

    v_perf = await conn.fetch(
        f"""
        SELECT
            v.vendor_id,
            v.company_name,
            u.full_name,
            v.is_active,
            COALESCE(v.active_load, 0)::int AS active_load,
            COALESCE(v.max_concurrent_jobs, v.capacity, 3)::int AS max_concurrent_jobs,
            COUNT(tr.ticket_role_id)::int AS total_jobs,
            COUNT(tr.ticket_role_id) FILTER (WHERE tr.role_status = 'Done')::int AS completed_jobs,
            COUNT(tr.ticket_role_id) FILTER (WHERE tr.role_status = 'In Progress')::int AS in_progress_jobs,
            AVG(
                CASE WHEN tr.done_at IS NOT NULL AND COALESCE(tr.accepted_at, tr.offered_at) IS NOT NULL
                THEN EXTRACT(EPOCH FROM (tr.done_at - COALESCE(tr.accepted_at, tr.offered_at))) / 3600.0
                ELSE NULL END
            ) AS avg_completion_hours
        FROM vendor v
        JOIN "user" u ON u.user_id = v.vendor_id
        LEFT JOIN (
            ticket_role tr
            JOIN complaint c ON c.complaint_id = tr.complaint_id AND {where_sql}
        ) ON tr.vendor_id = v.vendor_id
        GROUP BY v.vendor_id, v.company_name, u.full_name, v.is_active, v.active_load, v.max_concurrent_jobs, v.capacity
        ORDER BY completed_jobs DESC, total_jobs DESC, v.company_name ASC
        """,
        *params,
    )

    return {
        "from_date": from_dt,
        "to_date": to_dt,
        "total_complaints": total_cnt,
        "open_complaints": totals["open_complaints"] or 0,
        "closed_complaints": totals["closed_complaints"] or 0,
        "escalated_complaints": totals["escalated_complaints"] or 0,
        "escalated_flag_count": totals["escalated_flag_count"] or 0,
        "disputed_complaints": totals["disputed_complaints"] or 0,
        "sla_breached_count": breach_cnt,
        "sla_breach_rate": round((breach_cnt / total_cnt) * 100.0, 2) if total_cnt > 0 else 0.0,
        "avg_resolution_hours": (
            round(float(totals["avg_resolution_hours"]), 2)
            if totals["avg_resolution_hours"] is not None
            else None
        ),
        "rework_count": rework_cnt,
        "rework_rate": round((rework_cnt / total_cnt) * 100.0, 2) if total_cnt > 0 else 0.0,
        "by_status": [dict(r) for r in by_status],
        "by_category": [dict(r) for r in by_category],
        "by_zone": [dict(r) for r in by_zone],
        "trend": [dict(r) for r in trend],
        "recurring_hotspots": [dict(r) for r in hotspots],
        "vendor_performance": [
            {
                **dict(r),
                "avg_completion_hours": (
                    round(float(r["avg_completion_hours"]), 2)
                    if r["avg_completion_hours"] is not None
                    else None
                ),
            }
            for r in v_perf
        ],
    }
