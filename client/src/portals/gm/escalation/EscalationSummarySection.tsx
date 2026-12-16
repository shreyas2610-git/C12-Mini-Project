import { MapPin, ShieldAlert, User, X } from 'lucide-react'
import { GMEscalationDetail } from '../../../api/endpoints/gm'
import { SlaBadge } from '../../../shared/SlaBadge'

interface EscalationSummarySectionProps {
  ticket: GMEscalationDetail
  onClose: () => void
}

export function EscalationModalHeader({ ticket, onClose }: EscalationSummarySectionProps) {
  return (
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
  )
}

export function EscalationTicketSummary({ ticket }: { ticket: GMEscalationDetail }) {
  const locationStr =
    ticket.location_type === 'Flat'
      ? `${ticket.tower_name ?? 'Tower'} · Flat ${ticket.flat_number ?? '—'}`
      : ticket.common_area_name ?? 'Common Area'

  return (
    <>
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

      <div>
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-1.5">
          Complaint Description
        </h3>
        <p className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-sm text-slate-800 whitespace-pre-wrap">
          {ticket.description}
        </p>
      </div>
    </>
  )
}
