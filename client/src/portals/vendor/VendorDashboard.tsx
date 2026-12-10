import { useState, useEffect, useCallback } from 'react'
import {
  Briefcase,
  CheckCircle2,
  Clock,
  Zap,
  MapPin,
  RefreshCw,
  LogOut,
  ChevronRight,
  X,
  AlertCircle,
  Bell,
  Play,
  Check,
  MessageSquare,
  User,
  Building2,
  Info,
  Image as ImageIcon,
} from 'lucide-react'
import { clearSession } from '../../session/useSession'
import { SlaBadge } from '../../shared/SlaBadge'
import {
  VendorJob,
  VendorSummary,
  VendorProfile,
  VendorNotification,
  fetchVendorSummary,
  fetchVendorProfile,
  fetchVendorJobs,
  fetchVendorJobDetail,
  fetchVendorNotifications,
  markVendorNotificationRead,
  apiAcceptJob,
  apiStartJob,
  apiAddNote,
  apiMarkDone,
} from '../../api/endpoints/vendor'

interface VendorPortalProps {
  user: { full_name: string; role: string }
  onNavigate: (page: string) => void
}

type TabType = 'new' | 'in_progress' | 'done' | 'notifications' | 'profile'

// ── Helpers ───────────────────────────────────────────────────────────────────

function priorityColor(priority?: string | null) {
  switch (priority) {
    case 'Critical': return 'bg-red-100 text-red-700'
    case 'High':     return 'bg-amber-100 text-amber-700'
    case 'Medium':   return 'bg-blue-100 text-blue-700'
    default:         return 'bg-slate-100 text-slate-600'
  }
}

function statusColor(status: string) {
  switch (status) {
    case 'Open':        return 'bg-amber-50 text-amber-700 ring-1 ring-amber-300'
    case 'In Progress': return 'bg-blue-50 text-blue-700 ring-1 ring-blue-300'
    case 'Done':        return 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-300'
    default:            return 'bg-slate-100 text-slate-600'
  }
}

function locationLabel(job: VendorJob) {
  return job.location_type === 'Flat'
    ? `${job.tower_name ? job.tower_name + ' — ' : ''}Flat ${job.flat_number}`
    : job.common_area_name ?? 'Common Area'
}

// ── Capacity Banner ───────────────────────────────────────────────────────────

function CapacityBanner({ summary }: { summary: VendorSummary }) {
  const pct = summary.capacity > 0
    ? Math.round((summary.active_load / summary.capacity) * 100)
    : 0
  const isFull = summary.active_load >= summary.capacity

  return (
    <div className={`rounded-xl border p-4 flex items-center gap-4 ${isFull ? 'border-red-200 bg-red-50' : 'border-slate-200 bg-white'}`}>
      <Briefcase className={`h-5 w-5 shrink-0 ${isFull ? 'text-red-500' : 'text-indigo-500'}`} />
      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-semibold text-slate-800">
            Current jobs{' '}
            <span className={isFull ? 'text-red-600' : 'text-indigo-600'}>
              {summary.active_load} of {summary.capacity}
            </span>
          </span>
          <span className="text-xs text-slate-500">{summary.done_this_month} done this month</span>
        </div>
        <div className="mt-1.5 h-1.5 w-full rounded-full bg-slate-200">
          <div
            className={`h-1.5 rounded-full transition-all ${isFull ? 'bg-red-500' : 'bg-indigo-500'}`}
            style={{ width: `${pct}%` }}
          />
        </div>
        {isFull && (
          <p className="mt-1 text-xs text-red-600 font-medium">
            You are at full capacity — complete a job to accept more.
          </p>
        )}
      </div>
    </div>
  )
}

// ── Job Card ──────────────────────────────────────────────────────────────────

