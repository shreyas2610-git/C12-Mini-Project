import { AlertTriangle, Flame } from 'lucide-react'
import { DashboardStats } from '../../../api/endpoints/zm'

interface ZMMetricsGridProps {
  stats: DashboardStats
}

export function ZMMetricsGrid({ stats }: ZMMetricsGridProps) {
  return (
    <>
      {stats.zone_id == null && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800 flex items-center gap-2">
          <AlertTriangle className="h-5 w-5 text-amber-600 flex-shrink-0" />
          <span>
            Your Zone Manager account is not assigned to any zone yet. Ask the General Manager to assign your user to a zone in GM Portal → Admin → Zones.
          </span>
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <span className="text-xs font-medium text-slate-500">Total in Zone</span>
          <p className="mt-1 text-2xl font-bold text-slate-900">{stats.total_zone_complaints}</p>
          <span className="text-xs text-slate-400">All-time lifetime</span>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <span className="text-xs font-medium text-slate-500">Active Open</span>
          <p className="mt-1 text-2xl font-bold text-indigo-600">{stats.open_complaints}</p>
          <span className="text-xs text-slate-400">In workflow</span>
        </div>

        <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4 shadow-xs">
          <span className="text-xs font-medium text-amber-700">Triage Queue</span>
          <p className="mt-1 text-2xl font-bold text-amber-900">{stats.triage_count}</p>
          <span className="text-xs text-amber-600">Needs review/confirm</span>
        </div>

        <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-4 shadow-xs">
          <span className="text-xs font-medium text-blue-700">In Verification</span>
          <p className="mt-1 text-2xl font-bold text-blue-900">{stats.verifying_count}</p>
          <span className="text-xs text-blue-600">Work done by vendor</span>
        </div>

        <div className="rounded-xl border border-purple-200 bg-purple-50/50 p-4 shadow-xs">
          <span className="text-xs font-medium text-purple-700">Disputed</span>
          <p className="mt-1 text-2xl font-bold text-purple-900">{stats.disputed_count}</p>
          <span className="text-xs text-purple-600">Resident appeal</span>
        </div>

        <div className="rounded-xl border border-red-200 bg-red-50/50 p-4 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-red-700">Breached SLA</span>
            <Flame className="h-4 w-4 text-red-600" />
          </div>
          <p className="mt-1 text-2xl font-bold text-red-900">{stats.breached_count}</p>
          <span className="text-xs text-red-600">High priority alerts</span>
        </div>
      </div>
    </>
  )
}
