from __future__ import annotations

"""Vendor Portal API router.

Endpoints:
    GET   /vendor/summary
    GET   /vendor/profile
    GET   /vendor/jobs
    GET   /vendor/jobs/{ticket_role_id}
    POST  /vendor/jobs/{ticket_role_id}/accept
    POST  /vendor/jobs/{ticket_role_id}/start
    POST  /vendor/jobs/{ticket_role_id}/notes
    POST  /vendor/jobs/{ticket_role_id}/done
    GET   /vendor/notifications
    PATCH /vendor/notifications/{notification_id}/read
"""

from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, Query

from app.api.schemas.vendor import (
    AddNoteRequest,
    MarkDoneRequest,
    VendorJobDetailOut,
    VendorJobOut,
    VendorNotificationOut,
    VendorProfileOut,
    VendorSummaryOut,
)
from app.auth.dependencies import get_current_user
from app.core.exceptions import forbidden_exception
from app.data_access.session import get_conn
from app.data_access.vendor import (
    get_vendor_job_detail,
    get_vendor_profile,
    get_vendor_summary,
    list_vendor_jobs,
    list_vendor_notifications,
    mark_vendor_notification_read,
    vendor_accept_job,
    vendor_add_note,
    vendor_mark_done,
    vendor_start_job,
)

router = APIRouter()


def _require_vendor(current_user: dict[str, Any]) -> int:
    if current_user["role_name"] != "Vendor":
        raise forbidden_exception
    return int(current_user["user_id"])


@router.get("/summary", response_model=VendorSummaryOut)
async def vendor_summary(
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> VendorSummaryOut:
    vendor_id = _require_vendor(current_user)
    data = await get_vendor_summary(conn, vendor_id)
    return VendorSummaryOut(**data)


@router.get("/profile", response_model=VendorProfileOut)
async def vendor_profile(
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> VendorProfileOut:
    vendor_id = _require_vendor(current_user)
    data = await get_vendor_profile(conn, vendor_id)
    return VendorProfileOut(**data)


@router.get("/jobs", response_model=list[VendorJobOut])
async def list_jobs(
    status: Optional[str] = Query(None, description="new | in_progress | done"),
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[VendorJobOut]:
    vendor_id = _require_vendor(current_user)
    jobs = await list_vendor_jobs(conn, vendor_id, status_filter=status)
    return [VendorJobOut(**j) for j in jobs]


@router.get("/jobs/{ticket_role_id}", response_model=VendorJobDetailOut)
async def get_job(
    ticket_role_id: int,
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> VendorJobDetailOut:
    vendor_id = _require_vendor(current_user)
    data = await get_vendor_job_detail(conn, vendor_id, ticket_role_id)
    return VendorJobDetailOut(**data)


@router.post("/jobs/{ticket_role_id}/accept")
async def accept_job(
    ticket_role_id: int,
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    vendor_id = _require_vendor(current_user)
    return await vendor_accept_job(conn, vendor_id, ticket_role_id)


@router.post("/jobs/{ticket_role_id}/start")
async def start_job(
    ticket_role_id: int,
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    vendor_id = _require_vendor(current_user)
    return await vendor_start_job(conn, vendor_id, ticket_role_id)


@router.post("/jobs/{ticket_role_id}/notes")
async def add_note(
    ticket_role_id: int,
    body: AddNoteRequest = Body(default_factory=AddNoteRequest),
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    vendor_id = _require_vendor(current_user)
    return await vendor_add_note(conn, vendor_id, ticket_role_id, body.note)


@router.post("/jobs/{ticket_role_id}/done")
async def mark_done(
    ticket_role_id: int,
    body: MarkDoneRequest = Body(default_factory=MarkDoneRequest),
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    vendor_id = _require_vendor(current_user)
    return await vendor_mark_done(
        conn,
        vendor_id,
        ticket_role_id,
        body.note,
        body.attachment_url or body.attachment,
    )


@router.get("/notifications", response_model=list[VendorNotificationOut])
async def vendor_notifications(
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> list[VendorNotificationOut]:
    vendor_id = _require_vendor(current_user)
    rows = await list_vendor_notifications(conn, vendor_id)
    return [VendorNotificationOut(**r) for r in rows]


@router.patch("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: int,
    current_user: dict = Depends(get_current_user),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    vendor_id = _require_vendor(current_user)
    return await mark_vendor_notification_read(conn, vendor_id, notification_id)