function JobCard({ job, onClick }: { job: VendorJob; onClick: () => void }) {
  const dueAt = job.complaint_status === 'Reported' ? job.response_due_at : job.resolution_due_at

  return (
    <div
      onClick={onClick}
      className="group cursor-pointer rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-indigo-300 hover:shadow-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0 space-y-1.5">
          {/* Top row */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold text-slate-400">
              #{job.complaint_id}
            </span>
            <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${statusColor(job.role_status)}`}>
              {job.role_status}
            </span>
            {job.priority && (
              <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${priorityColor(job.priority)}`}>
                {job.priority}
              </span>
            )}
            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
              {job.category_name}
            </span>
            {job.urgent_flag && (
              <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-700">
                <Zap className="h-2.5 w-2.5 fill-red-600" /> URGENT
              </span>
            )}
            {job.reopen_count > 0 && (
              <span className="rounded-full bg-orange-100 px-2 py-0.5 text-[10px] font-bold text-orange-700">
                Rework ×{job.reopen_count}
              </span>
            )}
          </div>

          {/* Title / description */}
          <p className="text-sm font-semibold text-slate-900 truncate">
            {job.title || job.category_name}
          </p>
          <p className="text-xs text-slate-500 line-clamp-1">{job.description}</p>

          {/* Meta row */}
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
            <span className="flex items-center gap-1">
              <Briefcase className="h-3 w-3" /> {job.trade_name}
            </span>
            <span>•</span>
            <span className="flex items-center gap-1">
              <MapPin className="h-3 w-3" /> {locationLabel(job)}
            </span>
            {dueAt && job.role_status !== 'Done' && (
              <>
                <span>•</span>
                <SlaBadge dueAt={dueAt} labelPrefix="Due" />
              </>
            )}
          </div>
        </div>

        <ChevronRight className="h-4 w-4 shrink-0 text-slate-300 group-hover:text-indigo-500 mt-1 transition" />
      </div>
    </div>
  )
}

// ── Job Detail Modal ──────────────────────────────────────────────────────────

