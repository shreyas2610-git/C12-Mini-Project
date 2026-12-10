import { useState, useEffect, useCallback } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Plus,
  RefreshCw,
  ShieldAlert,
  Wrench,
  X,
} from 'lucide-react'
import {
  Complaint,
  EligibleVendorsResponse,
  TradeLookup,
  ZmApiError,
  apiAddTicketRole,
  apiAssignVendors,
  fetchAvailableTrades,
  fetchEligibleVendors,
} from '../../api/endpoints/zm'

interface AssignVendorsModalProps {
  ticket: Complaint
  onClose: () => void
  onAssigned: (complaintId: number) => void
  onTicketReload: () => void
  onEscalateRequested: () => void
}

export function AssignVendorsModal({
  ticket,
  onClose,
  onAssigned,
  onTicketReload,
  onEscalateRequested,
}: AssignVendorsModalProps) {
  const [data, setData] = useState<EligibleVendorsResponse | null>(null)
  const [allTrades, setAllTrades] = useState<TradeLookup[]>([])
  const [priority, setPriority] = useState<string>(ticket.priority || ticket.category_severity || 'Medium')
  const [selectedByRole, setSelectedByRole] = useState<Record<number, number>>({})
  const [newTradeId, setNewTradeId] = useState<string>('')

  const [loading, setLoading] = useState(true)
  const [addingTrade, setAddingTrade] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const loadEligible = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [eligible, trades] = await Promise.all([
        fetchEligibleVendors(ticket.complaint_id),
        fetchAvailableTrades(),
      ])
      setData(eligible)
      setAllTrades(trades)
      if (eligible.priority) {
        setPriority(eligible.priority)
      }
      setSelectedByRole((prev) => {
        const next: Record<number, number> = {}
        for (const role of eligible.roles) {
          const validIds = new Set(role.vendors.filter((v) => !v.is_full).map((v) => v.vendor_id))
          if (prev[role.ticket_role_id] && validIds.has(prev[role.ticket_role_id])) {
            next[role.ticket_role_id] = prev[role.ticket_role_id]
          } else if (role.assigned_vendor_id && validIds.has(role.assigned_vendor_id)) {
            next[role.ticket_role_id] = role.assigned_vendor_id
          }
        }
        return next
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load eligible vendors')
    } finally {
      setLoading(false)
    }
  }, [ticket.complaint_id])

  useEffect(() => {
    loadEligible()
  }, [loadEligible])

  async function handleAddTrade() {
    if (!newTradeId) return
    setAddingTrade(true)
    setError(null)
    try {
      await apiAddTicketRole(ticket.complaint_id, Number(newTradeId))
      setNewTradeId('')
      await loadEligible()
      onTicketReload()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add trade role')
    } finally {
      setAddingTrade(false)
    }
  }

  async function handleSubmit() {
    if (!data || data.roles.length === 0) return

    const missing = data.roles.find((r) => !selectedByRole[r.ticket_role_id])
    if (missing) {
      setError(`Please select an available vendor for ${missing.trade_name}.`)
      return
    }

    setSubmitting(true)
    setError(null)
    try {
      const rolesPayload = data.roles.map((r) => ({
        ticket_role_id: r.ticket_role_id,
        trade_id: r.trade_id,
        vendor_id: selectedByRole[r.ticket_role_id],
      }))
      await apiAssignVendors(ticket.complaint_id, data.version, priority, rolesPayload)
      onAssigned(ticket.complaint_id)
    } catch (err) {
      if (err instanceof ZmApiError) {
        setError(err.message)
        if (err.status === 409) {
          onTicketReload()
          await loadEligible()
        } else if (err.status === 422 && err.reason === 'vendor_not_eligible') {
          await loadEligible()
        }
      } else {
        setError(err instanceof Error ? err.message : 'Assignment failed')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const assignedTradeIds = new Set((data?.roles ?? []).map((r) => r.trade_id))
  const addableTrades = allTrades.filter((t) => !assignedTradeIds.has(t.trade_id))

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl bg-white p-6 shadow-xl space-y-5">
        <div className="flex items-start justify-between border-b border-slate-100 pb-3">
          <div>
            <span className="font-mono text-xs font-bold text-slate-400">
              Complaint #{ticket.complaint_id} {data ? `· v${data.version}` : ''}
            </span>
            <h3 className="text-base font-bold text-slate-900">
              Assign Eligible Vendors — {data?.category_name || ticket.category_name}
            </h3>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="flex items-start gap-2 rounded-xl bg-red-50 p-3 text-xs font-medium text-red-700 ring-1 ring-red-200">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {loading && !data ? (
          <div className="flex items-center justify-center gap-2 py-12 text-xs text-slate-500">
            <RefreshCw className="h-4 w-4 animate-spin text-indigo-500" />
            <span>Loading eligible vendors…</span>
          </div>
        ) : data?.handled_by_gm ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-center space-y-3">
            <ShieldAlert className="mx-auto h-8 w-8 text-amber-600" />
            <p className="text-sm font-semibold text-amber-900">
              This category is handled by the GM
            </p>
            <p className="text-xs text-amber-700">
              Sensitive or un-traded categories cannot be assigned directly by the Zone Manager.
            </p>
            <div className="flex justify-center gap-2 pt-1">
              <button
                onClick={onClose}
                className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                onClick={onEscalateRequested}
                className="rounded-lg bg-red-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-red-700"
              >
                Escalate
              </button>
            </div>
          </div>
        ) : data && (
          <>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Set Priority</label>
              <select
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
                className="w-full rounded-lg border border-slate-200 p-2 text-xs font-medium text-slate-800"
              >
                <option value="Low">Low (168h SLA)</option>
                <option value="Medium">Medium (72h SLA)</option>
                <option value="High">High (48h SLA)</option>
                <option value="Critical">Critical (24h SLA - 2h vendor reply)</option>
              </select>
            </div>

            {data.roles.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 p-6 text-center text-xs text-slate-500">
                No trade roles on this ticket yet. Add a trade below or escalate to the GM.
              </div>
            ) : (
              <div className="space-y-4">
                {data.roles.map((role) => (
                  <div
                    key={role.ticket_role_id}
                    className="rounded-xl border border-slate-200 bg-slate-50/50 p-4 space-y-2.5"
                  >
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
                        <Wrench className="h-3.5 w-3.5 text-indigo-600" />
                        {role.trade_name}: choose a vendor
                      </h4>
                      <span className="text-[11px] text-slate-400">
                        {role.vendors.length} active vendor{role.vendors.length === 1 ? '' : 's'}
                      </span>
                    </div>

                    {role.vendors.length === 0 ? (
                      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 flex items-center justify-between gap-3">
                        <div className="flex items-center gap-2 text-xs text-amber-900">
                          <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                          <span>No active vendor for {role.trade_name}. Add one or escalate to the GM</span>
                        </div>
                        <button
                          type="button"
                          onClick={onEscalateRequested}
                          className="shrink-0 rounded-lg bg-red-600 px-3 py-1 text-xs font-semibold text-white hover:bg-red-700"
                        >
                          Escalate
                        </button>
                      </div>
                    ) : (
                      <div className="space-y-1.5">
                        {role.vendors.map((v) => {
                          const isChecked = selectedByRole[role.ticket_role_id] === v.vendor_id
                          return (
                            <label
                              key={v.vendor_id}
                              className={`flex items-center justify-between gap-3 rounded-lg border p-2.5 text-xs transition ${
                                v.is_full
                                  ? 'cursor-not-allowed border-slate-200 bg-slate-100 text-slate-400 opacity-75'
                                  : isChecked
                                    ? 'cursor-pointer border-indigo-500 bg-indigo-50/60 ring-1 ring-indigo-500'
                                    : 'cursor-pointer border-slate-200 bg-white hover:border-indigo-300'
                              }`}
                            >
                              <div className="flex items-start gap-2.5 min-w-0">
                                <input
                                  type="radio"
                                  name={`role_${role.ticket_role_id}`}
                                  checked={isChecked}
                                  disabled={v.is_full}
                                  onChange={() =>
                                    setSelectedByRole((prev) => ({
                                      ...prev,
                                      [role.ticket_role_id]: v.vendor_id,
                                    }))
                                  }
                                  className="mt-0.5 text-indigo-600"
                                />
                                <div className="min-w-0">
                                  <p className={`font-semibold ${v.is_full ? 'text-slate-500' : 'text-slate-900'}`}>
                                    {v.company_name}
                                  </p>
                                  <div className="mt-1 flex flex-wrap gap-1">
                                    {v.trades.map((trName) => (
                                      <span
                                        key={trName}
                                        className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600"
                                      >
                                        {trName}
                                      </span>
                                    ))}
                                  </div>
                                </div>
                              </div>

                              <div className="flex items-center gap-2 shrink-0">
                                <span className="text-[11px] font-medium text-slate-500">
                                  current jobs {v.active_load} of {v.max_concurrent_jobs}
                                </span>
                                {v.is_full && (
                                  <span className="rounded-full bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-700">
                                    Full
                                  </span>
                                )}
                              </div>
                            </label>
                          )
                        })}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Add another trade */}
            <div className="rounded-xl border border-slate-200 bg-white p-3 flex flex-wrap items-center gap-2">
              <select
                value={newTradeId}
                onChange={(e) => setNewTradeId(e.target.value)}
                disabled={addableTrades.length === 0 || addingTrade}
                className="flex-1 min-w-[180px] rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-700"
              >
                <option value="">
                  {addableTrades.length === 0 ? 'All existing trades attached' : 'Select trade to add…'}
                </option>
                {addableTrades.map((t) => (
                  <option key={t.trade_id} value={t.trade_id}>
                    {t.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!newTradeId || addingTrade}
                onClick={handleAddTrade}
                className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
                {addingTrade ? 'Adding…' : 'Add another trade'}
              </button>
            </div>

            {/* Footer buttons */}
            <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSubmit}
                disabled={
                  submitting ||
                  data.roles.length === 0 ||
                  data.roles.some((r) => !selectedByRole[r.ticket_role_id])
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {submitting ? 'Assigning…' : 'Assign'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
