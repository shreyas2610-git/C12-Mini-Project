const API_ROOT = 'http://localhost:8000/api/v1'

function getAuthHeaders(): HeadersInit {
  const token = localStorage.getItem('access_token')
  return {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(url, {
    ...options,
    headers: { ...getAuthHeaders(), ...(options.headers || {}) },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }))
    const msg =
      typeof body.detail === 'string'
        ? body.detail
        : Array.isArray(body.detail) && body.detail[0]?.msg
          ? body.detail[0].msg
          : `Request failed (${res.status})`
    throw new Error(msg)
  }
  return res.json()
}

// ── Part A Types ──────────────────────────────────────────────────────────────

export interface GMRoleItem {
  ticket_role_id: number
  trade_id: number
  trade_name: string
  vendor_id?: number | null
  vendor_name?: string | null
  company_name?: string | null
  role_status: string
  offered_at?: string | null
  accepted_at?: string | null
  started_at?: string | null
  done_at?: string | null
  done_note?: string | null
}

export interface GMHistoryItem {
  history_id: number
  ticket_role_id?: number | null
  event_type: string
  from_value?: string | null
  to_value: string
  actor_role_id: number
  actor_role_name: string
  actor_user_id?: number | null
  actor_name?: string | null
  transition_id?: number | null
  reason?: string | null
  occurred_at: string
}

export interface GMVendorNote {
  note_id: number
  ticket_role_id: number
  trade_name?: string | null
  vendor_id: number
  vendor_name: string
  company_name?: string | null
  note: string
  created_at: string
}

export interface GMAttachment {
  attachment_id: number
  ticket_role_id?: number | null
  uploaded_by: number
  uploader_name?: string | null
  uploader_role?: string | null
  file_ref: string
  caption?: string | null
  uploaded_at: string
}

export interface GMEscalation {
  complaint_id: number
  title?: string | null
  description: string
  status: string
  phase?: string | null
  handler: string
  priority?: string | null
  priority_score: number
  urgent_flag: boolean
  recurring_flag: boolean
  escalated_flag: boolean
  is_sensitive: boolean
  reopen_count: number
  send_back_count: number
  send_back_reason?: string | null
  resolution?: string | null
  resolution_note?: string | null
  duplicate_of?: number | null

  zone_id: number
  zone_name: string
  location_type: string
  tower_name?: string | null
  flat_number?: string | null
  common_area_name?: string | null
  category_id: number
  category_name: string
  category_severity?: string | null

  resident_name?: string | null
  zm_name?: string | null

  submitted_at: string
  response_due_at?: string | null
  resolution_due_at?: string | null
  closed_at?: string | null
  disputed_at?: string | null
  dispute_due_at?: string | null
  version: number

  escalation_reason: string
  escalation_reasons: string[]
  roles: GMRoleItem[]
}

export interface GMEscalationDetail extends GMEscalation {
  resident_email?: string | null
  resident_phone?: string | null
  clarification_question?: string | null
  clarification_reply?: string | null
  first_accepted_at?: string | null
  resolved_at?: string | null
  dispute_window_days: number
  within_reopen_window: boolean
  history: GMHistoryItem[]
  vendor_notes: GMVendorNote[]
  attachments: GMAttachment[]
  disputes_and_feedback: GMHistoryItem[]
}

// ── Part B Types ──────────────────────────────────────────────────────────────

export interface GMDashboardSummary {
  from_date?: string | null
  to_date?: string | null
  total_complaints: number
  open_complaints: number
  closed_complaints: number
  escalated_complaints: number
  escalated_flag_count: number
  disputed_complaints: number
  sla_breached_count: number
  sla_breach_rate: number
  avg_resolution_hours?: number | null
  rework_count: number
  rework_rate: number
  by_status: Array<{ status: string; count: number }>
  by_category: Array<{
    category_id: number
    category_name: string
    severity: string
    total_count: number
    open_count: number
    breached_count: number
  }>
  by_zone: Array<{
    zone_id: number
    zone_name: string
    zm_name?: string | null
    total_count: number
    open_count: number
    escalated_count: number
    breached_count: number
  }>
  trend: Array<{
    date: string
    submitted_count: number
    closed_count: number
    escalated_count: number
  }>
  recurring_hotspots: Array<{
    place_name: string
    zone_name: string
    category_name: string
    complaint_count: number
    recurring_marked_count: number
  }>
  vendor_performance: Array<{
    vendor_id: number
    company_name: string
    full_name: string
    is_active: boolean
    active_load: number
    max_concurrent_jobs: number
    total_jobs: number
    completed_jobs: number
    in_progress_jobs: number
    avg_completion_hours?: number | null
  }>
}