function JobDetailModal({
  jobId,
  onClose,
  onRefresh,
}: {
  jobId: number
  onClose: () => void
  onRefresh: () => void
}) {
  const [job, setJob] = useState<VendorJob | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [actionLoading, setActionLoading] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  // Form states
  const [noteText, setNoteText] = useState('')
  const [doneNote, setDoneNote] = useState('')
  const [doneAttachment, setDoneAttachment] = useState('')
  const [showNoteForm, setShowNoteForm] = useState(false)
  const [showDoneForm, setShowDoneForm] = useState(false)

  function showToast(msg: string) {
    setToast(msg)
    setTimeout(() => setToast(null), 4000)
  }

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchVendorJobDetail(jobId)
      setJob(data)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load job.')
    } finally {
      setLoading(false)
    }
  }, [jobId])

  useEffect(() => { load() }, [load])

  async function act(fn: () => Promise<{ message: string }>, successMsg?: string) {
    setActionLoading(true)
    try {
      const res = await fn()
      showToast(successMsg ?? res.message)
      await load()
      onRefresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed.')
    } finally {
      setActionLoading(false)
    }
  }

  if (loading) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
        <div className="rounded-2xl bg-white p-10 flex items-center gap-3">
          <RefreshCw className="h-5 w-5 animate-spin text-indigo-500" />
          <span className="text-sm text-slate-600">Loading job…</span>
        </div>
      </div>
    )
  }

  if (!job) return null

  const canAccept = job.role_status === 'Open' && job.complaint_status !== 'Closed'
  const canStart = job.role_status === 'In Progress' && !job.started_at && job.complaint_status !== 'Closed'
  const canNote = job.role_status === 'In Progress' && job.complaint_status !== 'Closed'
  const canDone = job.role_status === 'In Progress' && Boolean(job.started_at) && job.complaint_status !== 'Closed'
  const isDone = job.role_status === 'Done'

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 p-4"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="relative w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl bg-white shadow-xl">
        {/* Toast */}
        {toast && (
          <div className="sticky top-0 z-10 flex items-center gap-2 bg-emerald-600 px-4 py-2.5 text-sm font-medium text-white rounded-t-2xl">
            <CheckCircle2 className="h-4 w-4" /> {toast}
          </div>
        )}

        {/* Header */}
        <div className="flex items-start justify-between gap-3 p-5 border-b border-slate-100">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-mono text-xs font-bold text-slate-400">#{job.complaint_id}</span>
              <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${statusColor(job.role_status)}`}>
                {job.role_status}
              </span>
              {job.priority && (
                <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${priorityColor(job.priority)}`}>
                  {job.priority}
                </span>
              )}
              {job.urgent_flag && (
                <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 text-[11px] font-bold text-red-700">
                  <Zap className="h-3 w-3 fill-red-600" /> URGENT
                </span>
              )}
            </div>
            <h2 className="mt-1.5 text-base font-bold text-slate-900">{job.title || job.category_name}</h2>
          </div>
          <button
            onClick={onClose}
            className="shrink-0 rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600 transition"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-5 space-y-5">
          {/* Error */}
          {error && (
            <div className="flex items-center gap-2 rounded-xl bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
              <AlertCircle className="h-4 w-4 shrink-0" /> {error}
            </div>
          )}

          {/* Detail grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            {/* Description */}
            <div className="sm:col-span-2 rounded-xl bg-slate-50 p-4">
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-1">Description</p>
              <p className="text-slate-800">{job.description}</p>
            </div>

            {/* Trade */}
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <p className="text-xs text-slate-500 mb-0.5">Trade Required</p>
              <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                <Briefcase className="h-4 w-4 text-indigo-500" /> {job.trade_name}
              </div>
            </div>

            {/* Location */}
            <div className="rounded-xl border border-slate-200 bg-white p-3">
              <p className="text-xs text-slate-500 mb-0.5">Location</p>
              <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                <MapPin className="h-4 w-4 text-indigo-500" /> {locationLabel(job)}
              </div>
            </div>

            {/* Zone Manager */}
            {job.zm_name && (
              <div className="rounded-xl border border-slate-200 bg-white p-3">
                <p className="text-xs text-slate-500 mb-0.5">Zone Manager</p>
                <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                  <User className="h-4 w-4 text-indigo-500" /> {job.zm_name}
                </div>
              </div>
            )}

            {/* Resident name */}
            {job.resident_name && (
              <div className="rounded-xl border border-slate-200 bg-white p-3">
                <p className="text-xs text-slate-500 mb-0.5">Reported By</p>
                <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                  <User className="h-4 w-4 text-slate-400" /> {job.resident_name}
                </div>
              </div>
            )}

            {/* SLA */}
            {job.resolution_due_at && job.role_status !== 'Done' && (
              <div className="rounded-xl border border-slate-200 bg-white p-3">
                <p className="text-xs text-slate-500 mb-0.5">Resolution SLA</p>
                <SlaBadge dueAt={job.resolution_due_at} labelPrefix="Due" />
              </div>
            )}

            {/* Offer deadline */}
            {job.offer_due_at && job.role_status === 'Open' && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
                <p className="text-xs text-amber-700 font-medium mb-0.5">Must accept by</p>
                <SlaBadge dueAt={job.offer_due_at} labelPrefix="Offer expires" />
              </div>
            )}

            {/* Done note */}
            {isDone && job.done_note && (
              <div className="sm:col-span-2 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                <p className="text-xs font-semibold text-emerald-700 mb-1 uppercase tracking-wider">
                  Completion Note
                </p>
                <p className="text-sm text-emerald-900">{job.done_note}</p>
              </div>
            )}
          </div>

          {/* ── Action Buttons ── */}
          {!isDone && (
            <div className="flex flex-wrap gap-2 pt-1">
              {canAccept && (
                <button
                  onClick={() => act(() => apiAcceptJob(job.ticket_role_id), 'Job accepted!')}
                  disabled={actionLoading}
                  className="flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50 transition"
                >
                  <Check className="h-4 w-4" /> Accept Job
                </button>
              )}
              {canStart && (
                <button
                  onClick={() => act(() => apiStartJob(job.ticket_role_id), 'Work started!')}
                  disabled={actionLoading}
                  className="flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50 transition"
                >
                  <Play className="h-4 w-4" /> Start Work
                </button>
              )}
              {canNote && !showNoteForm && (
                <button
                  onClick={() => setShowNoteForm(true)}
                  className="flex items-center gap-1.5 rounded-xl border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 transition"
                >
                  <MessageSquare className="h-4 w-4" /> Add Note
                </button>
              )}
              {canDone && !showDoneForm && (
                <button
                  onClick={() => setShowDoneForm(true)}
                  className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 transition"
                >
                  <CheckCircle2 className="h-4 w-4" /> Mark Done
                </button>
              )}
            </div>
          )}

          {/* Add Note form */}
          {showNoteForm && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-3">
              <p className="text-sm font-semibold text-slate-700">Add Progress Note</p>
              <textarea
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
                placeholder="Describe what you've done or found…"
                rows={3}
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 resize-none"
              />
              <div className="flex gap-2">
                <button
                  onClick={async () => {
                    if (!noteText.trim()) return
                    await act(() => apiAddNote(job.ticket_role_id, noteText), 'Note added!')
                    setNoteText('')
                    setShowNoteForm(false)
                  }}
                  disabled={actionLoading || !noteText.trim()}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50 transition"
                >
                  Save Note
                </button>
                <button
                  onClick={() => { setShowNoteForm(false); setNoteText('') }}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Mark Done form */}
          {showDoneForm && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-3">
              <p className="text-sm font-semibold text-emerald-800">Mark Job Done</p>
              <div>
                <label className="text-xs font-medium text-slate-700">
                  Completion note <span className="text-red-500">*</span>
                </label>
                <textarea
                  value={doneNote}
                  onChange={(e) => setDoneNote(e.target.value)}
                  placeholder="Describe the work completed…"
                  rows={3}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 resize-none"
                />
              </div>
              <div>
                <label className="text-xs font-medium text-slate-700">After-photo URL (optional)</label>
                <input
                  type="text"
                  value={doneAttachment}
                  onChange={(e) => setDoneAttachment(e.target.value)}
                  placeholder="https://…"
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
                />
              </div>
              <div className="flex gap-2">
                <button
                  onClick={async () => {
                    if (!doneNote.trim()) return
                    await act(
                      () => apiMarkDone(job.ticket_role_id, doneNote, doneAttachment || undefined),
                      'Job marked done! Ticket moves to Under Review if all roles are complete.'
                    )
                    setDoneNote('')
                    setDoneAttachment('')
                    setShowDoneForm(false)
                  }}
                  disabled={actionLoading || !doneNote.trim()}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50 transition"
                >
                  Confirm Done
                </button>
                <button
                  onClick={() => { setShowDoneForm(false); setDoneNote(''); setDoneAttachment('') }}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Notes history */}
          {(job.notes ?? []).length > 0 && (
            <div>
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">
                Progress Notes
              </p>
              <div className="space-y-2">
                {(job.notes ?? []).map((n, i) => (
                  <div key={n.note_id ?? i} className="rounded-lg bg-slate-50 border border-slate-200 p-3">
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="text-xs font-semibold text-slate-700">{n.author_name}</span>
                      <span className="text-[11px] text-slate-400">
                        {new Date(n.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="text-sm text-slate-700">{n.note}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Photos / Attachments */}
          {(job.attachments ?? []).length > 0 && (
            <div>
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">
                Photos & Attachments ({(job.attachments ?? []).length})
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {(job.attachments ?? []).map((att) => (
                  <a
                    key={att.attachment_id}
                    href={att.file_ref}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50 p-3 hover:border-indigo-300 transition"
                  >
                    <ImageIcon className="h-4 w-4 text-indigo-500 shrink-0" />
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-indigo-700 truncate">
                        {att.caption || att.file_ref}
                      </p>
                      <p className="text-[11px] text-slate-400">
                        {new Date(att.uploaded_at).toLocaleString()}
                      </p>
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}

          {/* Ticket history */}
          {(job.history ?? []).length > 0 && (
            <div>
              <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">
                Ticket History
              </p>
              <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                {(job.history ?? []).map((h) => (
                  <div key={h.history_id} className="flex items-start gap-2 text-xs text-slate-600">
                    <span className="shrink-0 mt-0.5 h-1.5 w-1.5 rounded-full bg-indigo-400" />
                    <span>
                      <span className="font-semibold text-slate-800">{h.actor_role_name}</span>
                      {' — '}
                      {h.to_value}
                      {h.reason ? <span className="text-slate-400"> ({h.reason})</span> : null}
                      <span className="ml-1 text-slate-400">
                        · {new Date(h.occurred_at).toLocaleString()}
                      </span>
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

// ── Main Dashboard ────────────────────────────────────────────────────────────

export function VendorDashboard({ user, onNavigate }: VendorPortalProps) {
  const [activeTab, setActiveTab] = useState<TabType>('new')
  const [summary, setSummary] = useState<VendorSummary | null>(null)
  const [profile, setProfile] = useState<VendorProfile | null>(null)
  const [allJobs, setAllJobs] = useState<VendorJob[]>([])
  const [notifications, setNotifications] = useState<VendorNotification[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [s, p, j, notifs] = await Promise.all([
        fetchVendorSummary(),
        fetchVendorProfile(),
        fetchVendorJobs(),
        fetchVendorNotifications().catch(() => []),
      ])
      setSummary(s)
      setProfile(p)
      setAllJobs(j)
      setNotifications(notifs)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadAll() }, [loadAll])

  function handleLogout() {
    clearSession()
    onNavigate('login')
  }

  async function handleMarkNotifRead(notifId: number) {
    try {
      await markVendorNotificationRead(notifId)
      setNotifications((prev) =>
        prev.map((n) => (n.notification_id === notifId ? { ...n, read_at: new Date().toISOString() } : n))
      )
    } catch {
      // ignore non-critical mark-read error
    }
  }

  const newJobs = allJobs.filter(j => j.role_status === 'Open')
  const inProgressJobs = allJobs.filter(j => j.role_status === 'In Progress')
  const doneJobs = allJobs.filter(j => j.role_status === 'Done')
  const unreadCount = notifications.filter(n => !n.read_at).length

  const jobs =
    activeTab === 'new' ? newJobs :
    activeTab === 'in_progress' ? inProgressJobs :
    activeTab === 'done' ? doneJobs : []

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white shadow-xs">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Building2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-slate-900">Vendor Portal</span>
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-700/10">
                  Vendor
                </span>
              </div>
              <p className="text-xs text-slate-500">
                {profile?.company_name ?? user.full_name}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={loadAll}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-xs hover:bg-slate-50 transition"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 shadow-xs hover:border-red-200 hover:bg-red-50 hover:text-red-600 transition"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6 space-y-5">
        {/* Error */}
        {error && (
          <div className="flex items-center gap-2 rounded-xl bg-red-50 p-4 text-sm text-red-700 ring-1 ring-red-200">
            <AlertCircle className="h-4 w-4 shrink-0" /> {error}
          </div>
        )}

        {/* Capacity Banner */}
        {summary && <CapacityBanner summary={summary} />}

        {/* Tabs */}
        <div className="flex border-b border-slate-200 overflow-x-auto">
          {([
            { id: 'new',           label: 'New Offers',    icon: Clock,         count: newJobs.length },
            { id: 'in_progress',   label: 'In Progress',   icon: Play,          count: inProgressJobs.length },
            { id: 'done',          label: 'Done',          icon: CheckCircle2,  count: doneJobs.length },
            { id: 'notifications', label: 'Notifications', icon: Bell,          count: unreadCount },
            { id: 'profile',       label: 'My Profile',    icon: User,          count: null },
          ] as const).map(({ id, label, icon: Icon, count }) => (
            <button
              key={id}
              onClick={() => setActiveTab(id)}
              className={`flex items-center gap-1.5 whitespace-nowrap border-b-2 px-4 py-3 text-sm font-semibold transition ${
                activeTab === id
                  ? 'border-indigo-600 text-indigo-600'
                  : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
              {count !== null && count > 0 && (
                <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-xs text-indigo-700">
                  {count}
                </span>
              )}
            </button>
          ))}
        </div>

        {/* Tab content */}
        {activeTab === 'notifications' ? (
          <div className="space-y-3">
            {notifications.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
                <Bell className="mx-auto h-10 w-10 text-slate-300" />
                <p className="mt-3 text-sm font-semibold text-slate-700">No notifications yet.</p>
              </div>
            ) : (
              notifications.map((n) => (
                <div
                  key={n.notification_id}
                  onClick={() => !n.read_at && handleMarkNotifRead(n.notification_id)}
                  className={`rounded-xl border p-4 transition cursor-pointer ${
                    n.read_at
                      ? 'border-slate-200 bg-white text-slate-600'
                      : 'border-indigo-200 bg-indigo-50/50 text-slate-900'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-indigo-600">
                      {n.title || n.notification_type}
                    </span>
                    <span className="text-[11px] text-slate-400">
                      {new Date(n.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-1 text-sm">{n.message}</p>
                  {n.complaint_id && (
                    <p className="mt-1 text-xs text-slate-500">Complaint #{n.complaint_id}</p>
                  )}
                </div>
              ))
            )}
          </div>
        ) : activeTab !== 'profile' ? (
          <div className="space-y-3">
            {loading && jobs.length === 0 ? (
              <div className="flex h-48 items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white">
                <RefreshCw className="h-6 w-6 animate-spin text-slate-400" />
              </div>
            ) : jobs.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
                <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-400" />
                <p className="mt-3 text-sm font-semibold text-slate-700">
                  {activeTab === 'new'
                    ? 'No new job offers right now.'
                    : activeTab === 'in_progress'
                    ? 'No jobs in progress.'
                    : 'No completed jobs yet.'}
                </p>
              </div>
            ) : (
              jobs.map((job) => (
                <JobCard
                  key={job.ticket_role_id}
                  job={job}
                  onClick={() => setSelectedJobId(job.ticket_role_id)}
                />
              ))
            )}
          </div>
        ) : (
          /* Profile tab */
          profile ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 space-y-4">
              <h2 className="text-base font-bold text-slate-900">My Profile</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
                <div>
                  <p className="text-xs text-slate-500">Company</p>
                  <p className="font-semibold text-slate-900">{profile.company_name}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Name</p>
                  <p className="font-semibold text-slate-900">{profile.full_name}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Email</p>
                  <p className="font-semibold text-slate-900">{profile.email}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Trades</p>
                  <div className="flex flex-wrap gap-1 mt-0.5">
                    {profile.trade_names.map((t) => (
                      <span key={t} className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-700">
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Max Concurrent Jobs</p>
                  <p className="font-semibold text-slate-900">{profile.max_concurrent_jobs}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500">Status</p>
                  <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${profile.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'}`}>
                    {profile.is_active ? 'Active' : 'Deactivated'}
                  </span>
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 flex items-start gap-2">
                <Info className="h-4 w-4 text-slate-400 mt-0.5 shrink-0" />
                <p className="text-xs text-slate-500">
                  Profile details are managed by the General Manager. Contact your administrator to update capacity, trades, or status.
                </p>
              </div>
            </div>
          ) : (
            <div className="flex h-32 items-center justify-center rounded-xl border border-dashed border-slate-300">
              <RefreshCw className="h-5 w-5 animate-spin text-slate-400" />
            </div>
          )
        )}
      </main>

      {/* Detail Modal */}
      {selectedJobId !== null && (
        <JobDetailModal
          jobId={selectedJobId}
          onClose={() => setSelectedJobId(null)}
          onRefresh={loadAll}
        />
      )}
    </div>
  )
}
