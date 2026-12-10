const BASE = 'http://localhost:8000/api/v1/vendor'

function getAuthHeaders() {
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
    const body = await res.json().catch(() => ({ detail: 'Network error' }))
    throw new Error(body.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

// ── Types ─────────────────────────────────────────────────────────────────────

export interface VendorSummary {
  active_load: number
  capacity: number
  free_slots: number
  done_this_month: number
  company_name: string
  trade_names: string[]
  is_active: boolean
}

export interface VendorProfile {
  vendor_id: number
  full_name: string
  email: string
  is_active: boolean
  company_name: string
  capacity: number
  max_concurrent_jobs: number
  current_load: number
  active_load: number
  free_slots: number
  trade_names: string[]
  trade_ids: number[]
}

export interface VendorNote {
  note_id: number | null
  note: string
  created_at: string
  author_name: string
}

export interface JobHistory {
  history_id: number
  event_type: string
  from_value?: string | null
  to_value: string
  reason?: string | null
  occurred_at: string
  actor_role_name: string
}

export interface VendorAttachment {
  attachment_id: number
  ticket_role_id?: number | null
  file_ref: string
  caption?: string | null
  uploaded_at: string
}

export interface VendorNotification {
  notification_id: number
  complaint_id?: number | null
  notification_type: string
  title?: string | null
  message: string
  created_at: string
  read_at?: string | null
}

export interface VendorJob {
  ticket_role_id: number
  complaint_id: number
  trade_id: number
  trade_name: string
  role_status: string        // 'Open' | 'In Progress' | 'Done'
  vendor_id: number

  offered_at?: string | null
  offer_due_at?: string | null
  accepted_at?: string | null
  started_at?: string | null
  done_at?: string | null
  done_note?: string | null

  title?: string | null
  description: string
  complaint_status: string
  phase?: string | null
  handler?: string | null
  priority?: string | null
  urgent_flag: boolean
  response_due_at?: string | null
  resolution_due_at?: string | null

  zone_id: number
  zone_name?: string | null
  category_id: number
  category_name?: string | null
  category_severity?: string | null
  flat_id?: number | null
  flat_number?: string | null
  tower_name?: string | null
  common_area_id?: number | null
  common_area_name?: string | null
  location_type: 'Flat' | 'CommonArea'
  reopen_count: number
  resolution?: string | null

  zm_name?: string | null
  resident_name?: string | null

  // Detail only
  history?: JobHistory[]
  notes?: VendorNote[]
  attachments?: VendorAttachment[]
}

// ── API calls ─────────────────────────────────────────────────────────────────

export function fetchVendorSummary(): Promise<VendorSummary> {
  return request<VendorSummary>(`${BASE}/summary`)
}

export function fetchVendorProfile(): Promise<VendorProfile> {
  return request<VendorProfile>(`${BASE}/profile`)
}

export function fetchVendorJobs(status?: string): Promise<VendorJob[]> {
  const qs = status ? `?status=${status}` : ''
  return request<VendorJob[]>(`${BASE}/jobs${qs}`)
}

export function fetchVendorJobDetail(ticketRoleId: number): Promise<VendorJob> {
  return request<VendorJob>(`${BASE}/jobs/${ticketRoleId}`)
}

export function fetchVendorNotifications(): Promise<VendorNotification[]> {
  return request<VendorNotification[]>(`${BASE}/notifications`)
}

export function markVendorNotificationRead(notificationId: number): Promise<{ notification_id: number }> {
  return request(`${BASE}/notifications/${notificationId}/read`, { method: 'PATCH' })
}

export function apiAcceptJob(ticketRoleId: number): Promise<{ message: string; role_status: string }> {
  return request(`${BASE}/jobs/${ticketRoleId}/accept`, { method: 'POST' })
}

export function apiStartJob(ticketRoleId: number): Promise<{ message: string; role_status: string }> {
  return request(`${BASE}/jobs/${ticketRoleId}/start`, { method: 'POST' })
}

export function apiAddNote(ticketRoleId: number, note: string): Promise<{ note_id: number | null; message: string }> {
  return request(`${BASE}/jobs/${ticketRoleId}/notes`, {
    method: 'POST',
    body: JSON.stringify({ note }),
  })
}

export function apiMarkDone(
  ticketRoleId: number,
  note: string,
  attachmentUrl?: string
): Promise<{ message: string; role_status: string; ticket_moved: boolean }> {
  return request(`${BASE}/jobs/${ticketRoleId}/done`, {
    method: 'POST',
    body: JSON.stringify({ note, attachment_url: attachmentUrl ?? null }),
  })
}
