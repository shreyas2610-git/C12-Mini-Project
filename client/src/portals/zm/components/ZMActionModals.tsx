import { useState } from 'react'
import { Complaint } from '../../../api/endpoints/zm'

interface VerifyModalProps {
  ticket: Complaint
  actionLoading: boolean
  onClose: () => void
  onSubmit: () => void
}

export function ZMVerifyModal({ ticket, actionLoading, onClose, onSubmit }: VerifyModalProps) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        <h3 className="text-base font-bold text-slate-900">Verify Completed Repair</h3>
        <p className="text-xs text-slate-500">
          Confirming this repair will move Ticket #{ticket.complaint_id} to <strong>Under Review / Confirming</strong> and start the resident's 48-hour confirmation clock.
        </p>
        <div className="flex justify-end gap-2 pt-4 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={onSubmit}
            disabled={actionLoading}
            className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            {actionLoading ? 'Verifying...' : 'Verify Fix'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface ReworkModalProps {
  ticket: Complaint
  actionLoading: boolean
  onClose: () => void
  onSubmit: (reason: string) => void
}

export function ZMReworkModal({ ticket, actionLoading, onClose, onSubmit }: ReworkModalProps) {
  const [reworkReason, setReworkReason] = useState('')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        <h3 className="text-base font-bold text-slate-900">Order Rework from Vendor</h3>
        <p className="text-xs text-slate-500">
          Reopen count: <strong>{ticket.reopen_count} / 2</strong>. If rework is ordered a 3rd time, the ticket will automatically escalate to the General Manager.
        </p>
        <textarea
          placeholder="Explain why the repair was inadequate and what needs to be fixed..."
          value={reworkReason}
          onChange={(e) => setReworkReason(e.target.value)}
          className="w-full h-24 rounded-lg border border-slate-200 p-2.5 text-xs text-slate-800 placeholder-slate-400 focus:border-indigo-500 focus:outline-hidden"
        />
        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={() => onSubmit(reworkReason)}
            disabled={actionLoading}
            className="rounded-lg bg-amber-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
          >
            {actionLoading ? 'Submitting...' : 'Send Back for Rework'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface SendBackModalProps {
  actionLoading: boolean
  onClose: () => void
  onSubmit: (code: 'Wrong zone' | 'Not genuine', reason: string) => void
}

export function ZMSendBackModal({ actionLoading, onClose, onSubmit }: SendBackModalProps) {
  const [sendBackCode, setSendBackCode] = useState<'Wrong zone' | 'Not genuine'>('Wrong zone')
  const [sendBackReason, setSendBackReason] = useState('')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        <h3 className="text-base font-bold text-slate-900">Send Back to Helpdesk Coordinator</h3>
        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">Reason Code</label>
          <select
            value={sendBackCode}
            onChange={(e) => setSendBackCode(e.target.value as 'Wrong zone' | 'Not genuine')}
            className="w-full rounded-lg border border-slate-200 p-2 text-xs font-medium text-slate-800"
          >
            <option value="Wrong zone">Wrong zone (belongs to another zone)</option>
            <option value="Not genuine">Not genuine (unclear or spurious report)</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">Details / Clarification</label>
          <textarea
            placeholder="Describe why this ticket is being returned..."
            value={sendBackReason}
            onChange={(e) => setSendBackReason(e.target.value)}
            className="w-full h-20 rounded-lg border border-slate-200 p-2 text-xs text-slate-800 placeholder-slate-400 focus:border-indigo-500 focus:outline-hidden"
          />
        </div>
        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={() => onSubmit(sendBackCode, sendBackReason)}
            disabled={actionLoading}
            className="rounded-lg bg-slate-800 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-900"
          >
            {actionLoading ? 'Sending...' : 'Confirm Send Back'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface CloseDuplicateModalProps {
  actionLoading: boolean
  onClose: () => void
  onSubmit: (originalId: string) => void
}

export function ZMCloseDuplicateModal({ actionLoading, onClose, onSubmit }: CloseDuplicateModalProps) {
  const [duplicateOriginalId, setDuplicateOriginalId] = useState('')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        <h3 className="text-base font-bold text-slate-900">Close as Duplicate</h3>
        <p className="text-xs text-slate-500">
          Link this report to the open original complaint currently being serviced.
        </p>
        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">Original Complaint ID</label>
          <input
            type="number"
            placeholder="e.g. 42"
            value={duplicateOriginalId}
            onChange={(e) => setDuplicateOriginalId(e.target.value)}
            className="w-full rounded-lg border border-slate-200 p-2 text-xs text-slate-800 focus:border-indigo-500 focus:outline-hidden"
          />
        </div>
        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={() => onSubmit(duplicateOriginalId)}
            disabled={actionLoading}
            className="rounded-lg bg-slate-800 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-900"
          >
            {actionLoading ? 'Closing...' : 'Close as Duplicate'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface DisputeModalProps {
  actionLoading: boolean
  onClose: () => void
  onSubmit: (decision: 'uphold' | 'reject', reason: string) => void
}

export function ZMDisputeModal({ actionLoading, onClose, onSubmit }: DisputeModalProps) {
  const [disputeDecision, setDisputeDecision] = useState<'uphold' | 'reject'>('uphold')
  const [disputeReason, setDisputeReason] = useState('')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        <h3 className="text-base font-bold text-slate-900">Decide Resident Dispute</h3>
        <div className="space-y-2">
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <input
              type="radio"
              name="dispute_decision"
              checked={disputeDecision === 'uphold'}
              onChange={() => setDisputeDecision('uphold')}
            />
            Uphold Dispute (Reopen ticket to Triage on your desk)
          </label>
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <input
              type="radio"
              name="dispute_decision"
              checked={disputeDecision === 'reject'}
              onChange={() => setDisputeDecision('reject')}
            />
            Reject Dispute (Confirm Closure)
          </label>
        </div>
        <textarea
          placeholder="Reason / Notes for dispute decision..."
          value={disputeReason}
          onChange={(e) => setDisputeReason(e.target.value)}
          className="w-full h-20 rounded-lg border border-slate-200 p-2 text-xs text-slate-800 focus:border-indigo-500 focus:outline-hidden"
        />
        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={() => onSubmit(disputeDecision, disputeReason)}
            disabled={actionLoading}
            className="rounded-lg bg-purple-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-purple-700"
          >
            {actionLoading ? 'Saving...' : 'Submit Decision'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface EscalateModalProps {
  ticket: Complaint
  actionLoading: boolean
  onClose: () => void
  onSubmit: (reason: string) => void
}

export function ZMEscalateModal({ ticket, actionLoading, onClose, onSubmit }: EscalateModalProps) {
  const [escalateReason, setEscalateReason] = useState('')

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        <h3 className="text-base font-bold text-slate-900">Escalate to General Manager</h3>
        <p className="text-xs text-slate-500">
          Transfers full authority for Complaint #{ticket.complaint_id} to the GM's desk.
        </p>
        <textarea
          placeholder="Mandatory escalation reason..."
          value={escalateReason}
          onChange={(e) => setEscalateReason(e.target.value)}
          className="w-full h-24 rounded-lg border border-slate-200 p-2.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-hidden"
        />
        <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={() => onSubmit(escalateReason)}
            disabled={actionLoading}
            className="rounded-lg bg-red-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-red-700"
          >
            {actionLoading ? 'Escalating...' : 'Escalate to GM'}
          </button>
        </div>
      </div>
    </div>
  )
}
