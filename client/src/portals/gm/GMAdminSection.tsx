import {
  AlertCircle,
  CheckCircle2,
  MapPin,
  RefreshCw,
  Sliders,
  Tags,
  Users,
  Wrench,
} from 'lucide-react'
import { AdminCategoriesTab } from './admin/AdminCategoriesTab'
import { AdminLocationsTradesTab } from './admin/AdminLocationsTradesTab'
import { AdminParametersTab } from './admin/AdminParametersTab'
import { AdminUsersTab } from './admin/AdminUsersTab'
import { AdminVendorsTab } from './admin/AdminVendorsTab'
import { useGMAdmin } from './hooks/useGMAdmin'

export function GMAdminSection({ onMasterDataChange }: { onMasterDataChange?: () => void }) {
  const {
    subTab,
    setSubTab,
    loading,
    error,
    setError,
    toast,
    users,
    zones,
    towers,
    flats,
    areas,
    categories,
    trades,
    vendors,
    paramData,
    loadAll,
    exec,
  } = useGMAdmin(onMasterDataChange)

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-xs">
        {([
          { id: 'users', label: 'Users & Roles', icon: Users },
          { id: 'vendors', label: 'Vendors & Capacity', icon: Wrench },
          { id: 'categories', label: 'Categories & SLA', icon: Tags },
          { id: 'parameters', label: 'Parameters & Overrides', icon: Sliders },
          { id: 'locations', label: 'Zones, Towers, Flats & Trades', icon: MapPin },
        ] as const).map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => { setSubTab(id); setError(null) }}
            className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              subTab === id
                ? 'bg-indigo-600 text-white shadow-xs'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
        <button
          onClick={loadAll}
          className="ml-auto flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>

      {toast && (
        <div className="flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-3 text-xs font-semibold text-white">
          <CheckCircle2 className="h-4 w-4" /> {toast}
        </div>
      )}

      {error && (
        <div className="flex items-center gap-2 rounded-xl bg-red-50 px-4 py-3 text-xs font-semibold text-red-700 ring-1 ring-red-200">
          <AlertCircle className="h-4 w-4 shrink-0" /> {error}
        </div>
      )}

      {subTab === 'users' && (
        <AdminUsersTab
          users={users}
          flats={flats}
          zones={zones}
          trades={trades}
          onError={setError}
          onExec={exec}
        />
      )}

      {subTab === 'vendors' && (
        <AdminVendorsTab
          vendors={vendors}
          trades={trades}
          onError={setError}
          onExec={exec}
        />
      )}

      {subTab === 'categories' && (
        <AdminCategoriesTab
          categories={categories}
          trades={trades}
          onError={setError}
          onExec={exec}
        />
      )}

      {subTab === 'parameters' && (
        <AdminParametersTab
          paramData={paramData}
          categories={categories}
          onError={setError}
          onExec={exec}
        />
      )}

      {subTab === 'locations' && (
        <AdminLocationsTradesTab
          users={users}
          zones={zones}
          towers={towers}
          flats={flats}
          areas={areas}
          trades={trades}
          onError={setError}
          onExec={exec}
        />
      )}
    </div>
  )
}
