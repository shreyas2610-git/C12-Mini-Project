import { ReactNode } from 'react'
import { Complaint } from '../../api/endpoints/zm'
import { AssignVendorsModal } from './AssignVendorsModal'
import { ZMModalType } from './useZMDashboard'
import { ZMTicketDetailModal } from './ZMTicketDetailModal'

interface ZMActionModalsProps {
  modalType: ZMModalType
  selectedTicket: Complaint | null
  actionLoading: boolean
  reworkReason: string
  sendBackCode: 'Wrong zone' | 'Not genuine'
  sendBackReason: string
  duplicateOriginalId: string
  disputeDecision: 'uphold' | 'reject'
  disputeReason: string
  escalateReason: string
  onReworkReasonChange: (val: string) => void
  onSendBackCodeChange: (val: 'Wrong zone' | 'Not genuine') => void
  onSendBackReasonChange: (val: string) => void
  onDuplicateOriginalIdChange: (val: string) => void
  onDisputeDecisionChange: (val: 'uphold' | 'reject') => void
  onDisputeReasonChange: (val: string) => void
  onEscalateReasonChange: (val: string) => void
  onClose: () => void
  onSetModalType: (type: ZMModalType) => void
  onOpenModal: (ticket: Complaint, type: Exclude<ZMModalType, null>) => void
  onConfirm: (ticket: Complaint) => void
  onAssigned: (complaintId: number) => void
  onTicketReload: () => void
  onVerifySubmit: () => void
  onReworkSubmit: () => void
  onSendBackSubmit: () => void
  onCloseDuplicateSubmit: () => void
  onDisputeSubmit: () => void
  onEscalateSubmit: () => void
}

function ModalShell({ children }: { children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl space-y-4">
        {children}
      </div>
    </div>
  )
}

