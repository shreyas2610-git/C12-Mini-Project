from __future__ import annotations

"""Pydantic schemas for GM Portal (Part A Escalation Desk + Part B Dashboard & Admin)."""

from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, EmailStr, Field


# ── Part A: Escalation Desk ───────────────────────────────────────────────────

class GMVendorNoteOut(BaseModel):
    note_id: int
    ticket_role_id: int
    trade_name: Optional[str] = None
    vendor_id: int
    vendor_name: str
    company_name: Optional[str] = None
    note: str
    created_at: datetime


class GMAttachmentOut(BaseModel):
    attachment_id: int
    ticket_role_id: Optional[int] = None
    uploaded_by: int
    uploader_name: Optional[str] = None
    uploader_role: Optional[str] = None
    file_ref: str
    caption: Optional[str] = None
    uploaded_at: datetime


class GMHistoryOut(BaseModel):
    history_id: int
    ticket_role_id: Optional[int] = None
    event_type: str
    from_value: Optional[str] = None
    to_value: str
    actor_role_id: int
    actor_role_name: str
    actor_user_id: Optional[int] = None
    actor_name: Optional[str] = None
    transition_id: Optional[int] = None
    reason: Optional[str] = None
    occurred_at: datetime


class GMRoleOut(BaseModel):
    ticket_role_id: int
    trade_id: int
    trade_name: str
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    company_name: Optional[str] = None
    role_status: str
    offered_at: Optional[datetime] = None
    accepted_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    done_at: Optional[datetime] = None
    done_note: Optional[str] = None


class GMEscalationOut(BaseModel):
    complaint_id: int
    title: Optional[str] = None
    description: str
    status: str
    phase: Optional[str] = None
    handler: str
    priority: Optional[str] = None
    priority_score: int = 0
    urgent_flag: bool = False
    recurring_flag: bool = False
    escalated_flag: bool = False
    is_sensitive: bool = False
    reopen_count: int = 0
    send_back_count: int = 0
    send_back_reason: Optional[str] = None
    resolution: Optional[str] = None
    resolution_note: Optional[str] = None
    duplicate_of: Optional[int] = None

    zone_id: int
    zone_name: str
    location_type: str
    tower_name: Optional[str] = None
    flat_number: Optional[str] = None
    common_area_name: Optional[str] = None
    category_id: int
    category_name: str
    category_severity: Optional[str] = None

    resident_name: Optional[str] = None
    zm_name: Optional[str] = None

    submitted_at: datetime
    response_due_at: Optional[datetime] = None
    resolution_due_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    disputed_at: Optional[datetime] = None
    dispute_due_at: Optional[datetime] = None
    version: int = 1

    escalation_reason: str
    escalation_reasons: list[str] = []
    roles: list[GMRoleOut] = []


class GMEscalationDetailOut(GMEscalationOut):
    resident_email: Optional[str] = None
    resident_phone: Optional[str] = None
    clarification_question: Optional[str] = None
    clarification_reply: Optional[str] = None
    first_accepted_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    dispute_window_days: int = 7
    within_reopen_window: bool = False
    history: list[GMHistoryOut] = []
    vendor_notes: list[GMVendorNoteOut] = []
    attachments: list[GMAttachmentOut] = []
    disputes_and_feedback: list[GMHistoryOut] = []


class GMResolveRequest(BaseModel):
    resolution: str = Field(..., description="Resolved | Fixed | Invalid | Duplicate | Unresolved")
    note: str
    version: Optional[int] = None
    duplicate_of: Optional[int] = None


class GMSendBackRequest(BaseModel):
    reason: str
    version: Optional[int] = None


class GMReopenRequest(BaseModel):
    reason: str
    version: Optional[int] = None


class GMInternalNoteRequest(BaseModel):
    note: str
    version: Optional[int] = None


class GMDisputeDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(?i)(uphold|reject)$")
    reason: Optional[str] = None
    version: Optional[int] = None


class RoleAssignPair(BaseModel):
    ticket_role_id: Optional[int] = None
    trade_id: Optional[int] = None
    vendor_id: int


