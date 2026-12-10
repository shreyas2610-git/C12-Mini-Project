import { useState, useEffect, useCallback } from 'react'
import {
  BarChart3,
  Clock,
  Flame,
  RefreshCw,
  RotateCcw,
  Search,
  History,
  MapPin,
  Users,
  AlertCircle,
  TrendingUp,
} from 'lucide-react'
import {
  GMDashboardSummary,
  GMHistoryItem,
  fetchComplaintHistory,
  fetchGMDashboard,
} from '../../api/endpoints/gm'

export function GMDashboardAnalytics() {
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [data, setData] = useState<GMDashboardSummary | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Audit view state
  const [auditSearchId, setAuditSearchId] = useState('')
  const [auditHistory, setAuditHistory] = useState<GMHistoryItem[] | null>(null)
  const [auditTicketId, setAuditTicketId] = useState<number | null>(null)
  const [auditLoading, setAuditLoading] = useState(false)
  const [auditError, setAuditError] = useState<string | null>(null)

  const loadDashboard = useCallback(async (f?: string, t?: string) => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetchGMDashboard(f, t)
      setData(res)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load analytics.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDashboard()
  }, [loadDashboard])

  async function handleAuditSearch(e: React.FormEvent) {
    e.preventDefault()
    const cid = Number(auditSearchId.trim())
    if (!Number.isInteger(cid) || cid <= 0) {
      setAuditError('Enter a valid positive complaint ID.')
      return
    }
    setAuditLoading(true)
    setAuditError(null)
    try {
      const rows = await fetchComplaintHistory(cid)
      setAuditHistory(rows)
      setAuditTicketId(cid)
    } catch (err) {
      setAuditHistory(null)
      setAuditTicketId(null)
      setAuditError(err instanceof Error ? err.message : 'Complaint history lookup failed.')
    } finally {
      setAuditLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      {/* Date filter bar (Read-only notice) */}
      <div className="flex flex-wrap items-end justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <div>
          <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-indigo-600" />
            Township Analytics Dashboard
          </h2>
          <p className="text-xs text-slate-500">
            Read-only operational reporting computed directly from live database records.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="block text-[11px] font-medium text-slate-500">From</label>
            <input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="mt-0.5 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="block text-[11px] font-medium text-slate-500">To</label>
            <input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="mt-0.5 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
          </div>
          <button
            onClick={() => loadDashboard(fromDate || undefined, toDate || undefined)}
            disabled={loading}
            className="rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Apply Range
          </button>
          {(fromDate || toDate) && (
            <button
              onClick={() => {
                setFromDate('')
                setToDate('')
                loadDashboard(undefined, undefined)
              }}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
            >
              Reset
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-xl bg-red-50 p-4 text-xs text-red-700 ring-1 ring-red-200">
          <AlertCircle className="h-4 w-4 shrink-0" /> {error}
        </div>
      )}

      {loading && !data ? (
        <div className="flex h-48 items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white">
          <RefreshCw className="h-6 w-6 animate-spin text-slate-400" />
        </div>
      ) : data && (
        <>
          {/* KPI Summary Cards */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <span className="text-xs font-medium text-slate-500">Total Tickets</span>
              <p className="mt-1 text-2xl font-bold text-slate-900">{data.total_complaints}</p>
              <span className="text-[11px] text-slate-400">Open: {data.open_complaints} · Closed: {data.closed_complaints}</span>
            </div>

            <div className="rounded-xl border border-rose-200 bg-rose-50/50 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-rose-700">SLA Breach Rate</span>
                <Flame className="h-4 w-4 text-rose-600" />
              </div>
              <p className="mt-1 text-2xl font-bold text-rose-900">{data.sla_breach_rate}%</p>
              <span className="text-[11px] text-rose-600">{data.sla_breached_count} breached ticket(s)</span>
            </div>

            <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-indigo-700">Avg Resolution</span>
                <Clock className="h-4 w-4 text-indigo-600" />
              </div>
              <p className="mt-1 text-2xl font-bold text-indigo-900">
                {data.avg_resolution_hours != null ? `${data.avg_resolution_hours}h` : '—'}
              </p>
              <span className="text-[11px] text-indigo-600">Submitted → Resolved</span>
            </div>

            <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-amber-700">Rework Rate</span>
                <RotateCcw className="h-4 w-4 text-amber-600" />
              </div>
              <p className="mt-1 text-2xl font-bold text-amber-900">{data.rework_rate}%</p>
              <span className="text-[11px] text-amber-700">{data.rework_count} reopened ticket(s)</span>
            </div>

            <div className="rounded-xl border border-purple-200 bg-purple-50/50 p-4">
              <span className="text-xs font-medium text-purple-700">Escalated</span>
              <p className="mt-1 text-2xl font-bold text-purple-900">{data.escalated_complaints}</p>
              <span className="text-[11px] text-purple-600">Ever escalated: {data.escalated_flag_count}</span>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <span className="text-xs font-medium text-slate-500">Disputed</span>
              <p className="mt-1 text-2xl font-bold text-slate-900">{data.disputed_complaints}</p>
              <span className="text-[11px] text-slate-400">Under dispute review</span>
            </div>
          </div>

          {/* Zone + Status + Category */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* By Zone */}
            <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
              <h3 className="text-sm font-bold text-slate-900">Tickets by Zone</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-400">
                      <th className="py-2 font-medium">Zone</th>
                      <th className="py-2 font-medium">Manager</th>
                      <th className="py-2 font-medium text-right">Total</th>
                      <th className="py-2 font-medium text-right">Open</th>
                      <th className="py-2 font-medium text-right">Escalated</th>
                      <th className="py-2 font-medium text-right">Breached</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.by_zone.map((z) => (
                      <tr key={z.zone_id} className="border-b border-slate-50">
                        <td className="py-2 font-semibold text-slate-800">{z.zone_name}</td>
                        <td className="py-2 text-slate-500">{z.zm_name || '—'}</td>
                        <td className="py-2 text-right font-bold">{z.total_count}</td>
                        <td className="py-2 text-right text-indigo-600">{z.open_count}</td>
                        <td className="py-2 text-right text-purple-600">{z.escalated_count}</td>
                        <td className="py-2 text-right text-rose-600 font-semibold">{z.breached_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* By Status & Trend */}
            <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
              <div>
                <h3 className="text-sm font-bold text-slate-900 mb-2">Tickets by Status</h3>
                <div className="flex flex-wrap gap-2">
                  {data.by_status.map((s) => (
                    <div key={s.status} className="rounded-xl bg-slate-50 px-3 py-2 ring-1 ring-slate-200 text-xs">
                      <span className="text-slate-500">{s.status}: </span>
                      <span className="font-bold text-slate-900">{s.count}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5 mb-2">
                  <TrendingUp className="h-4 w-4 text-indigo-500" /> Trend Over Time
                </h3>
                {data.trend.length === 0 ? (
                  <p className="text-xs text-slate-400">No trend data for range.</p>
                ) : (
                  <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                    {data.trend.map((t) => {
                      const maxVal = Math.max(...data.trend.map((x) => x.submitted_count), 1)
                      const wPct = Math.round((t.submitted_count / maxVal) * 100)
                      return (
                        <div key={t.date} className="flex items-center gap-3 text-xs">
                          <span className="w-24 font-mono text-[11px] text-slate-500">{t.date}</span>
                          <div className="flex-1 h-2 rounded-full bg-slate-100">
                            <div className="h-2 rounded-full bg-indigo-500" style={{ width: `${wPct}%` }} />
                          </div>
                          <span className="w-36 text-right text-[11px] text-slate-600">
                            {t.submitted_count} new · {t.closed_count} closed · {t.escalated_count} esc
                          </span>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Category breakdown & Hot-spots */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
              <h3 className="text-sm font-bold text-slate-900">Tickets by Category</h3>
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {data.by_category.map((c) => {
                  const maxCat = Math.max(...data.by_category.map((x) => x.total_count), 1)
                  const pct = Math.round((c.total_count / maxCat) * 100)
                  return (
                    <div key={c.category_id} className="text-xs space-y-1">
                      <div className="flex justify-between">
                        <span className="font-medium text-slate-800">{c.category_name}</span>
                        <span className="text-slate-500">
                          {c.total_count} total · {c.open_count} open ·{' '}
                          <span className="text-rose-600 font-semibold">{c.breached_count} breached</span>
                        </span>
                      </div>
                      <div className="h-1.5 w-full rounded-full bg-slate-100">
                        <div className="h-1.5 rounded-full bg-indigo-500" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
              <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
                <MapPin className="h-4 w-4 text-rose-500" /> Recurring Hot-Spots (Place + Category)
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-400">
                      <th className="py-2 font-medium">Location</th>
                      <th className="py-2 font-medium">Zone</th>
                      <th className="py-2 font-medium">Category</th>
                      <th className="py-2 font-medium text-right">Repeats</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recurring_hotspots.map((h, i) => (
                      <tr key={i} className="border-b border-slate-50">
                        <td className="py-2 font-semibold text-slate-800">{h.place_name}</td>
                        <td className="py-2 text-slate-500">{h.zone_name}</td>
                        <td className="py-2 text-slate-700">{h.category_name}</td>
                        <td className="py-2 text-right font-bold text-rose-700">{h.complaint_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Vendor Performance */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
              <Users className="h-4 w-4 text-indigo-600" /> Vendor Performance
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-100 text-slate-400">
                    <th className="py-2 font-medium">Company</th>
                    <th className="py-2 font-medium">Status</th>
                    <th className="py-2 font-medium text-right">Active / Max</th>
                    <th className="py-2 font-medium text-right">Total Jobs</th>
                    <th className="py-2 font-medium text-right">In Progress</th>
                    <th className="py-2 font-medium text-right">Completed</th>
                    <th className="py-2 font-medium text-right">Avg Hours</th>
                  </tr>
                </thead>
                <tbody>
                  {data.vendor_performance.map((v) => (
                    <tr key={v.vendor_id} className="border-b border-slate-50">
                      <td className="py-2 font-semibold text-slate-800">{v.company_name}</td>
                      <td className="py-2">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                            v.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-200 text-slate-600'
                          }`}
                        >
                          {v.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </td>
                      <td className="py-2 text-right">{v.active_load} / {v.max_concurrent_jobs}</td>
                      <td className="py-2 text-right font-semibold">{v.total_jobs}</td>
                      <td className="py-2 text-right text-blue-600">{v.in_progress_jobs}</td>
                      <td className="py-2 text-right text-emerald-700 font-semibold">{v.completed_jobs}</td>
                      <td className="py-2 text-right text-slate-600">
                        {v.avg_completion_hours != null ? `${v.avg_completion_hours}h` : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* Audit View (Read-only Search Complaint ID -> StatusHistory) */}
      <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-1.5">
              <History className="h-4 w-4 text-indigo-600" /> Audit Log — Complaint StatusHistory Lookup
            </h3>
            <p className="text-xs text-slate-500">
              Search any complaint ID to inspect its immutable append-only audit trail (read-only).
            </p>
          </div>
          <form onSubmit={handleAuditSearch} className="flex items-center gap-2">
            <input
              type="number"
              min={1}
              value={auditSearchId}
              onChange={(e) => setAuditSearchId(e.target.value)}
              placeholder="Complaint ID (e.g. 34)"
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs w-44"
            />
            <button
              type="submit"
              disabled={auditLoading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Search className="h-3.5 w-3.5" /> Search
            </button>
          </form>
        </div>

        {auditError && (
          <div className="rounded-xl bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">{auditError}</div>
        )}

        {auditHistory && auditTicketId !== null && (
          <div className="space-y-2">
            <p className="text-xs font-semibold text-slate-700">
              Audit Timeline for Complaint #{auditTicketId} ({auditHistory.length} events)
            </p>
            {auditHistory.length === 0 ? (
              <p className="text-xs text-slate-400">No history events recorded for this ticket yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-2 font-medium">When</th>
                      <th className="py-2 font-medium">Who</th>
                      <th className="py-2 font-medium">Event</th>
                      <th className="py-2 font-medium">From</th>
                      <th className="py-2 font-medium">To</th>
                      <th className="py-2 font-medium">Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditHistory.map((h) => (
                      <tr key={h.history_id} className="border-b border-slate-100">
                        <td className="py-2 whitespace-nowrap text-slate-500">
                          {new Date(h.occurred_at).toLocaleString()}
                        </td>
                        <td className="py-2 font-semibold text-slate-800">
                          {h.actor_name || 'System'} ({h.actor_role_name})
                        </td>
                        <td className="py-2 font-mono text-[11px] text-slate-500">{h.event_type}</td>
                        <td className="py-2 text-slate-600">{h.from_value || '—'}</td>
                        <td className="py-2 font-semibold text-indigo-700">{h.to_value}</td>
                        <td className="py-2 text-slate-700">{h.reason || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