export function ZMActionModals({
  modalType,
  selectedTicket,
  actionLoading,
  reworkReason,
  sendBackCode,
  sendBackReason,
  duplicateOriginalId,
  disputeDecision,
  disputeReason,
  escalateReason,
  onReworkReasonChange,
  onSendBackCodeChange,
  onSendBackReasonChange,
  onDuplicateOriginalIdChange,
  onDisputeDecisionChange,
  onDisputeReasonChange,
  onEscalateReasonChange,
  onClose,
  onSetModalType,
  onOpenModal,
  onConfirm,
  onAssigned,
  onTicketReload,
  onVerifySubmit,
  onReworkSubmit,
  onSendBackSubmit,
  onCloseDuplicateSubmit,
  onDisputeSubmit,
  onEscalateSubmit,
}: ZMActionModalsProps) {
  if (!selectedTicket || !modalType) return null

  if (modalType === 'detail') {
    return (
      <ZMTicketDetailModal
        ticket={selectedTicket}
        actionLoading={actionLoading}
        onClose={onClose}
        onConfirm={onConfirm}
        onOpenModal={onOpenModal}
      />
    )
  }

  if (modalType === 'assign') {
    return (
      <AssignVendorsModal
        ticket={selectedTicket}
        onClose={onClose}
        onAssigned={onAssigned}
        onTicketReload={onTicketReload}
        onEscalateRequested={() => onSetModalType('escalate')}
      />
    )
  }

  if (modalType === 'verify') {
    return (
      <ModalShell>
        <h3 className="text-base font-bold text-slate-900">Verify Completed Repair</h3>
        <p className="text-xs text-slate-500">
          Confirming this repair will move Ticket #{selectedTicket.complaint_id} to <strong>Under Review / Confirming</strong> and start the resident's 48-hour confirmation clock.
        </p>
        <div className="flex justify-end gap-2 pt-4 border-t border-slate-100">
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            onClick={onVerifySubmit}
            disabled={actionLoading}
            className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            {actionLoading ? 'Verifying...' : 'Verify Fix'}
          </button>
        </div>
      </ModalShell>
    )
  }

  if (modalType === 'rework') {
    return (
      <ModalShell>
        <h3 className="text-base font-bold text-slate-900">Order Rework from Vendor</h3>
        <p className="text-xs text-slate-500">
          Reopen count: <strong>{selectedTicket.reopen_count} / 2</strong>. If rework is ordered a 3rd time, the ticket will automatically escalate to the General Manager.
        </p>
        <textarea
          placeholder="Explain why the repair was inadequate and what needs to be fixed..."
          value={reworkReason}
          onChange={(e) => onReworkReasonChange(e.target.value)}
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
            onClick={onReworkSubmit}
            disabled={actionLoading}
            className="rounded-lg bg-amber-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
          >
            {actionLoading ? 'Submitting...' : 'Send Back for Rework'}
          </button>
        </div>
      </ModalShell>
    )
  }

  if (modalType === 'sendback') {
    return (
      <ModalShell>
        <h3 className="text-base font-bold text-slate-900">Send Back to Helpdesk Coordinator</h3>
        <div>
          <label className="block text-xs font-medium text-slate-700 mb-1">Reason Code</label>
          <select
            value={sendBackCode}
            onChange={(e) => onSendBackCodeChange(e.target.value as 'Wrong zone' | 'Not genuine')}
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
            onChange={(e) => onSendBackReasonChange(e.target.value)}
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
            onClick={onSendBackSubmit}
            disabled={actionLoading}
            className="rounded-lg bg-slate-800 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-900"
          >
            {actionLoading ? 'Sending...' : 'Confirm Send Back'}
          </button>
        </div>
      </ModalShell>
    )
  }

  if (modalType === 'duplicate') {
    return (
      <ModalShell>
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
            onChange={(e) => onDuplicateOriginalIdChange(e.target.value)}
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
            onClick={onCloseDuplicateSubmit}
            disabled={actionLoading}
            className="rounded-lg bg-slate-800 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-900"
          >
            {actionLoading ? 'Closing...' : 'Close as Duplicate'}
          </button>
        </div>
      </ModalShell>
    )
  }

  if (modalType === 'dispute') {
    return (
      <ModalShell>
        <h3 className="text-base font-bold text-slate-900">Decide Resident Dispute</h3>
        <div className="space-y-2">
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <input
              type="radio"
              name="dispute_decision"
              checked={disputeDecision === 'uphold'}
              onChange={() => onDisputeDecisionChange('uphold')}
            />
            Uphold Dispute (Reopen ticket to Triage on your desk)
          </label>
          <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
            <input
              type="radio"
              name="dispute_decision"
              checked={disputeDecision === 'reject'}
              onChange={() => onDisputeDecisionChange('reject')}
            />
            Reject Dispute (Confirm Closure)
          </label>
        </div>
        <textarea
          placeholder="Reason / Notes for dispute decision..."
          value={disputeReason}
          onChange={(e) => onDisputeReasonChange(e.target.value)}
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
            onClick={onDisputeSubmit}
            disabled={actionLoading}
            className="rounded-lg bg-purple-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-purple-700"
          >
            {actionLoading ? 'Saving...' : 'Submit Decision'}
          </button>
        </div>
      </ModalShell>
    )
  }

  return (
    <ModalShell>
      <h3 className="text-base font-bold text-slate-900">Escalate to General Manager</h3>
      <p className="text-xs text-slate-500">
        Transfers full authority for Complaint #{selectedTicket.complaint_id} to the GM's desk.
      </p>
      <textarea
        placeholder="Mandatory escalation reason..."
        value={escalateReason}
        onChange={(e) => onEscalateReasonChange(e.target.value)}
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
          onClick={onEscalateSubmit}
          disabled={actionLoading}
          className="rounded-lg bg-red-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-red-700"
        >
          {actionLoading ? 'Escalating...' : 'Escalate to GM'}
        </button>
      </div>
    </ModalShell>
  )
}
