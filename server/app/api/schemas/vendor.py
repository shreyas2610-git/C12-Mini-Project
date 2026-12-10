from __future__ import annotations

"""Pydantic schemas for the Vendor Portal."""

from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


# ── Summary / Profile ─────────────────────────────────────────────────────────

class VendorSummaryOut(BaseModel):
    active_load: int
    capacity: int
    free_slots: int
    done_this_month: int
    company_name: str
    trade_names: list[str]
    is_active: bool


class VendorProfileOut(BaseModel):
    vendor_id: int
    full_name: str
    email: str
    is_active: bool
    company_name: str
    capacity: int
    max_concurrent_jobs: int
    current_load: int
    active_load: int
    free_slots: int
    trade_names: list[str]
    trade_ids: list[int]


# ── Note ──────────────────────────────────────────────────────────────────────

class VendorNoteOut(BaseModel):
    note_id: Optional[int] = None
    note: str
    created_at: datetime
    author_name: str


# ── History item ──────────────────────────────────────────────────────────────

class JobHistoryOut(BaseModel):
    history_id: int
    event_type: str
    from_value: Optional[str] = None
    to_value: str
    reason: Optional[str] = None
    occurred_at: datetime
    actor_role_name: str


# ── Job (list card and detail) ────────────────────────────────────────────────

class VendorJobOut(BaseModel):
    ticket_role_id: int
    complaint_id: int
    trade_id: int
    trade_name: str
    role_status: str
    vendor_id: int

    # Timestamps
    offered_at: Optional[datetime] = None
    offer_due_at: Optional[datetime] = None
    accepted_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    done_at: Optional[datetime] = None
    done_note: Optional[str] = None

    # Complaint fields
    title: Optional[str] = None
    description: str
    complaint_status: str
    phase: Optional[str] = None
    handler: Optional[str] = None
    priority: Optional[str] = None
    urgent_flag: bool = False
    response_due_at: Optional[datetime] = None
    resolution_due_at: Optional[datetime] = None

    # Location
    zone_id: int
    zone_name: Optional[str] = None
    category_id: int
    category_name: Optional[str] = None
    category_severity: Optional[str] = None
    flat_id: Optional[int] = None
    flat_number: Optional[str] = None
    tower_name: Optional[str] = None
    common_area_id: Optional[int] = None
    common_area_name: Optional[str] = None
    location_type: str  # 'Flat' | 'CommonArea'
    reopen_count: int = 0
    resolution: Optional[str] = None

    # People
    zm_name: Optional[str] = None
    resident_name: Optional[str] = None


class AttachmentItemOut(BaseModel):
    attachment_id: int
    ticket_role_id: Optional[int] = None
    file_ref: str
    caption: Optional[str] = None
    uploaded_at: datetime


class VendorNotificationOut(BaseModel):
    notification_id: int
    complaint_id: Optional[int] = None
    notification_type: str
    title: Optional[str] = None
    message: str
    created_at: datetime
    read_at: Optional[datetime] = None


class VendorJobDetailOut(VendorJobOut):
    history: list[JobHistoryOut] = []
    notes: list[dict[str, Any]] = []
    attachments: list[AttachmentItemOut] = []


# ── Action request bodies ─────────────────────────────────────────────────────

class AddNoteRequest(BaseModel):
    note: Optional[str] = None


class MarkDoneRequest(BaseModel):
    note: Optional[str] = Field(None, description="Mandatory completion note")
    attachment_url: Optional[str] = None
    attachment: Optional[str] = None
