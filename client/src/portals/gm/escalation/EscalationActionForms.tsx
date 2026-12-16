import {
  GMEscalationDetail,
  apiGMAddInternalNote,
  apiGMDisputeDecision,
  apiGMReopen,
  apiGMResolve,
  apiGMSendBack,
} from '../../../api/endpoints/gm'
import { EscalationActionMode } from './useEscalationDetail'

interface EscalationActionFormsProps {
  mode: EscalationActionMode
  ticket: GMEscalationDetail
  submitting: boolean
  resolution: 'Resolved' | 'Invalid' | 'Duplicate' | 'Unresolved'
  resolveNote: string
  duplicateOf: string
  sendBackReason: string
  personalNote: string
  personalCloseRes: 'Resolved' | 'Unresolved' | 'Invalid'
  disputeDecision: 'uphold' | 'reject'
  disputeReason: string
  reopenReason: string
  onResolutionChange: (val: 'Resolved' | 'Invalid' | 'Duplicate' | 'Unresolved') => void
  onResolveNoteChange: (val: string) => void
  onDuplicateOfChange: (val: string) => void
  onSendBackReasonChange: (val: string) => void
  onPersonalNoteChange: (val: string) => void
  onPersonalCloseResChange: (val: 'Resolved' | 'Unresolved' | 'Invalid') => void
  onDisputeDecisionChange: (val: 'uphold' | 'reject') => void
  onDisputeReasonChange: (val: string) => void
  onReopenReasonChange: (val: string) => void
  onRunAction: (fn: () => Promise<GMEscalationDetail>, msg: string) => Promise<void>
  onCancel: () => void
}

export function EscalationActionForms({
  mode,
  ticket,
  submitting,
  resolution,
  resolveNote,
  duplicateOf,
  sendBackReason,
  personalNote,
  personalCloseRes,
  disputeDecision,
  disputeReason,
  reopenReason,
  onResolutionChange,
  onResolveNoteChange,
  onDuplicateOfChange,
  onSendBackReasonChange,
  onPersonalNoteChange,
  onPersonalCloseResChange,
  onDisputeDecisionChange,
  onDisputeReasonChange,
  onReopenReasonChange,
  onRunAction,
  onCancel,
}: EscalationActionFormsProps) {
  if (mode === 'resolve') {
    return (
      <div className="rounded-xl border border-emerald-200 bg-white p-4 space-y-3">
        <p className="text-xs font-bold text-emerald-800">Close Escalated Complaint</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="text-xs font-medium text-slate-600">Resolution Outcome</label>
            <select
              value={resolution}
              onChange={(e) => onResolutionChange(e.target.value as 'Resolved' | 'Invalid' | 'Duplicate' | 'Unresolved')}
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
                onChange={(e) => onDuplicateOfChange(e.target.value)}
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
            onChange={(e) => onResolveNoteChange(e.target.value)}
            rows={2}
            placeholder="Document final resolution findings…"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
        </div>
        <div className="flex gap-2">
          <button
            disabled={submitting || !resolveNote.trim()}
            onClick={() =>
              onRunAction(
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
            onClick={onCancel}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
          >
            Cancel
          </button>
        </div>
      </div>
    )
  }

  if (mode === 'sendback') {
    return (
      <div className="rounded-xl border border-amber-200 bg-white p-4 space-y-3">
        <p className="text-xs font-bold text-amber-800">Send Back to Zone Manager (-&gt; Reported)</p>
        <textarea
          value={sendBackReason}
          onChange={(e) => onSendBackReasonChange(e.target.value)}
          rows={2}
          placeholder="Instructions for the Zone Manager…"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
        />
        <div className="flex gap-2">
          <button
            disabled={submitting || !sendBackReason.trim()}
            onClick={() =>
              onRunAction(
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
            onClick={onCancel}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
          >
            Cancel
          </button>
        </div>
      </div>
    )
  }

  if (mode === 'personal') {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <p className="text-xs font-bold text-slate-800">
          Handle Personally (Record Internal Note, then Close)
        </p>
        <textarea
          value={personalNote}
          onChange={(e) => onPersonalNoteChange(e.target.value)}
          rows={2}
          placeholder="Enter GM internal handling note…"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={submitting || !personalNote.trim()}
            onClick={() =>
              onRunAction(
                () =>
                  apiGMAddInternalNote(ticket.complaint_id, {
                    note: personalNote,
                    version: ticket.version,
                  }),
                'Internal GM note logged.'
              ).then(() => onPersonalNoteChange(''))
            }
            className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-900 disabled:opacity-50"
          >
            Save Internal Note
          </button>

          <select
            value={personalCloseRes}
            onChange={(e) => onPersonalCloseResChange(e.target.value as 'Resolved' | 'Unresolved' | 'Invalid')}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
          >
            <option value="Resolved">Close as Resolved</option>
            <option value="Unresolved">Close as Unresolved</option>
            <option value="Invalid">Close as Invalid</option>
          </select>
          <button
            disabled={submitting || !personalNote.trim()}
            onClick={() =>
              onRunAction(async () => {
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
            onClick={onCancel}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
          >
            Cancel
          </button>
        </div>
      </div>
    )
  }

  if (mode === 'dispute') {
    return (
      <div className="rounded-xl border border-purple-200 bg-white p-4 space-y-3">
        <p className="text-xs font-bold text-purple-800">
          Dispute Decision (Uphold -&gt; Reported / Reject -&gt; Closed)
        </p>
        <div className="flex gap-3">
          <label className="flex items-center gap-1.5 text-xs font-semibold text-emerald-700 cursor-pointer">
            <input
              type="radio"
              checked={disputeDecision === 'uphold'}
              onChange={() => onDisputeDecisionChange('uphold')}
            />
            Uphold (-&gt; Reported to ZM)
          </label>
          <label className="flex items-center gap-1.5 text-xs font-semibold text-rose-700 cursor-pointer">
            <input
              type="radio"
              checked={disputeDecision === 'reject'}
              onChange={() => onDisputeDecisionChange('reject')}
            />
            Reject (-&gt; Closed)
          </label>
        </div>
        <textarea
          value={disputeReason}
          onChange={(e) => onDisputeReasonChange(e.target.value)}
          rows={2}
          placeholder={disputeDecision === 'reject' ? 'Reason (required to reject)…' : 'Decision note (optional)…'}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
        />
        <div className="flex gap-2">
          <button
            disabled={submitting || (disputeDecision === 'reject' && !disputeReason.trim())}
            onClick={() =>
              onRunAction(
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
            onClick={onCancel}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
          >
            Cancel
          </button>
        </div>
      </div>
    )
  }

  if (mode === 'reopen') {
    return (
      <div className="rounded-xl border border-rose-200 bg-white p-4 space-y-3">
        <p className="text-xs font-bold text-rose-800">
          Reopen Closed Ticket (within {ticket.dispute_window_days}-day window)
        </p>
        <textarea
          value={reopenReason}
          onChange={(e) => onReopenReasonChange(e.target.value)}
          rows={2}
          placeholder="Why is this closed complaint being reopened?"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
        />
        <div className="flex gap-2">
          <button
            disabled={submitting || !reopenReason.trim()}
            onClick={() =>
              onRunAction(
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
            onClick={onCancel}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
          >
            Cancel
          </button>
        </div>
      </div>
    )
  }

  return null
}
