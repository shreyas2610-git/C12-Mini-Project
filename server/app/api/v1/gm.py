from __future__ import annotations

"""GM Portal read router (Escalation Desk & Township Analytics Dashboard).

Endpoints:
    GET /gm/escalations
    GET /gm/escalations/{complaint_id}
    GET /gm/dashboard?from=&to=
"""

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query

from app.api.schemas.gm import (
    GMDashboardSummaryOut,
    GMEscalationDetailOut,
    GMEscalationOut,
)
from app.auth.scopes import require_role
from app.core.exceptions import bad_request_exception
from app.data_access.gm import (
    get_gm_dashboard,
    get_gm_ticket_detail,
    list_gm_escalations,
)
from app.data_access.session import get_conn

router = APIRouter(dependencies=[Depends(require_role("GM"))])


def _parse_optional_dt(raw: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not raw or not raw.strip():
        return None
    s = raw.strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError as exc:
        raise bad_request_exception(f"Invalid date format '{raw}'. Use ISO-8601 (YYYY-MM-DD).") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if end_of_day and len(s) == 10:
        dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
    return dt


@router.get("/escalations", response_model=list[GMEscalationOut])
async def gm_escalations(
    include_closed_reopenable: bool = Query(True),
    conn=Depends(get_conn),
) -> list[GMEscalationOut]:
    rows = await list_gm_escalations(conn, include_closed_reopenable=include_closed_reopenable)
    return [GMEscalationOut(**r) for r in rows]


@router.get("/escalations/{complaint_id}", response_model=GMEscalationDetailOut)
async def gm_escalation_detail(
    complaint_id: int,
    current_user: dict[str, Any] = Depends(require_role("GM")),
    conn=Depends(get_conn),
) -> GMEscalationDetailOut:
    data = await get_gm_ticket_detail(conn, complaint_id, current_user)
    return GMEscalationDetailOut(**data)


@router.get("/dashboard", response_model=GMDashboardSummaryOut)
async def gm_dashboard(
    from_date: Optional[str] = Query(None, alias="from"),
    to_date: Optional[str] = Query(None, alias="to"),
    conn=Depends(get_conn),
) -> GMDashboardSummaryOut:
    f_dt = _parse_optional_dt(from_date, end_of_day=False)
    t_dt = _parse_optional_dt(to_date, end_of_day=True)
    if f_dt and t_dt and f_dt > t_dt:
        raise bad_request_exception("'from' date cannot be after 'to' date.")
    data = await get_gm_dashboard(conn, from_dt=f_dt, to_dt=t_dt)
    return GMDashboardSummaryOut(**data)
