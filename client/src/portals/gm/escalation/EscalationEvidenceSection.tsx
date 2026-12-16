import { History, Image as ImageIcon, MessageSquare, Scale, Wrench } from 'lucide-react'
import { GMEscalationDetail } from '../../../api/endpoints/gm'

export function EscalationEvidenceSection({ ticket }: { ticket: GMEscalationDetail }) {
  return (
    <>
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
    </>
  )
}