class GMAssignPatchRequest(BaseModel):
    version: int
    priority: Optional[str] = Field(default=None, pattern="^(Low|Medium|High|Critical)$")
    roles: list[RoleAssignPair] = Field(..., min_length=1)
    due_at: Optional[datetime] = None
    reason: Optional[str] = None


# ── Part B: Dashboard & Analytics ─────────────────────────────────────────────

class GMDashboardSummaryOut(BaseModel):
    from_date: Optional[datetime] = None
    to_date: Optional[datetime] = None
    total_complaints: int
    open_complaints: int
    closed_complaints: int
    escalated_complaints: int
    escalated_flag_count: int
    disputed_complaints: int
    sla_breached_count: int
    sla_breach_rate: float
    avg_resolution_hours: Optional[float] = None
    rework_count: int
    rework_rate: float
    by_status: list[dict[str, Any]]
    by_category: list[dict[str, Any]]
    by_zone: list[dict[str, Any]]
    trend: list[dict[str, Any]]
    recurring_hotspots: list[dict[str, Any]]
    vendor_performance: list[dict[str, Any]]


# ── Part B: Admin CRUD ────────────────────────────────────────────────────────

class AdminUserCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    phone: str = Field(..., min_length=5, max_length=20)
    role: str = Field(..., description="Resident | Coordinator | ZM | Vendor | GM")
    password: Optional[str] = None
    auth_provider: str = Field(default="password", pattern="^(password|otp|password_otp|google|both)$")
    flat_id: Optional[int] = None
    zone_id: Optional[int] = None
    company_name: Optional[str] = None
    max_concurrent_jobs: Optional[int] = None
    trade_ids: Optional[list[int]] = None


class AdminUserUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, min_length=5, max_length=20)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    auth_provider: Optional[str] = Field(default=None, pattern="^(password|otp|password_otp|google|both)$")
    flat_id: Optional[int] = None
    zone_id: Optional[int] = Field(default=None, gt=0)


class AdminZoneCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    zm_user_id: Optional[int] = None


class AdminZoneUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    zm_user_id: Optional[int] = None


class AdminTowerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    zone_id: int = Field(..., gt=0)


class AdminTowerUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    zone_id: Optional[int] = Field(default=None, gt=0)


class AdminFlatCreate(BaseModel):
    tower_id: int = Field(..., gt=0)
    flat_number: str = Field(..., min_length=1, max_length=20)


class AdminFlatUpdate(BaseModel):
    tower_id: Optional[int] = Field(default=None, gt=0)
    flat_number: Optional[str] = Field(default=None, min_length=1, max_length=20)


class AdminAreaCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    zone_id: int = Field(..., gt=0)


class AdminAreaUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    zone_id: Optional[int] = Field(default=None, gt=0)


class AdminCategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    severity: str = Field(..., pattern="^(Low|Medium|High|Critical)$")
    level: Optional[int] = None
    severity_points: Optional[int] = None
    response_sla_h: int
    resolution_sla_h: int
    default_trade_id: Optional[int] = None
    is_sensitive: bool = False
    is_active: bool = True


class AdminCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    severity: Optional[str] = Field(default=None, pattern="^(Low|Medium|High|Critical)$")
    level: Optional[int] = None
    severity_points: Optional[int] = None
    response_sla_h: Optional[int] = None
    resolution_sla_h: Optional[int] = None
    default_trade_id: Optional[int] = None
    is_sensitive: Optional[bool] = None
    is_active: Optional[bool] = None


class AdminTradeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


class AdminTradeUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


class AdminVendorCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    phone: str = Field(..., min_length=5, max_length=20)
    password: Optional[str] = None
    company_name: str = Field(..., min_length=1, max_length=150)
    max_concurrent_jobs: int = 3
    trade_ids: list[int]
    is_active: bool = True


class AdminVendorUpdate(BaseModel):
    company_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    max_concurrent_jobs: Optional[int] = None
    trade_ids: Optional[list[int]] = None
    is_active: Optional[bool] = None
    phone: Optional[str] = Field(default=None, min_length=5, max_length=20)


class AdminParameterUpdate(BaseModel):
    param_key: Optional[str] = None
    param_value: str
    category_id: Optional[int] = None
