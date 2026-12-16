import { Dispatch, SetStateAction } from 'react'
import { AdminTrade, AdminVendor, GMEscalationDetail, apiGMReassign } from '../../../api/endpoints/gm'

interface EscalationReassignFormProps {
  ticket: GMEscalationDetail
  vendors: AdminVendor[]
  trades: AdminTrade[]
  submitting: boolean
  priority: 'Low' | 'Medium' | 'High' | 'Critical'
  dueAtLocal: string
  reassignReason: string
  roleAssignments: Record<number, number>
  extraTradeId: string
  onPriorityChange: (val: 'Low' | 'Medium' | 'High' | 'Critical') => void
  onDueAtLocalChange: (val: string) => void
  onReassignReasonChange: (val: string) => void
  onRoleAssignmentsChange: Dispatch<SetStateAction<Record<number, number>>>
  onExtraTradeIdChange: (val: string) => void
  onAddTrade: () => void
  onRunAction: (fn: () => Promise<GMEscalationDetail>, msg: string) => Promise<void>
  onCancel: () => void
}

export function EscalationReassignForm({
  ticket,
  vendors,
  trades,
  submitting,
  priority,
  dueAtLocal,
  reassignReason,
  roleAssignments,
  extraTradeId,
  onPriorityChange,
  onDueAtLocalChange,
  onReassignReasonChange,
  onRoleAssignmentsChange,
  onExtraTradeIdChange,
  onAddTrade,
  onRunAction,
  onCancel,
}: EscalationReassignFormProps) {
  return (
    <div className="rounded-xl border border-indigo-200 bg-white p-4 space-y-3">
      <p className="text-xs font-bold text-indigo-800">
        Reassign Vendor Directly (-&gt; In Progress, version #{ticket.version})
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="text-xs font-medium text-slate-600">Priority</label>
          <select
            value={priority}
            onChange={(e) => onPriorityChange(e.target.value as 'Low' | 'Medium' | 'High' | 'Critical')}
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
            onChange={(e) => onDueAtLocalChange(e.target.value)}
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
                  onRoleAssignmentsChange((prev) => ({ ...prev, [tId]: Number(e.target.value) }))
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
                  onRoleAssignmentsChange((prev) => {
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
            onChange={(e) => onExtraTradeIdChange(e.target.value)}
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
            onClick={onAddTrade}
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
          onChange={(e) => onReassignReasonChange(e.target.value)}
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
            onRunAction(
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
          onClick={onCancel}
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600"
        >
          Cancel
        </button>
      </div>
    </div>
  )
}