export interface AdminUser {
  user_id: number
  role_id: number
  role: string
  full_name: string
  email: string
  phone: string
  auth_provider: string
  is_active: boolean
  created_at: string
  flat_id?: number | null
  flat_number?: string | null
  tower_name?: string | null
  managed_zone_id?: number | null
  managed_zone_name?: string | null
  company_name?: string | null
}

export interface AdminZone {
  zone_id: number
  name: string
  zm_user_id?: number | null
  zm_name?: string | null
  zm_email?: string | null
  tower_count: number
  area_count: number
}

export interface AdminTower {
  tower_id: number
  name: string
  zone_id: number
  zone_name: string
  flat_count: number
}

export interface AdminFlat {
  flat_id: number
  flat_number: string
  tower_id: number
  tower_name: string
  zone_id: number
  zone_name: string
}

export interface AdminArea {
  common_area_id: number
  name: string
  zone_id: number
  zone_name: string
}

export interface AdminCategory {
  category_id: number
  name: string
  severity: 'Low' | 'Medium' | 'High' | 'Critical'
  level: number
  severity_points: number
  response_sla_h: number
  resolution_sla_h: number
  is_sensitive: boolean
  default_trade_id?: number | null
  trade_name?: string | null
  is_active: boolean
}

export interface AdminTrade {
  trade_id: number
  name: string
  vendor_count: number
}

export interface AdminVendor {
  vendor_id: number
  company_name: string
  full_name: string
  email: string
  phone: string
  is_active: boolean
  max_concurrent_jobs: number
  capacity: number
  active_load: number
  open_jobs_count: number
  trade_ids: number[]
  trade_names: string[]
}

export interface GlobalParameter {
  param_key: string
  param_value: string
  description: string
  updated_by: number
  updated_by_name: string
  updated_at: string
}

export interface ParameterOverride {
  override_id: number
  param_key: string
  category_id: number
  category_name: string
  param_value: string
  updated_by: number
  updated_by_name: string
  updated_at: string
}

export interface AdminParametersResponse {
  parameters: GlobalParameter[]
  overrides: ParameterOverride[]
}

// ── Part A APIs ───────────────────────────────────────────────────────────────

export function fetchGMEscalations(includeClosedReopenable = true): Promise<GMEscalation[]> {
  return request<GMEscalation[]>(
    `${API_ROOT}/gm/escalations?include_closed_reopenable=${includeClosedReopenable}`
  )
}

