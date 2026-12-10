import { useState, useEffect, useCallback } from 'react'
import {
  X,
  AlertCircle,
  CheckCircle2,
  ShieldAlert,
  RotateCcw,
  CornerUpLeft,
  Wrench,
  FileEdit,
  Image as ImageIcon,
  MessageSquare,
  History,
  Scale,
  RefreshCw,
  MapPin,
  User,
} from 'lucide-react'
import { SlaBadge } from '../../shared/SlaBadge'
import {
  AdminTrade,
  AdminVendor,
  GMEscalationDetail,
  apiGMAddInternalNote,
  apiGMDisputeDecision,
  apiGMReassign,
  apiGMReopen,
  apiGMResolve,
  apiGMSendBack,
  fetchGMEscalationDetail,
} from '../../api/endpoints/gm'

interface EscalationDetailModalProps {
  complaintId: number
  vendors: AdminVendor[]
  trades: AdminTrade[]
  onClose: () => void
  onRefresh: () => void
}

type ActionMode = 'resolve' | 'sendback' | 'reassign' | 'personal' | 'reopen' | 'dispute' | null

export function EscalationDetailModal({
  complaintId,
  vendors,
  trades,
  onClose,
  onRefresh,
}: EscalationDetailModalProps) {
  const [ticket, setTicket] = useState<GMEscalationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [mode, setMode] = useState<ActionMode>(null)

  // Close form
  const [resolution, setResolution] = useState<'Resolved' | 'Invalid' | 'Duplicate' | 'Unresolved'>('Resolved')
  const [resolveNote, setResolveNote] = useState('')
  const [duplicateOf, setDuplicateOf] = useState('')

  // Send back form
  const [sendBackReason, setSendBackReason] = useState('')

  // Reassign form
  const [priority, setPriority] = useState<'Low' | 'Medium' | 'High' | 'Critical'>('High')
  const [dueAtLocal, setDueAtLocal] = useState('')
  const [reassignReason, setReassignReason] = useState('')
  const [roleAssignments, setRoleAssignments] = useState<Record<number, number>>({})
  const [extraTradeId, setExtraTradeId] = useState<string>('')

  // Handle personally form
  const [personalNote, setPersonalNote] = useState('')
  const [personalCloseRes, setPersonalCloseRes] = useState<'Resolved' | 'Unresolved' | 'Invalid'>('Resolved')

  // Reopen form
  const [reopenReason, setReopenReason] = useState('')

  // Dispute form
  const [disputeDecision, setDisputeDecision] = useState<'uphold' | 'reject'>('uphold')
  const [disputeReason, setDisputeReason] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchGMEscalationDetail(complaintId)
      setTicket(data)
      setPriority((data.priority as 'Low' | 'Medium' | 'High' | 'Critical') || 'High')
      const initialRoles: Record<number, number> = {}
      data.roles.forEach((r) => {
        if (r.vendor_id) {
          initialRoles[r.trade_id] = r.vendor_id
        } else {
          const match = vendors.find((v) => v.is_active && v.trade_ids.includes(r.trade_id))
          if (match) initialRoles[r.trade_id] = match.vendor_id
        }
      })
      setRoleAssignments(initialRoles)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load ticket detail.')
    } finally {
      setLoading(false)
    }
  }, [complaintId, vendors])

  useEffect(() => {
    load()
  }, [load])

  async function runAction(fn: () => Promise<GMEscalationDetail>, msg: string) {
    setSubmitting(true)
    setError(null)
    try {
      const updated = await fn()
      setTicket(updated)
      setToast(msg)
      setMode(null)
      onRefresh()
      setTimeout(() => setToast(null), 4000)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed.')
    } finally {
      setSubmitting(false)
    }
  }

  function addTradeToAssign() {
    const tid = Number(extraTradeId)
    if (!tid || roleAssignments[tid] !== undefined) return
    const firstActive = vendors.find((v) => v.is_active && v.trade_ids.includes(tid))
    setRoleAssignments((prev) => ({
      ...prev,
      [tid]: firstActive ? firstActive.vendor_id : 0,
    }))
    setExtraTradeId('')
  }

  if (loading && !ticket) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
        <div className="rounded-2xl bg-white p-8 flex items-center gap-3 shadow-xl">
          <RefreshCw className="h-5 w-5 animate-spin text-indigo-600" />
          <span className="text-sm text-slate-600">Loading escalated ticket…</span>
        </div>
      </div>
    )
  }

  if (!ticket) return null

  const isClosed = ticket.status === 'Closed'
  const isEscalatedDesk = !isClosed && (ticket.status === 'Escalated' || ticket.handler === 'GM')
  const canDecideDispute =
    ticket.status === 'Disputed' ||
    (ticket.status === 'Escalated' && (Boolean(ticket.disputed_at) || ticket.reopen_count >= 2))

  const locationStr =
    ticket.location_type === 'Flat'
      ? `${ticket.tower_name ?? 'Tower'} · Flat ${ticket.flat_number ?? '—'}`
      : ticket.common_area_name ?? 'Common Area'

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="relative w-full max-w-4xl max-h-[92vh] overflow-y-auto rounded-2xl bg-white shadow-2xl ring-1 ring-slate-200">
        {toast && (
          <div className="sticky top-0 z-20 flex items-center gap-2 bg-emerald-600 px-5 py-2.5 text-sm font-medium text-white">
            <CheckCircle2 className="h-4 w-4" /> {toast}
          </div>
        )}

        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-100 p-6">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-bold text-slate-400">#{ticket.complaint_id}</span>
              <span className="rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-bold text-rose-700">
                {ticket.status}{ticket.phase ? ` / ${ticket.phase}` : ''}
              </span>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                Handler: {ticket.handler}
              </span>
              {ticket.priority && (
                <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-bold text-amber-800">
                  {ticket.priority} · {ticket.priority_score} pts
                </span>
              )}
              {ticket.escalation_reasons.map((r) => (
                <span
                  key={r}
                  className="inline-flex items-center gap-1 rounded-full bg-purple-100 px-2.5 py-0.5 text-xs font-semibold text-purple-800"
                >
                  <ShieldAlert className="h-3 w-3" /> {r}
                </span>
              ))}
            </div>
            <h2 className="text-lg font-bold text-slate-900">
              {ticket.title || ticket.category_name}
            </h2>
          </div>

          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-6 space-y-6">
          {error && (
            <div className="flex items-center gap-2 rounded-xl bg-red-50 p-3.5 text-xs font-medium text-red-700 ring-1 ring-red-200">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Meta & Contact Summary */}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
            <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
              <span className="text-slate-400">Location & Zone</span>
              <p className="mt-1 font-semibold text-slate-900 flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5 text-indigo-500" /> {locationStr}
              </p>
              <span className="text-slate-500">{ticket.zone_name}</span>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
              <span className="text-slate-400">Resident</span>
              <p className="mt-1 font-semibold text-slate-900 flex items-center gap-1">
                <User className="h-3.5 w-3.5 text-slate-400" /> {ticket.resident_name || '—'}
              </p>
              <span className="text-slate-500">{ticket.resident_phone || ticket.resident_email || ''}</span>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
              <span className="text-slate-400">Zone Manager</span>
              <p className="mt-1 font-semibold text-slate-900">{ticket.zm_name || 'Unassigned'}</p>
              <span className="text-slate-500">
                Reopens: {ticket.reopen_count} · Send-backs: {ticket.send_back_count}
              </span>
            </div>
            <div className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
              <span className="text-slate-400">SLA Status (v{ticket.version})</span>
              <div className="mt-1">
                {ticket.resolution_due_at ? (
                  <SlaBadge dueAt={ticket.resolution_due_at} labelPrefix="Resolution" />
                ) : (
                  <SlaBadge dueAt={ticket.response_due_at ?? ticket.submitted_at} labelPrefix="Response" />
                )}
              </div>
            </div>
          </div>

          {/* Description */}
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-1.5">
              Complaint Description
            </h3>
            <p className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-sm text-slate-800 whitespace-pre-wrap">
              {ticket.description}
            </p>
          </div>

          {/* Part A Actions Bar */}
          <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-indigo-800">
                GM Escalation Actions (E5 Enforced)
              </span>
              <div className="flex flex-wrap gap-2">
                {isEscalatedDesk && (
                  <>
                    <button
                      onClick={() => setMode(mode === 'resolve' ? null : 'resolve')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Close
                    </button>
                    <button
                      onClick={() => setMode(mode === 'sendback' ? null : 'sendback')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
                    >
                      <CornerUpLeft className="h-3.5 w-3.5" /> Send Back to ZM
                    </button>
                    <button
                      onClick={() => setMode(mode === 'reassign' ? null : 'reassign')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                    >
                      <Wrench className="h-3.5 w-3.5" /> Reassign Vendor
                    </button>
                    <button
                      onClick={() => setMode(mode === 'personal' ? null : 'personal')}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <FileEdit className="h-3.5 w-3.5" /> Handle Personally
                    </button>
                  </>
                )}

                {canDecideDispute && (
                  <button
                    onClick={() => setMode(mode === 'dispute' ? null : 'dispute')}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-purple-700"
                  >
                    <Scale className="h-3.5 w-3.5" /> Decide Dispute
                  </button>
                )}

                {isClosed && ticket.within_reopen_window && (
                  <button
                    onClick={() => setMode(mode === 'reopen' ? null : 'reopen')}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                  >
                    <RotateCcw className="h-3.5 w-3.5" /> Reopen Closed Ticket
                  </button>
                )}
                {isClosed && !ticket.within_reopen_window && (
                  <span className="text-xs font-medium text-slate-500">
                    Closed — reopen window ({ticket.dispute_window_days} days) has expired.
                  </span>
                )}
              </div>
            </div>

            {/* Close Form */}
            {mode === 'resolve' && (
              <div className="rounded-xl border border-emerald-200 bg-white p-4 space-y-3">
                <p className="text-xs font-bold text-emerald-800">Close Escalated Complaint</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-medium text-slate-600">Resolution Outcome</label>
                    <select
                      value={resolution}
                      onChange={(e) => setResolution(e.target.value as any)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    >
                      <option value="Resolved">Resolved (Fixed)</option>
                      <option value="Unresolved">Unresolved</option>
                      <option value="Duplicate">Duplicate</option>
                      <option value="Invalid">Invalid</option>
                    </select>
                  </div>
                  {resolution === 'Duplicate' && (
                    <div>
                      <label className="text-xs font-medium text-slate-600">Original Complaint # (optional)</label>
                      <input
                        type="number"
                        min={1}
                        value={duplicateOf}
                        onChange={(e) => setDuplicateOf(e.target.value)}
                        placeholder="e.g. 24"
                        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                      />
                    </div>
                  )}
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-600">Resolution Note *</label>
                  <textarea
                    value={resolveNote}
                    onChange={(e) => setResolveNote(e.target.value)}
                    rows={2}
                    placeholder="Document final resolution findings…"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>
                <div className="flex gap-2">
                  <button
                    disabled={submitting || !resolveNote.trim()}
                    onClick={() =>
                      runAction(
                        () =>
                          apiGMResolve(ticket.complaint_id, {
                            resolution,
                            note: resolveNote,
                            version: ticket.version,
                            duplicate_of: duplicateOf ? Number(duplicateOf) : undefined,
                          }),
                        `Complaint #${ticket.complaint_id} closed as ${resolution}.`
                      )
                    }
                    className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    Confirm Close
                  </button>
                  <button
                    onClick={() => setMode(null)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Send Back to ZM Form */}
            {mode === 'sendback' && (
              <div className="rounded-xl border border-amber-200 bg-white p-4 space-y-3">
                <p className="text-xs font-bold text-amber-800">Send Back to Zone Manager (-&gt; Reported)</p>
                <textarea
                  value={sendBackReason}
                  onChange={(e) => setSendBackReason(e.target.value)}
                  rows={2}
                  placeholder="Instructions for the Zone Manager…"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <div className="flex gap-2">
                  <button
                    disabled={submitting || !sendBackReason.trim()}
                    onClick={() =>
                      runAction(
                        () =>
                          apiGMSendBack(ticket.complaint_id, {
                            reason: sendBackReason,
                            version: ticket.version,
                          }),
                        `Complaint #${ticket.complaint_id} sent back to Zone Manager.`
                      )
                    }
                    className="rounded-lg bg-amber-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-amber-700 disabled:opacity-50"
                  >
                    Send Back
                  </button>
                  <button
                    onClick={() => setMode(null)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Reassign Vendor Directly Form */}
            {mode === 'reassign' && (
              <div className="rounded-xl border border-indigo-200 bg-white p-4 space-y-3">
                <p className="text-xs font-bold text-indigo-800">
                  Reassign Vendor Directly (-&gt; In Progress, version #{ticket.version})
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-medium text-slate-600">Priority</label>
                    <select
                      value={priority}
                      onChange={(e) => setPriority(e.target.value as any)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    >
                      <option value="Low">Low</option>
                      <option value="Medium">Medium</option>
                      <option value="High">High</option>
                      <option value="Critical">Critical</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-xs font-medium text-slate-600">New SLA Due Time (optional)</label>
                    <input
                      type="datetime-local"
                      value={dueAtLocal}
                      onChange={(e) => setDueAtLocal(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                    />
                  </div>
                </div>

                <div className="space-y-2">
                  <label className="text-xs font-medium text-slate-600">Assigned Trade Roles</label>
                  {Object.entries(roleAssignments).map(([tIdStr, vId]) => {
                    const tId = Number(tIdStr)
                    const trade = trades.find((t) => t.trade_id === tId)
                    const matchingVendors = vendors.filter((v) => v.is_active && v.trade_ids.includes(tId))
                    return (
                      <div key={tId} className="flex items-center gap-2">
                        <span className="min-w-[140px] rounded-md bg-slate-100 px-2.5 py-1.5 text-xs font-semibold text-slate-700">
                          {trade?.name ?? `Trade #${tId}`}
                        </span>
                        <select
                          value={vId || ''}
                          onChange={(e) =>
                            setRoleAssignments((prev) => ({ ...prev, [tId]: Number(e.target.value) }))
                          }
                          className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                        >
                          <option value="">Select active vendor…</option>
                          {matchingVendors.map((v) => (
                            <option key={v.vendor_id} value={v.vendor_id} disabled={v.active_load >= v.max_concurrent_jobs}>
                              {v.company_name} ({v.active_load}/{v.max_concurrent_jobs} slots)
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={() =>
                            setRoleAssignments((prev) => {
                              const next = { ...prev }
                              delete next[tId]
                              return next
                            })
                          }
                          className="rounded-md px-2 py-1 text-xs text-red-600 hover:bg-red-50"
                        >
                          Remove
                        </button>
                      </div>
                    )
                  })}

                  <div className="flex items-center gap-2 pt-1">
                    <select
                      value={extraTradeId}
                      onChange={(e) => setExtraTradeId(e.target.value)}
                      className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                    >
                      <option value="">+ Add another trade role…</option>
                      {trades
                        .filter((t) => roleAssignments[t.trade_id] === undefined)
                        .map((t) => (
                          <option key={t.trade_id} value={t.trade_id}>{t.name}</option>
                        ))}
                    </select>
                    <button
                      type="button"
                      onClick={addTradeToAssign}
                      disabled={!extraTradeId}
                      className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 disabled:opacity-40"
                    >
                      Add Trade
                    </button>
                  </div>
                </div>

                <div>
                  <label className="text-xs font-medium text-slate-600">Reassignment Note</label>
                  <input
                    type="text"
                    value={reassignReason}
                    onChange={(e) => setReassignReason(e.target.value)}
                    placeholder="Reason for direct vendor reassignment…"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>

                <div className="flex gap-2">
                  <button
                    disabled={
                      submitting ||
                      Object.keys(roleAssignments).length === 0 ||
                      Object.values(roleAssignments).some((v) => !v)
                    }
                    onClick={() =>
                      runAction(
                        () =>
                          apiGMReassign(ticket.complaint_id, {
                            version: ticket.version,
                            priority,
                            roles: Object.entries(roleAssignments).map(([tId, vId]) => ({
                              trade_id: Number(tId),
                              vendor_id: vId,
                            })),
                            due_at: dueAtLocal ? new Date(dueAtLocal).toISOString() : undefined,
                            reason: reassignReason || undefined,
                          }),
                        `Complaint #${ticket.complaint_id} reassigned (→ In Progress).`
                      )
                    }
                    className="rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    Assign & Move to In Progress
                  </button>
                  <button
                    onClick={() => setMode(null)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Handle Personally Form */}
            {mode === 'personal' && (
              <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
                <p className="text-xs font-bold text-slate-800">
                  Handle Personally (Record Internal Note, then Close)
                </p>
                <textarea
                  value={personalNote}
                  onChange={(e) => setPersonalNote(e.target.value)}
                  rows={2}
                  placeholder="Enter GM internal handling note…"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    disabled={submitting || !personalNote.trim()}
                    onClick={() =>
                      runAction(
                        () =>
                          apiGMAddInternalNote(ticket.complaint_id, {
                            note: personalNote,
                            version: ticket.version,
                          }),
                        'Internal GM note logged.'
                      ).then(() => setPersonalNote(''))
                    }
                    className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-50"
                  >
                    Save Internal Note
                  </button>

                  <select
                    value={personalCloseRes}
                    onChange={(e) => setPersonalCloseRes(e.target.value as any)}
                    className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                  >
                    <option value="Resolved">Close as Resolved</option>
                    <option value="Unresolved">Close as Unresolved</option>
                    <option value="Invalid">Close as Invalid</option>
                  </select>
                  <button
                    disabled={submitting || !personalNote.trim()}
                    onClick={() =>
                      runAction(async () => {
                        const afterNote = await apiGMAddInternalNote(ticket.complaint_id, {
                          note: personalNote,
                          version: ticket.version,
                        })
                        return apiGMResolve(ticket.complaint_id, {
                          resolution: personalCloseRes,
                          note: personalNote,
                          version: afterNote.version,
                        })
                      }, `Internal note logged & ticket closed as ${personalCloseRes}.`)
                    }
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    Log Note & Close
                  </button>
                  <button
                    onClick={() => setMode(null)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Dispute Decision Form */}
            {mode === 'dispute' && (
              <div className="rounded-xl border border-purple-200 bg-white p-4 space-y-3">
                <p className="text-xs font-bold text-purple-800">
                  Dispute Decision (Uphold -&gt; Reported / Reject -&gt; Closed)
                </p>
                <div className="flex gap-3">
                  <label className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 cursor-pointer">
                    <input
                      type="radio"
                      checked={disputeDecision === 'uphold'}
                      onChange={() => setDisputeDecision('uphold')}
                    />
                    Uphold (-&gt; Reported to ZM)
                  </label>
                  <label className="flex items-center gap-1.5 text-xs font-semibold text-rose-700 cursor-pointer">
                    <input
                      type="radio"
                      checked={disputeDecision === 'reject'}
                      onChange={() => setDisputeDecision('reject')}
                    />
                    Reject (-&gt; Closed)
                  </label>
                </div>
                <textarea
                  value={disputeReason}
                  onChange={(e) => setDisputeReason(e.target.value)}
                  rows={2}
                  placeholder={disputeDecision === 'reject' ? 'Reason (required to reject)…' : 'Decision note (optional)…'}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <div className="flex gap-2">
                  <button
                    disabled={submitting || (disputeDecision === 'reject' && !disputeReason.trim())}
                    onClick={() =>
                      runAction(
                        () =>
                          apiGMDisputeDecision(ticket.complaint_id, {
                            decision: disputeDecision,
                            reason: disputeReason || undefined,
                            version: ticket.version,
                          }),
                        `Dispute ${disputeDecision === 'uphold' ? 'upheld (→ Reported)' : 'rejected (→ Closed)'}.`
                      )
                    }
                    className="rounded-lg bg-purple-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-purple-700 disabled:opacity-50"
                  >
                    Submit Decision
                  </button>
                  <button
                    onClick={() => setMode(null)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Reopen Form */}
            {mode === 'reopen' && (
              <div className="rounded-xl border border-rose-200 bg-white p-4 space-y-3">
                <p className="text-xs font-bold text-rose-800">
                  Reopen Closed Ticket (within {ticket.dispute_window_days}-day window)
                </p>
                <textarea
                  value={reopenReason}
                  onChange={(e) => setReopenReason(e.target.value)}
                  rows={2}
                  placeholder="Why is this closed complaint being reopened?"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
                <div className="flex gap-2">
                  <button
                    disabled={submitting || !reopenReason.trim()}
                    onClick={() =>
                      runAction(
                        () =>
                          apiGMReopen(ticket.complaint_id, {
                            reason: reopenReason,
                            version: ticket.version,
                          }),
                        `Complaint #${ticket.complaint_id} reopened to Escalated desk.`
                      )
                    }
                    className="rounded-lg bg-rose-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                  >
                    Reopen Complaint
                  </button>
                  <button
                    onClick={() => setMode(null)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Assigned Roles & Vendor Notes */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="rounded-xl border border-slate-200 p-4 space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <Wrench className="h-3.5 w-3.5 text-indigo-500" /> Assigned Trades & Vendors
              </h3>
              {ticket.roles.length === 0 ? (
                <p className="text-xs text-slate-400">No trade roles attached.</p>
              ) : (
                ticket.roles.map((r) => (
                  <div key={r.ticket_role_id} className="rounded-lg bg-slate-50 p-2.5 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-800">{r.trade_name}</span>
                      <span className="rounded-full bg-white px-2 py-0.5 text-[11px] font-semibold ring-1 ring-slate-200">
                        {r.role_status}
                      </span>
                    </div>
                    <p className="text-slate-500 mt-0.5">
                      Vendor: {r.company_name ? `${r.company_name} (${r.vendor_name ?? ''})` : 'Unassigned'}
                    </p>
                    {r.done_note && (
                      <p className="mt-1 text-emerald-700 bg-emerald-50 rounded p-1.5">
                        Completion Note: {r.done_note}
                      </p>
                    )}
                  </div>
                ))
              )}
            </div>

            <div className="rounded-xl border border-slate-200 p-4 space-y-2.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <MessageSquare className="h-3.5 w-3.5 text-indigo-500" /> Vendor Progress Notes ({ticket.vendor_notes.length})
              </h3>
              {ticket.vendor_notes.length === 0 ? (
                <p className="text-xs text-slate-400">No progress notes submitted yet.</p>
              ) : (
                <div className="space-y-2 max-h-48 overflow-y-auto">
                  {ticket.vendor_notes.map((n) => (
                    <div key={n.note_id} className="rounded-lg bg-slate-50 p-2.5 text-xs">
                      <div className="flex justify-between text-[11px] text-slate-400">
                        <span className="font-semibold text-slate-700">
                          {n.company_name || n.vendor_name} ({n.trade_name})
                        </span>
                        <span>{new Date(n.created_at).toLocaleString()}</span>
                      </div>
                      <p className="mt-1 text-slate-700">{n.note}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Photos & Attachments */}
          {ticket.attachments.length > 0 && (
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2 flex items-center gap-1.5">
                <ImageIcon className="h-3.5 w-3.5 text-indigo-500" /> Photos & Attachments ({ticket.attachments.length})
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {ticket.attachments.map((att) => (
                  <a
                    key={att.attachment_id}
                    href={att.file_ref}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50 p-3 hover:border-indigo-300"
                  >
                    <ImageIcon className="h-4 w-4 text-indigo-500 shrink-0" />
                    <div className="min-w-0 text-xs">
                      <p className="font-medium text-indigo-700 truncate">{att.caption || att.file_ref}</p>
                      <p className="text-[11px] text-slate-400">
                        {att.uploader_name} ({att.uploader_role}) · {new Date(att.uploaded_at).toLocaleString()}
                      </p>
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}

          {/* Disputes & Feedback */}
          {(ticket.disputes_and_feedback.length > 0 || ticket.clarification_question || ticket.resolution_note) && (
            <div className="rounded-xl border border-purple-200 bg-purple-50/40 p-4 space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-purple-800 flex items-center gap-1.5">
                <Scale className="h-3.5 w-3.5" /> Disputes & Feedback
              </h3>
              {ticket.resolution && (
                <p className="text-xs text-slate-700">
                  <strong>Resolution:</strong> {ticket.resolution}
                  {ticket.resolution_note ? ` — ${ticket.resolution_note}` : ''}
                </p>
              )}
              {ticket.clarification_question && (
                <p className="text-xs text-slate-700">
                  <strong>Clarification Q&A:</strong> {ticket.clarification_question}
                  {ticket.clarification_reply ? ` → Reply: ${ticket.clarification_reply}` : ' (Pending)'}
                </p>
              )}
              {ticket.disputes_and_feedback.map((d) => (
                <div key={d.history_id} className="rounded-lg bg-white p-2 text-xs border border-purple-100">
                  <span className="font-semibold text-purple-900">
                    {d.actor_name || d.actor_role_name} ({d.actor_role_name})
                  </span>
                  : {d.from_value ? `${d.from_value} → ` : ''}{d.to_value}
                  {d.reason ? ` — ${d.reason}` : ''}
                  <span className="ml-2 text-[11px] text-slate-400">
                    {new Date(d.occurred_at).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          )}

          {/* Full StatusHistory Timeline */}
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2 flex items-center gap-1.5">
              <History className="h-3.5 w-3.5 text-indigo-500" /> Full Status History ({ticket.history.length})
            </h3>
            <div className="space-y-1.5 max-h-60 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-3">
              {ticket.history.map((h) => (
                <div key={h.history_id} className="flex items-start gap-2 text-xs text-slate-700">
                  <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-indigo-500 shrink-0" />
                  <div>
                    <span className="font-semibold text-slate-900">
                      {h.actor_name || h.actor_role_name} ({h.actor_role_name})
                    </span>
                    {' · '}
                    <span className="font-mono text-[11px] text-slate-500">{h.event_type}</span>
                    {': '}
                    {h.from_value ? `${h.from_value} → ` : ''}
                    <strong>{h.to_value}</strong>
                    {h.reason ? <span className="text-slate-600"> — {h.reason}</span> : null}
                    <span className="ml-2 text-[11px] text-slate-400">
                      {new Date(h.occurred_at).toLocaleString()}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
