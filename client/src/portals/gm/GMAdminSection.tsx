import {
  Users,
  MapPin,
  Tags,
  Wrench,
  Sliders,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
} from 'lucide-react'
import { useGMAdmin } from './admin/useGMAdmin'
import { AdminUsersTab } from './admin/AdminUsersTab'
import { AdminVendorsTab } from './admin/AdminVendorsTab'
import { AdminCategoriesTab } from './admin/AdminCategoriesTab'
import { AdminParametersTab } from './admin/AdminParametersTab'
import { AdminLocationsTab } from './admin/AdminLocationsTab'

export function GMAdminSection({ onMasterDataChange }: { onMasterDataChange?: () => void }) {
  const gmAdmin = useGMAdmin(onMasterDataChange)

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
            onClick={() => { gmAdmin.setSubTab(id); gmAdmin.setError(null) }}
            className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              gmAdmin.subTab === id
                ? 'bg-indigo-600 text-white shadow-xs'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
          </button>
        ))}
        <button
          onClick={gmAdmin.loadAll}
          className="ml-auto flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${gmAdmin.loading ? 'animate-spin' : ''}`} /> Refresh
        </button>
      </div>

      {gmAdmin.toast && (
        <div className="flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-3 text-xs font-semibold text-white">
          <CheckCircle2 className="h-4 w-4" /> {gmAdmin.toast}
        </div>
      )}

      {gmAdmin.error && (
        <div className="flex items-center gap-2 rounded-xl bg-red-50 px-4 py-3 text-xs font-semibold text-red-700 ring-1 ring-red-200">
          <AlertCircle className="h-4 w-4 shrink-0" /> {gmAdmin.error}
        </div>
      )}

      {gmAdmin.subTab === 'users' && (
        <AdminUsersTab
          users={gmAdmin.users}
          zones={gmAdmin.zones}
          flats={gmAdmin.flats}
          trades={gmAdmin.trades}
          onError={gmAdmin.setError}
          onExec={gmAdmin.exec}
        />
      )}

      {gmAdmin.subTab === 'vendors' && (
        <AdminVendorsTab
          vendors={gmAdmin.vendors}
          trades={gmAdmin.trades}
          onError={gmAdmin.setError}
          onExec={gmAdmin.exec}
        />
      )}

      {gmAdmin.subTab === 'categories' && (
        <AdminCategoriesTab
          categories={gmAdmin.categories}
          trades={gmAdmin.trades}
          onError={gmAdmin.setError}
          onExec={gmAdmin.exec}
        />
      )}

      {gmAdmin.subTab === 'parameters' && (
        <AdminParametersTab
          paramData={gmAdmin.paramData}
          paramDrafts={gmAdmin.paramDrafts}
          setParamDrafts={gmAdmin.setParamDrafts}
          categories={gmAdmin.categories}
          onError={gmAdmin.setError}
          onExec={gmAdmin.exec}
        />
      )}

      {gmAdmin.subTab === 'locations' && (
        <AdminLocationsTab
          users={gmAdmin.users}
          zones={gmAdmin.zones}
          towers={gmAdmin.towers}
          flats={gmAdmin.flats}
          areas={gmAdmin.areas}
          trades={gmAdmin.trades}
          onError={gmAdmin.setError}
          onExec={gmAdmin.exec}
        />
      )}
    </div>
  )
}
