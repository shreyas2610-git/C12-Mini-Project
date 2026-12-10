import { useState, useEffect, useCallback } from 'react'
import {
  ShieldAlert,
  BarChart3,
  Settings,
  RefreshCw,
  LogOut,
  Building2,
  MapPin,
  ChevronRight,
  AlertCircle,
  CheckCircle2,
  RotateCcw,
} from 'lucide-react'
import { clearSession, UserSession } from '../../session/useSession'
import { SlaBadge } from '../../shared/SlaBadge'
import {
  AdminTrade,
  AdminVendor,
  GMEscalation,
  adminApi,
  fetchGMEscalations,
} from '../../api/endpoints/gm'
import { EscalationDetailModal } from './EscalationDetailModal'
import { GMDashboardAnalytics } from './GMDashboardAnalytics'
import { GMAdminSection } from './GMAdminSection'

interface GMDashboardProps {
  user: UserSession
  onNavigate: (page: string) => void
}

type PortalPart = 'escalation_desk' | 'dashboard' | 'admin'
type DeskFilter = 'active' | 'disputes' | 'reopenable' | 'all'

export function GMDashboard({ user, onNavigate }: GMDashboardProps) {
  const [part, setPart] = useState<PortalPart>('escalation_desk')
  const [deskFilter, setDeskFilter] = useState<DeskFilter>('active')

  const [escalations, setEscalations] = useState<GMEscalation[]>([])
  const [vendors, setVendors] = useState<AdminVendor[]>([])
  const [trades, setTrades] = useState<AdminTrade[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [selectedComplaintId, setSelectedComplaintId] = useState<number | null>(null)

  const loadEscalationDesk = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [escRows, venRows, trRows] = await Promise.all([
        fetchGMEscalations(true),
        adminApi.listVendors(),
        adminApi.listTrades(),
      ])
      setEscalations(escRows)
      setVendors(venRows)
      setTrades(trRows)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load GM portal data.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadEscalationDesk()
  }, [loadEscalationDesk])

  function handleLogout() {
    clearSession()
    onNavigate('login')
  }

  const activeItems = escalations.filter((e) => e.status !== 'Closed')
  const disputeItems = escalations.filter(
    (e) => e.status === 'Disputed' || e.escalation_reasons.includes('disputed flagged ticket') || e.escalation_reasons.includes('reopen limit reached')
  )
  const reopenableClosed = escalations.filter((e) => e.status === 'Closed')

  const displayedEscalations =
    deskFilter === 'active'
      ? activeItems
      : deskFilter === 'disputes'
        ? disputeItems
        : deskFilter === 'reopenable'
          ? reopenableClosed
          : escalations

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white shadow-xs">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-rose-600 text-white shadow-sm">
              <Building2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-slate-900">General Manager Portal</span>
                <span className="rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700 ring-1 ring-rose-700/10">
                  GM / Admin
                </span>
              </div>
              <p className="text-xs text-slate-500">Logged in as {user.full_name}</p>
            </div>
          </div>

          {/* Two-Part Portal Switcher */}
          <div className="flex items-center gap-1.5 rounded-xl bg-slate-100 p-1">
            <button
              onClick={() => setPart('escalation_desk')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                part === 'escalation_desk'
                  ? 'bg-white text-rose-700 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              Part A: Escalation Desk ({activeItems.length})
            </button>
            <button
              onClick={() => setPart('dashboard')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                part === 'dashboard'
                  ? 'bg-white text-indigo-700 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              Part B: Dashboard & Audit
            </button>
            <button
              onClick={() => setPart('admin')}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                part === 'admin'
                  ? 'bg-white text-indigo-700 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Settings className="h-3.5 w-3.5" />
              Part B: Admin Config
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={loadEscalationDesk}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 space-y-5">
        {part === 'escalation_desk' && (
          <>
            {error && (
              <div className="flex items-center gap-2 rounded-xl bg-red-50 p-4 text-xs text-red-700 ring-1 ring-red-200">
                <AlertCircle className="h-4 w-4 shrink-0" /> {error}
              </div>
            )}

            {/* Sub-filter tabs */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200">
              <div className="flex gap-1">
                {([
                  { id: 'active', label: 'Escalated Queue', count: activeItems.length },
                  { id: 'disputes', label: 'Disputes & Reopen Limit', count: disputeItems.length },
                  { id: 'reopenable', label: 'Closed (Reopenable)', count: reopenableClosed.length },
                  { id: 'all', label: 'All Desk Items', count: escalations.length },
                ] as const).map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setDeskFilter(t.id)}
                    className={`flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-xs font-semibold transition ${
                      deskFilter === t.id
                        ? 'border-rose-600 text-rose-700'
                        : 'border-transparent text-slate-500 hover:text-slate-800'
                    }`}
                  >
                    {t.label}
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700">
                      {t.count}
                    </span>
                  </button>
                ))}
              </div>
              <span className="text-xs text-slate-400 pb-2">
                Ordered by priority score DESC · Click any row for actions
              </span>
            </div>

            {loading && escalations.length === 0 ? (
              <div className="flex h-48 items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white">
                <RefreshCw className="h-6 w-6 animate-spin text-slate-400" />
              </div>
            ) : displayedEscalations.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
                <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-400" />
                <p className="mt-3 text-sm font-semibold text-slate-700">
                  No tickets in this escalation view.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {displayedEscalations.map((item) => {
                  const loc =
                    item.location_type === 'Flat'
                      ? `${item.tower_name ?? ''} Flat ${item.flat_number ?? ''}`
                      : item.common_area_name ?? 'Common Area'
                  const dueAt = item.resolution_due_at || item.response_due_at

                  return (
                    <div
                      key={item.complaint_id}
                      onClick={() => setSelectedComplaintId(item.complaint_id)}
                      className="group cursor-pointer rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-rose-300 hover:shadow-sm"
                    >
                      <div className="flex items-start justify-between gap-4">
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-bold text-slate-400">
                              #{item.complaint_id}
                            </span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                                item.priority === 'Critical'
                                  ? 'bg-red-100 text-red-700'
                                  : item.priority === 'High'
                                    ? 'bg-amber-100 text-amber-800'
                                    : 'bg-blue-100 text-blue-700'
                              }`}
                            >
                              {item.priority || item.category_severity || 'Medium'} · {item.priority_score} pts
                            </span>
                            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                              {item.status}{item.phase ? ` / ${item.phase}` : ''}
                            </span>
                            <span className="rounded-md bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600 ring-1 ring-slate-200">
                              {item.category_name}
                            </span>
                            {/* WHY escalated */}
                            {item.escalation_reasons.map((reason) => (
                              <span
                                key={reason}
                                className="inline-flex items-center gap-1 rounded-full bg-purple-100 px-2.5 py-0.5 text-[11px] font-bold text-purple-800"
                              >
                                <ShieldAlert className="h-3 w-3" /> Why: {reason}
                              </span>
                            ))}
                            {item.reopen_count > 0 && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-orange-100 px-2 py-0.5 text-[10px] font-bold text-orange-700">
                                <RotateCcw className="h-2.5 w-2.5" /> Reopen ×{item.reopen_count}
                              </span>
                            )}
                          </div>

                          <p className="text-sm font-semibold text-slate-900 truncate">
                            {item.title || item.description}
                          </p>
                          <p className="text-xs text-slate-500 line-clamp-1">{item.description}</p>

                          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                            <span className="flex items-center gap-1">
                              <MapPin className="h-3 w-3" /> {loc} ({item.zone_name})
                            </span>
                            <span>•</span>
                            <span>Resident: {item.resident_name || '—'}</span>
                            <span>•</span>
                            <span>ZM: {item.zm_name || '—'}</span>
                            {dueAt && item.status !== 'Closed' && (
                              <>
                                <span>•</span>
                                <SlaBadge dueAt={dueAt} labelPrefix="SLA" />
                              </>
                            )}
                          </div>
                        </div>

                        <ChevronRight className="h-4 w-4 shrink-0 text-slate-300 group-hover:text-rose-500 mt-1" />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </>
        )}

        {part === 'dashboard' && <GMDashboardAnalytics />}

        {part === 'admin' && <GMAdminSection onMasterDataChange={loadEscalationDesk} />}
      </main>

      {selectedComplaintId !== null && (
        <EscalationDetailModal
          complaintId={selectedComplaintId}
          vendors={vendors}
          trades={trades}
          onClose={() => setSelectedComplaintId(null)}
          onRefresh={loadEscalationDesk}
        />
      )}
    </div>
  )
}
