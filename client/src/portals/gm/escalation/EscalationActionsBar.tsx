import {
  CheckCircle2,
  CornerUpLeft,
  FileEdit,
  RotateCcw,
  Scale,
  Wrench,
} from 'lucide-react'
import { AdminTrade, AdminVendor, GMEscalationDetail } from '../../../api/endpoints/gm'
import { EscalationActionForms } from './EscalationActionForms'
import { EscalationReassignForm } from './EscalationReassignForm'
import { useEscalationDetail } from './useEscalationDetail'

interface EscalationActionsBarProps {
  ticket: GMEscalationDetail
  vendors: AdminVendor[]
  trades: AdminTrade[]
  state: ReturnType<typeof useEscalationDetail>
}

export function EscalationActionsBar({
  ticket,
  vendors,
  trades,
  state,
}: EscalationActionsBarProps) {
  const isClosed = ticket.status === 'Closed'
  const isEscalatedDesk = !isClosed && (ticket.status === 'Escalated' || ticket.handler === 'GM')
  const canDecideDispute =
    ticket.status === 'Disputed' ||
    (ticket.status === 'Escalated' && (Boolean(ticket.disputed_at) || ticket.reopen_count >= 2))

  return (
    <div className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-bold uppercase tracking-wider text-indigo-800">
          GM Escalation Actions (E5 Enforced)
        </span>
        <div className="flex flex-wrap gap-2">
          {isEscalatedDesk && (
            <>
              <button
                onClick={() => state.setMode(state.mode === 'resolve' ? null : 'resolve')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                <CheckCircle2 className="h-3.5 w-3.5" /> Close
              </button>
              <button
                onClick={() => state.setMode(state.mode === 'sendback' ? null : 'sendback')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
              >
                <CornerUpLeft className="h-3.5 w-3.5" /> Send Back to ZM
              </button>
              <button
                onClick={() => state.setMode(state.mode === 'reassign' ? null : 'reassign')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                <Wrench className="h-3.5 w-3.5" /> Reassign Vendor
              </button>
              <button
                onClick={() => state.setMode(state.mode === 'personal' ? null : 'personal')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <FileEdit className="h-3.5 w-3.5" /> Handle Personally
              </button>
            </>
          )}

          {canDecideDispute && (
            <button
              onClick={() => state.setMode(state.mode === 'dispute' ? null : 'dispute')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-purple-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-purple-700"
            >
              <Scale className="h-3.5 w-3.5" /> Decide Dispute
            </button>
          )}

          {isClosed && ticket.within_reopen_window && (
            <button
              onClick={() => state.setMode(state.mode === 'reopen' ? null : 'reopen')}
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

      {state.mode === 'reassign' ? (
        <EscalationReassignForm
          ticket={ticket}
          vendors={vendors}
          trades={trades}
          submitting={state.submitting}
          priority={state.priority}
          dueAtLocal={state.dueAtLocal}
          reassignReason={state.reassignReason}
          roleAssignments={state.roleAssignments}
          extraTradeId={state.extraTradeId}
          onPriorityChange={state.setPriority}
          onDueAtLocalChange={state.setDueAtLocal}
          onReassignReasonChange={state.setReassignReason}
          onRoleAssignmentsChange={state.setRoleAssignments}
          onExtraTradeIdChange={state.setExtraTradeId}
          onAddTrade={state.addTradeToAssign}
          onRunAction={state.runAction}
          onCancel={() => state.setMode(null)}
        />
      ) : (
        <EscalationActionForms
          mode={state.mode}
          ticket={ticket}
          submitting={state.submitting}
          resolution={state.resolution}
          resolveNote={state.resolveNote}
          duplicateOf={state.duplicateOf}
          sendBackReason={state.sendBackReason}
          personalNote={state.personalNote}
          personalCloseRes={state.personalCloseRes}
          disputeDecision={state.disputeDecision}
          disputeReason={state.disputeReason}
          reopenReason={state.reopenReason}
          onResolutionChange={state.setResolution}
          onResolveNoteChange={state.setResolveNote}
          onDuplicateOfChange={state.setDuplicateOf}
          onSendBackReasonChange={state.setSendBackReason}
          onPersonalNoteChange={state.setPersonalNote}
          onPersonalCloseResChange={state.setPersonalCloseRes}
          onDisputeDecisionChange={state.setDisputeDecision}
          onDisputeReasonChange={state.setDisputeReason}
          onReopenReasonChange={state.setReopenReason}
          onRunAction={state.runAction}
          onCancel={() => state.setMode(null)}
        />
      )}
    </div>
  )
}
