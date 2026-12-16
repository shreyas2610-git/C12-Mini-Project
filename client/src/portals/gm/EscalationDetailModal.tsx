import { AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react'
import { AdminTrade, AdminVendor } from '../../api/endpoints/gm'
import { useEscalationDetail } from './escalation/useEscalationDetail'
import {
  EscalationModalHeader,
  EscalationTicketSummary,
} from './escalation/EscalationSummarySection'
import { EscalationActionsBar } from './escalation/EscalationActionsBar'
import { EscalationEvidenceSection } from './escalation/EscalationEvidenceSection'

interface EscalationDetailModalProps {
  complaintId: number
  vendors: AdminVendor[]
  trades: AdminTrade[]
  onClose: () => void
  onRefresh: () => void
}

export function EscalationDetailModal({
  complaintId,
  vendors,
  trades,
  onClose,
  onRefresh,
}: EscalationDetailModalProps) {
  const state = useEscalationDetail(complaintId, vendors, onRefresh)

  if (state.loading && !state.ticket) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
        <div className="rounded-2xl bg-white p-8 flex items-center gap-3 shadow-xl">
          <RefreshCw className="h-5 w-5 animate-spin text-indigo-600" />
          <span className="text-sm text-slate-600">Loading escalated ticket…</span>
        </div>
      </div>
    )
  }

  if (!state.ticket) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="relative w-full max-w-4xl max-h-[92vh] overflow-y-auto rounded-2xl bg-white shadow-2xl ring-1 ring-slate-200">
        {state.toast && (
          <div className="sticky top-0 z-20 flex items-center gap-2 bg-emerald-600 px-5 py-2.5 text-sm font-medium text-white">
            <CheckCircle2 className="h-4 w-4" /> {state.toast}
          </div>
        )}

        <EscalationModalHeader ticket={state.ticket} onClose={onClose} />

        <div className="p-6 space-y-6">
          {state.error && (
            <div className="flex items-center gap-2 rounded-xl bg-red-50 p-3.5 text-xs font-medium text-red-700 ring-1 ring-red-200">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{state.error}</span>
            </div>
          )}

          <EscalationTicketSummary ticket={state.ticket} />

          <EscalationActionsBar
            ticket={state.ticket}
            vendors={vendors}
            trades={trades}
            state={state}
          />

          <EscalationEvidenceSection ticket={state.ticket} />
        </div>
      </div>
    </div>
  )
}