export function fetchGMEscalationDetail(complaintId: number): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/gm/escalations/${complaintId}`)
}

export function apiGMResolve(
  complaintId: number,
  payload: { resolution: string; note: string; version?: number; duplicate_of?: number }
): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/complaints/${complaintId}/resolve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function apiGMSendBack(
  complaintId: number,
  payload: { reason: string; version?: number }
): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/complaints/${complaintId}/send-back`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function apiGMReassign(
  complaintId: number,
  payload: {
    version: number
    priority?: string
    roles: Array<{ trade_id: number; vendor_id: number }>
    due_at?: string
    reason?: string
  }
): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/complaints/${complaintId}/assign`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function apiGMAddInternalNote(
  complaintId: number,
  payload: { note: string; version?: number }
): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/complaints/${complaintId}/notes`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function apiGMReopen(
  complaintId: number,
  payload: { reason: string; version?: number }
): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/complaints/${complaintId}/reopen`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function apiGMDisputeDecision(
  complaintId: number,
  payload: { decision: 'uphold' | 'reject'; reason?: string; version?: number }
): Promise<GMEscalationDetail> {
  return request<GMEscalationDetail>(`${API_ROOT}/complaints/${complaintId}/dispute/decision`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

// ── Part B Analytics & Audit APIs ─────────────────────────────────────────────

export function fetchGMDashboard(from?: string, to?: string): Promise<GMDashboardSummary> {
  const qs = new URLSearchParams()
  if (from) qs.append('from', from)
  if (to) qs.append('to', to)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return request<GMDashboardSummary>(`${API_ROOT}/gm/dashboard${suffix}`)
}

export function fetchComplaintHistory(complaintId: number): Promise<GMHistoryItem[]> {
  return request<GMHistoryItem[]>(`${API_ROOT}/complaints/${complaintId}/history`)
}

// ── Part B Admin APIs ─────────────────────────────────────────────────────────

export const adminApi = {
  // Users
  listUsers: () => request<AdminUser[]>(`${API_ROOT}/admin/users`),
  createUser: (payload: Record<string, unknown>) =>
    request<AdminUser>(`${API_ROOT}/admin/users`, { method: 'POST', body: JSON.stringify(payload) }),
  updateUser: (id: number, payload: Record<string, unknown>) =>
    request<AdminUser>(`${API_ROOT}/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Zones
  listZones: () => request<AdminZone[]>(`${API_ROOT}/admin/zones`),
  createZone: (payload: { name: string; zm_user_id?: number | null }) =>
    request<AdminZone>(`${API_ROOT}/admin/zones`, { method: 'POST', body: JSON.stringify(payload) }),
  updateZone: (id: number, payload: { name?: string; zm_user_id?: number | null }) =>
    request<AdminZone>(`${API_ROOT}/admin/zones/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Towers
  listTowers: () => request<AdminTower[]>(`${API_ROOT}/admin/towers`),
  createTower: (payload: { name: string; zone_id: number }) =>
    request<AdminTower>(`${API_ROOT}/admin/towers`, { method: 'POST', body: JSON.stringify(payload) }),
  updateTower: (id: number, payload: { name?: string; zone_id?: number }) =>
    request<AdminTower>(`${API_ROOT}/admin/towers/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Flats
  listFlats: (towerId?: number) =>
    request<AdminFlat[]>(`${API_ROOT}/admin/flats${towerId ? `?tower_id=${towerId}` : ''}`),
  createFlat: (payload: { tower_id: number; flat_number: string }) =>
    request<AdminFlat>(`${API_ROOT}/admin/flats`, { method: 'POST', body: JSON.stringify(payload) }),
  updateFlat: (id: number, payload: { tower_id?: number; flat_number?: string }) =>
    request<AdminFlat>(`${API_ROOT}/admin/flats/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Common areas
  listAreas: () => request<AdminArea[]>(`${API_ROOT}/admin/areas`),
  createArea: (payload: { name: string; zone_id: number }) =>
    request<AdminArea>(`${API_ROOT}/admin/areas`, { method: 'POST', body: JSON.stringify(payload) }),
  updateArea: (id: number, payload: { name?: string; zone_id?: number }) =>
    request<AdminArea>(`${API_ROOT}/admin/areas/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Categories
  listCategories: () => request<AdminCategory[]>(`${API_ROOT}/admin/categories`),
  createCategory: (payload: Record<string, unknown>) =>
    request<AdminCategory>(`${API_ROOT}/admin/categories`, { method: 'POST', body: JSON.stringify(payload) }),
  updateCategory: (id: number, payload: Record<string, unknown>) =>
    request<AdminCategory>(`${API_ROOT}/admin/categories/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Trades
  listTrades: () => request<AdminTrade[]>(`${API_ROOT}/admin/trades`),
  createTrade: (payload: { name: string }) =>
    request<AdminTrade>(`${API_ROOT}/admin/trades`, { method: 'POST', body: JSON.stringify(payload) }),
  updateTrade: (id: number, payload: { name: string }) =>
    request<AdminTrade>(`${API_ROOT}/admin/trades/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Vendors
  listVendors: () => request<AdminVendor[]>(`${API_ROOT}/admin/vendors`),
  createVendor: (payload: Record<string, unknown>) =>
    request<AdminVendor>(`${API_ROOT}/admin/vendors`, { method: 'POST', body: JSON.stringify(payload) }),
  updateVendor: (id: number, payload: Record<string, unknown>) =>
    request<AdminVendor>(`${API_ROOT}/admin/vendors/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Parameters
  listParameters: () => request<AdminParametersResponse>(`${API_ROOT}/admin/parameters`),
  updateParameter: (payload: { param_key: string; param_value: string; category_id?: number | null }) =>
    request<Record<string, unknown>>(`${API_ROOT}/admin/parameters`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteParameterOverride: (overrideId: number) =>
    request<{ message: string }>(`${API_ROOT}/admin/parameters/overrides/${overrideId}`, {
      method: 'DELETE',
    }),
}
