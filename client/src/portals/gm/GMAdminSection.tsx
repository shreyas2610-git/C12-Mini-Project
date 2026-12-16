import { useState, useEffect, useCallback } from 'react'
import {
  Users,
  MapPin,
  Tags,
  Wrench,
  Sliders,
  Plus,
  CheckCircle2,
  AlertCircle,
  Trash2,
  RefreshCw,
} from 'lucide-react'
import {
  AdminArea,
  AdminCategory,
  AdminFlat,
  AdminParametersResponse,
  AdminTower,
  AdminTrade,
  AdminUser,
  AdminVendor,
  AdminZone,
  adminApi,
} from '../../api/endpoints/gm'

type AdminSubTab = 'users' | 'vendors' | 'categories' | 'parameters' | 'locations'

export function GMAdminSection({ onMasterDataChange }: { onMasterDataChange?: () => void }) {
  const [subTab, setSubTab] = useState<AdminSubTab>('users')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  const [users, setUsers] = useState<AdminUser[]>([])
  const [zones, setZones] = useState<AdminZone[]>([])
  const [towers, setTowers] = useState<AdminTower[]>([])
  const [flats, setFlats] = useState<AdminFlat[]>([])
  const [areas, setAreas] = useState<AdminArea[]>([])
  const [categories, setCategories] = useState<AdminCategory[]>([])
  const [trades, setTrades] = useState<AdminTrade[]>([])
  const [vendors, setVendors] = useState<AdminVendor[]>([])
  const [paramData, setParamData] = useState<AdminParametersResponse>({ parameters: [], overrides: [] })

  // User form
  const [uName, setUName] = useState('')
  const [uEmail, setUEmail] = useState('')
  const [uPhone, setUPhone] = useState('')
  const [uRole, setURole] = useState('Resident')
  const [uAuthProvider, setUAuthProvider] = useState('password_otp')
  const [uPassword, setUPassword] = useState('')
  const [uFlatId, setUFlatId] = useState('')
  const [uZoneId, setUZoneId] = useState('')
  const [uCompany, setUCompany] = useState('')
  const [uTradeIds, setUTradeIds] = useState<number[]>([])

  // Vendor form
  const [vName, setVName] = useState('')
  const [vEmail, setVEmail] = useState('')
  const [vPhone, setVPhone] = useState('')
  const [vCompany, setVCompany] = useState('')
  const [vMaxJobs, setVMaxJobs] = useState(3)
  const [vTrades, setVTrades] = useState<number[]>([])
  const [editingVendorId, setEditingVendorId] = useState<number | null>(null)
  const [editVCompany, setEditVCompany] = useState('')
  const [editVMax, setEditVMax] = useState(3)
  const [editVTrades, setEditVTrades] = useState<number[]>([])

  // Category form
  const [catName, setCatName] = useState('')
  const [catSeverity, setCatSeverity] = useState<'Low' | 'Medium' | 'High' | 'Critical'>('Medium')
  const [catLevel, setCatLevel] = useState(2)
  const [catPoints, setCatPoints] = useState(24)
  const [catRespSla, setCatRespSla] = useState(6)
  const [catResSla, setCatResSla] = useState(48)
  const [catTradeId, setCatTradeId] = useState('')
  const [catSensitive, setCatSensitive] = useState(false)
  const [editingCatId, setEditingCatId] = useState<number | null>(null)

  // Parameters
  const [paramDrafts, setParamDrafts] = useState<Record<string, string>>({})
  const [ovrKey, setOvrKey] = useState('dispute_window_days')
  const [ovrCatId, setOvrCatId] = useState('')
  const [ovrVal, setOvrVal] = useState('')

  // Locations & Trades forms
  const [zoneName, setZoneName] = useState('')
  const [zoneZmId, setZoneZmId] = useState('')
  const [towerName, setTowerName] = useState('')
  const [towerZoneId, setTowerZoneId] = useState('')
  const [flatTowerId, setFlatTowerId] = useState('')
  const [flatNumber, setFlatNumber] = useState('')
  const [areaName, setAreaName] = useState('')
  const [areaZoneId, setAreaZoneId] = useState('')
  const [tradeName, setTradeName] = useState('')

  function notify(msg: string) {
    setToast(msg)
    setError(null)
    setTimeout(() => setToast(null), 4000)
  }

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [u, z, tw, fl, ar, ca, tr, ve, pa] = await Promise.all([
        adminApi.listUsers(),
        adminApi.listZones(),
        adminApi.listTowers(),
        adminApi.listFlats(),
        adminApi.listAreas(),
        adminApi.listCategories(),
        adminApi.listTrades(),
        adminApi.listVendors(),
        adminApi.listParameters(),
      ])
      setUsers(u)
      setZones(z)
      setTowers(tw)
      setFlats(fl)
      setAreas(ar)
      setCategories(ca)
      setTrades(tr)
      setVendors(ve)
      setParamData(pa)
      const drafts: Record<string, string> = {}
      pa.parameters.forEach((p) => { drafts[p.param_key] = p.param_value })
      setParamDrafts(drafts)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load admin configuration.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  async function exec(fn: () => Promise<unknown>, successMsg: string) {
    setError(null)
    try {
      await fn()
      notify(successMsg)
      await loadAll()
      onMasterDataChange?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Operation failed.')
    }
  }

  function toggleInList(list: number[], id: number): number[] {
    return list.includes(id) ? list.filter((x) => x !== id) : [...list, id]
  }

  return (
    <div className="space-y-5">
      {/* Sub-navigation */}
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

      {/* 1. USERS */}
      {subTab === 'users' && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <h3 className="text-sm font-bold text-slate-900">Create User (OTP / Password)</h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <input value={uName} onChange={(e) => setUName(e.target.value)} placeholder="Full name *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <input value={uEmail} onChange={(e) => setUEmail(e.target.value)} placeholder="Email (OTP/Login) *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <input value={uPhone} onChange={(e) => setUPhone(e.target.value)} placeholder="Phone (+91-...) for OTP *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <select value={uRole} onChange={(e) => setURole(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                <option value="Resident">Resident</option>
                <option value="Coordinator">Coordinator</option>
                <option value="ZM">ZM (Zone Manager)</option>
                <option value="Vendor">Vendor</option>
                <option value="GM">GM</option>
              </select>
              <select value={uAuthProvider} onChange={(e) => setUAuthProvider(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                <option value="password_otp">Password + OTP</option>
                <option value="otp">OTP Only (Phone/Email)</option>
                <option value="password">Password Only</option>
                <option value="both">Password + Google</option>
              </select>
              <input type="password" value={uPassword} onChange={(e) => setUPassword(e.target.value)} placeholder="Password (optional for OTP)" className="rounded-lg border border-slate-300 px-3 py-2" />

              {uRole === 'Resident' && (
                <select value={uFlatId} onChange={(e) => setUFlatId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                  <option value="">Select Resident Flat *</option>
                  {flats.map((f) => (
                    <option key={f.flat_id} value={f.flat_id}>{f.tower_name} — Flat {f.flat_number}</option>
                  ))}
                </select>
              )}
              {uRole === 'ZM' && (
                <select value={uZoneId} onChange={(e) => setUZoneId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                  <option value="">Assign Zone (optional)</option>
                  {zones.map((z) => (
                    <option key={z.zone_id} value={z.zone_id}>
                      {z.name}{z.zm_name ? ` (replaces ${z.zm_name})` : ''}
                    </option>
                  ))}
                </select>
              )}
              {uRole === 'Vendor' && (
                <>
                  <input value={uCompany} onChange={(e) => setUCompany(e.target.value)} placeholder="Company name *" className="rounded-lg border border-slate-300 px-3 py-2" />
                  <div className="sm:col-span-2 flex flex-wrap gap-1.5 items-center">
                    <span className="text-slate-500">Trades:</span>
                    {trades.map((t) => (
                      <button
                        type="button"
                        key={t.trade_id}
                        onClick={() => setUTradeIds((prev) => toggleInList(prev, t.trade_id))}
                        className={`rounded-md px-2 py-1 text-[11px] font-medium border ${
                          uTradeIds.includes(t.trade_id) ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-slate-600 border-slate-300'
                        }`}
                      >
                        {t.name}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>
            <button
              onClick={() => {
                if (!uName.trim() || !uEmail.trim() || !uPhone.trim()) {
                  setError('Full name, email, and phone are required.')
                  return
                }
                exec(async () => {
                  await adminApi.createUser({
                    full_name: uName.trim(),
                    email: uEmail.trim(),
                    phone: uPhone.trim(),
                    role: uRole,
                    auth_provider: uAuthProvider,
                    password: uPassword || undefined,
                    flat_id: uFlatId ? Number(uFlatId) : undefined,
                    zone_id: uZoneId ? Number(uZoneId) : undefined,
                    company_name: uCompany || undefined,
                    trade_ids: uTradeIds.length ? uTradeIds : undefined,
                  })
                  setUName(''); setUEmail(''); setUPhone(''); setUPassword(''); setUZoneId(''); setUCompany(''); setUTradeIds([])
                }, 'User created.')
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Plus className="h-3.5 w-3.5" /> Create User
            </button>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 overflow-x-auto">
            <h3 className="text-sm font-bold text-slate-900 mb-3">All Accounts ({users.length})</h3>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2">User</th>
                  <th className="py-2">Email</th>
                  <th className="py-2">Phone (OTP)</th>
                  <th className="py-2">Role</th>
                  <th className="py-2">Zone</th>
                  <th className="py-2">Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.user_id} className="border-b border-slate-100">
                    <td className="py-2 font-semibold text-slate-900">
                      {u.full_name}
                      {u.flat_number && <span className="ml-1 text-[11px] text-slate-400">({u.tower_name} {u.flat_number})</span>}
                      {u.managed_zone_name && <span className="ml-1 text-[11px] text-indigo-500">({u.managed_zone_name})</span>}
                    </td>
                    <td className="py-2 text-slate-600">{u.email}</td>
                    <td className="py-2 text-slate-600">{u.phone}</td>
                    <td className="py-2">
                      <select
                        value={u.role}
                        onChange={(e) => exec(() => adminApi.updateUser(u.user_id, { role: e.target.value }), `Role updated for ${u.full_name}.`)}
                        className="rounded border border-slate-200 px-2 py-1 text-xs"
                      >
                        {['Resident', 'Coordinator', 'ZM', 'Vendor', 'GM'].map((r) => (
                          <option key={r} value={r}>{r}</option>
                        ))}
                      </select>
                    </td>
                    <td className="py-2">
                      {u.role === 'ZM' ? (
                        <select
                          aria-label={`Zone for ${u.full_name}`}
                          value={u.managed_zone_id ? String(u.managed_zone_id) : ''}
                          onChange={(e) => {
                            const nextVal = e.target.value
                            exec(
                              () => adminApi.updateUser(u.user_id, { zone_id: nextVal ? Number(nextVal) : null }),
                              nextVal ? `Zone updated for ${u.full_name}.` : `Zone unassigned for ${u.full_name}.`
                            )
                          }}
                          className={`rounded border px-2 py-1 text-xs ${
                            u.managed_zone_id
                              ? 'border-slate-200 text-slate-700'
                              : 'border-amber-300 bg-amber-50 text-amber-800'
                          }`}
                        >
                          <option value="">Unassigned</option>
                          {zones.map((z) => (
                            <option key={z.zone_id} value={z.zone_id}>
                              {z.name}{z.zm_name && z.zm_user_id !== u.user_id ? ` (replaces ${z.zm_name})` : ''}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="text-slate-300">—</span>
                      )}
                    </td>
                    <td className="py-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${u.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'}`}>
                        {u.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="py-2 text-right">
                      <button
                        onClick={() =>
                          exec(
                            () => adminApi.updateUser(u.user_id, { is_active: !u.is_active }),
                            `${u.full_name} ${u.is_active ? 'deactivated' : 'activated'}.`
                          )
                        }
                        className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
                          u.is_active ? 'bg-rose-50 text-rose-700 hover:bg-rose-100' : 'bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                        }`}
                      >
                        {u.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 2. VENDORS */}
      {subTab === 'vendors' && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <h3 className="text-sm font-bold text-slate-900">Register Vendor</h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <input value={vCompany} onChange={(e) => setVCompany(e.target.value)} placeholder="Company name *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <input value={vName} onChange={(e) => setVName(e.target.value)} placeholder="Contact full name *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <input value={vEmail} onChange={(e) => setVEmail(e.target.value)} placeholder="Email *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <input value={vPhone} onChange={(e) => setVPhone(e.target.value)} placeholder="Phone *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <div>
                <label className="text-[11px] text-slate-500">Max Concurrent Jobs (&gt;= 1)</label>
                <input type="number" min={1} value={vMaxJobs} onChange={(e) => setVMaxJobs(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
              </div>
              <div className="sm:col-span-3 flex flex-wrap gap-1.5 items-center">
                <span className="text-slate-500">Trades *:</span>
                {trades.map((t) => (
                  <button
                    type="button"
                    key={t.trade_id}
                    onClick={() => setVTrades((prev) => toggleInList(prev, t.trade_id))}
                    className={`rounded-md px-2 py-1 text-[11px] font-medium border ${
                      vTrades.includes(t.trade_id) ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-slate-600 border-slate-300'
                    }`}
                  >
                    {t.name}
                  </button>
                ))}
              </div>
            </div>
            <button
              onClick={() => {
                if (vMaxJobs < 1) { setError('max_concurrent_jobs must be >= 1.'); return }
                if (!vTrades.length) { setError('Select at least one trade.'); return }
                exec(async () => {
                  await adminApi.createVendor({
                    company_name: vCompany.trim(),
                    full_name: vName.trim(),
                    email: vEmail.trim(),
                    phone: vPhone.trim(),
                    max_concurrent_jobs: vMaxJobs,
                    trade_ids: vTrades,
                  })
                  setVCompany(''); setVName(''); setVEmail(''); setVPhone(''); setVMaxJobs(3); setVTrades([])
                }, 'Vendor created.')
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Plus className="h-3.5 w-3.5" /> Add Vendor
            </button>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 overflow-x-auto space-y-3">
            <h3 className="text-sm font-bold text-slate-900">Vendors ({vendors.length}) — Soft delete blocked while open jobs exist</h3>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2">Company</th>
                  <th className="py-2">Trades</th>
                  <th className="py-2 text-right">Load / Max</th>
                  <th className="py-2 text-right">Open Jobs</th>
                  <th className="py-2">Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {vendors.map((v) => (
                  <tr key={v.vendor_id} className="border-b border-slate-100">
                    <td className="py-2 font-semibold text-slate-900">
                      {editingVendorId === v.vendor_id ? (
                        <input value={editVCompany} onChange={(e) => setEditVCompany(e.target.value)} className="rounded border border-slate-300 px-2 py-1" />
                      ) : (
                        <>
                          {v.company_name}
                          <div className="text-[11px] font-normal text-slate-400">{v.full_name} · {v.email}</div>
                        </>
                      )}
                    </td>
                    <td className="py-2">
                      {editingVendorId === v.vendor_id ? (
                        <div className="flex flex-wrap gap-1">
                          {trades.map((t) => (
                            <button
                              type="button"
                              key={t.trade_id}
                              onClick={() => setEditVTrades((prev) => toggleInList(prev, t.trade_id))}
                              className={`rounded px-1.5 py-0.5 text-[10px] border ${editVTrades.includes(t.trade_id) ? 'bg-indigo-600 text-white' : 'bg-white text-slate-600'}`}
                            >
                              {t.name}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <div className="flex flex-wrap gap-1">
                          {v.trade_names.map((tn) => (
                            <span key={tn} className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">{tn}</span>
                          ))}
                        </div>
                      )}
                    </td>
                    <td className="py-2 text-right">
                      {editingVendorId === v.vendor_id ? (
                        <input type="number" min={1} value={editVMax} onChange={(e) => setEditVMax(Number(e.target.value))} className="w-16 rounded border border-slate-300 px-2 py-1 text-right" />
                      ) : (
                        `${v.active_load} / ${v.max_concurrent_jobs}`
                      )}
                    </td>
                    <td className="py-2 text-right font-semibold">{v.open_jobs_count}</td>
                    <td className="py-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${v.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'}`}>
                        {v.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="py-2 text-right space-x-1.5">
                      {editingVendorId === v.vendor_id ? (
                        <>
                          <button
                            onClick={() => {
                              if (editVMax < 1) { setError('max_concurrent_jobs must be >= 1.'); return }
                              exec(async () => {
                                await adminApi.updateVendor(v.vendor_id, {
                                  company_name: editVCompany.trim(),
                                  max_concurrent_jobs: editVMax,
                                  trade_ids: editVTrades,
                                })
                                setEditingVendorId(null)
                              }, 'Vendor updated.')
                            }}
                            className="rounded bg-emerald-600 px-2 py-1 text-white font-semibold"
                          >
                            Save
                          </button>
                          <button onClick={() => setEditingVendorId(null)} className="rounded border px-2 py-1 text-slate-600">Cancel</button>
                        </>
                      ) : (
                        <>
                          <button
                            onClick={() => {
                              setEditingVendorId(v.vendor_id)
                              setEditVCompany(v.company_name)
                              setEditVMax(v.max_concurrent_jobs)
                              setEditVTrades(v.trade_ids)
                            }}
                            className="rounded border border-slate-200 px-2 py-1 font-medium text-slate-700 hover:bg-slate-50"
                          >
                            Edit
                          </button>
                          <button
                            onClick={() =>
                              exec(
                                () => adminApi.updateVendor(v.vendor_id, { is_active: !v.is_active }),
                                `Vendor ${v.company_name} ${v.is_active ? 'deactivated' : 'reactivated'}.`
                              )
                            }
                            className={`rounded px-2 py-1 font-semibold ${
                              v.is_active ? 'bg-rose-50 text-rose-700 hover:bg-rose-100' : 'bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                            }`}
                          >
                            {v.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 3. CATEGORIES */}
      {subTab === 'categories' && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <h3 className="text-sm font-bold text-slate-900">
              {editingCatId ? `Edit Category #${editingCatId}` : 'Create Category'} (SLA changes apply to new tickets only)
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
              <input value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Category name *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <select value={catSeverity} onChange={(e) => setCatSeverity(e.target.value as any)} className="rounded-lg border border-slate-300 px-3 py-2">
                <option value="Low">Low</option>
                <option value="Medium">Medium</option>
                <option value="High">High</option>
                <option value="Critical">Critical</option>
              </select>
              <div>
                <label className="text-[11px] text-slate-500">Severity Weight (12–60)</label>
                <input type="number" min={12} max={60} value={catPoints} onChange={(e) => setCatPoints(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
              </div>
              <div>
                <label className="text-[11px] text-slate-500">Level (1–5)</label>
                <input type="number" min={1} max={5} value={catLevel} onChange={(e) => setCatLevel(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
              </div>
              <div>
                <label className="text-[11px] text-slate-500">Response SLA Hours (&gt; 0)</label>
                <input type="number" min={1} value={catRespSla} onChange={(e) => setCatRespSla(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
              </div>
              <div>
                <label className="text-[11px] text-slate-500">Resolution SLA Hours (&gt; 0)</label>
                <input type="number" min={1} value={catResSla} onChange={(e) => setCatResSla(Number(e.target.value))} className="w-full rounded-lg border border-slate-300 px-3 py-1.5" />
              </div>
              <select value={catTradeId} onChange={(e) => setCatTradeId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                <option value="">Default Trade (none)</option>
                {trades.map((t) => <option key={t.trade_id} value={t.trade_id}>{t.name}</option>)}
              </select>
              <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
                <input type="checkbox" checked={catSensitive} onChange={(e) => setCatSensitive(e.target.checked)} />
                Sensitive (auto-route to GM)
              </label>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => {
                  if (!catName.trim()) { setError('Category name required.'); return }
                  if (catRespSla <= 0 || catResSla <= 0) { setError('SLA hours must be > 0.'); return }
                  if (catPoints < 12 || catPoints > 60) { setError('Severity weight must be between 12 and 60.'); return }
                  const payload = {
                    name: catName.trim(),
                    severity: catSeverity,
                    level: catLevel,
                    severity_points: catPoints,
                    response_sla_h: catRespSla,
                    resolution_sla_h: catResSla,
                    default_trade_id: catTradeId ? Number(catTradeId) : null,
                    is_sensitive: catSensitive,
                  }
                  if (editingCatId) {
                    exec(async () => {
                      await adminApi.updateCategory(editingCatId, payload)
                      setEditingCatId(null)
                      setCatName('')
                    }, 'Category updated (applies to new complaints).')
                  } else {
                    exec(async () => {
                      await adminApi.createCategory(payload)
                      setCatName('')
                    }, 'Category created.')
                  }
                }}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                {editingCatId ? 'Save Category' : 'Create Category'}
              </button>
              {editingCatId && (
                <button onClick={() => { setEditingCatId(null); setCatName('') }} className="rounded-lg border px-3 py-2 text-xs text-slate-600">
                  Cancel
                </button>
              )}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2">Category</th>
                  <th className="py-2">Severity</th>
                  <th className="py-2">Weight / Lvl</th>
                  <th className="py-2">SLA (Resp / Res h)</th>
                  <th className="py-2">Default Trade</th>
                  <th className="py-2">Sensitive</th>
                  <th className="py-2 text-right">Edit</th>
                </tr>
              </thead>
              <tbody>
                {categories.map((c) => (
                  <tr key={c.category_id} className="border-b border-slate-100">
                    <td className="py-2 font-semibold text-slate-900">{c.name}</td>
                    <td className="py-2">{c.severity}</td>
                    <td className="py-2">{c.severity_points} pts (L{c.level})</td>
                    <td className="py-2">{c.response_sla_h}h / {c.resolution_sla_h}h</td>
                    <td className="py-2 text-slate-600">{c.trade_name || '—'}</td>
                    <td className="py-2">{c.is_sensitive ? 'Yes' : 'No'}</td>
                    <td className="py-2 text-right">
                      <button
                        onClick={() => {
                          setEditingCatId(c.category_id)
                          setCatName(c.name)
                          setCatSeverity(c.severity)
                          setCatLevel(c.level)
                          setCatPoints(c.severity_points)
                          setCatRespSla(c.response_sla_h)
                          setCatResSla(c.resolution_sla_h)
                          setCatTradeId(c.default_trade_id ? String(c.default_trade_id) : '')
                          setCatSensitive(c.is_sensitive)
                        }}
                        className="rounded border border-slate-200 px-2 py-1 text-slate-700 hover:bg-slate-50"
                      >
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 4. PARAMETERS */}
      {subTab === 'parameters' && (
        <div className="space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 overflow-x-auto space-y-3">
            <h3 className="text-sm font-bold text-slate-900">Global Parameters (Effective immediately without restart)</h3>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2">Key</th>
                  <th className="py-2">Description</th>
                  <th className="py-2">Value</th>
                  <th className="py-2">Updated By</th>
                  <th className="py-2">Updated At</th>
                  <th className="py-2 text-right">Save</th>
                </tr>
              </thead>
              <tbody>
                {paramData.parameters.map((p) => (
                  <tr key={p.param_key} className="border-b border-slate-100">
                    <td className="py-2 font-mono font-semibold text-indigo-700">{p.param_key}</td>
                    <td className="py-2 text-slate-600">{p.description}</td>
                    <td className="py-2">
                      <input
                        type="number"
                        step="any"
                        min={0}
                        value={paramDrafts[p.param_key] ?? p.param_value}
                        onChange={(e) => setParamDrafts((prev) => ({ ...prev, [p.param_key]: e.target.value }))}
                        className="w-24 rounded border border-slate-300 px-2 py-1"
                      />
                    </td>
                    <td className="py-2 text-slate-600">{p.updated_by_name}</td>
                    <td className="py-2 text-slate-400">{new Date(p.updated_at).toLocaleString()}</td>
                    <td className="py-2 text-right">
                      <button
                        onClick={() =>
                          exec(
                            () =>
                              adminApi.updateParameter({
                                param_key: p.param_key,
                                param_value: paramDrafts[p.param_key] ?? p.param_value,
                              }),
                            `Saved ${p.param_key}.`
                          )
                        }
                        className="rounded-lg bg-indigo-600 px-3 py-1 font-semibold text-white hover:bg-indigo-700"
                      >
                        Save
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Per-Category Overrides */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
            <h3 className="text-sm font-bold text-slate-900">Per-Category Parameter Overrides</h3>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
              <select value={ovrKey} onChange={(e) => setOvrKey(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                {paramData.parameters.map((p) => <option key={p.param_key} value={p.param_key}>{p.param_key}</option>)}
              </select>
              <select value={ovrCatId} onChange={(e) => setOvrCatId(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-2">
                <option value="">Select Category *</option>
                {categories.map((c) => <option key={c.category_id} value={c.category_id}>{c.name}</option>)}
              </select>
              <input type="number" step="any" min={0} value={ovrVal} onChange={(e) => setOvrVal(e.target.value)} placeholder="Override value *" className="rounded-lg border border-slate-300 px-3 py-2" />
              <button
                onClick={() => {
                  if (!ovrCatId || !ovrVal.trim()) { setError('Category and value required for override.'); return }
                  exec(async () => {
                    await adminApi.updateParameter({
                      param_key: ovrKey,
                      category_id: Number(ovrCatId),
                      param_value: ovrVal.trim(),
                    })
                    setOvrVal('')
                  }, 'Per-category override saved.')
                }}
                className="rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-700"
              >
                Save Override
              </button>
            </div>

            {paramData.overrides.length > 0 && (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2">Key</th>
                    <th className="py-2">Category</th>
                    <th className="py-2">Value</th>
                    <th className="py-2">Updated By</th>
                    <th className="py-2">Updated At</th>
                    <th className="py-2 text-right">Remove</th>
                  </tr>
                </thead>
                <tbody>
                  {paramData.overrides.map((o) => (
                    <tr key={o.override_id} className="border-b border-slate-100">
                      <td className="py-2 font-mono font-semibold text-indigo-700">{o.param_key}</td>
                      <td className="py-2 font-medium text-slate-800">{o.category_name}</td>
                      <td className="py-2 font-bold">{o.param_value}</td>
                      <td className="py-2 text-slate-600">{o.updated_by_name}</td>
                      <td className="py-2 text-slate-400">{new Date(o.updated_at).toLocaleString()}</td>
                      <td className="py-2 text-right">
                        <button
                          onClick={() => exec(() => adminApi.deleteParameterOverride(o.override_id), 'Override deleted.')}
                          className="text-rose-600 hover:text-rose-800"
                        >
                          <Trash2 className="h-4 w-4 inline" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}

      {/* 5. LOCATIONS & TRADES */}
      {subTab === 'locations' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 text-xs">
          {/* Zones */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
            <h3 className="text-sm font-bold text-slate-900">Zones ({zones.length})</h3>
            <div className="flex gap-2">
              <input value={zoneName} onChange={(e) => setZoneName(e.target.value)} placeholder="Zone name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
              <select value={zoneZmId} onChange={(e) => setZoneZmId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
                <option value="">ZM (optional)</option>
                {users.filter((u) => u.role === 'ZM').map((u) => (
                  <option key={u.user_id} value={u.user_id}>
                    {u.full_name}{u.managed_zone_name ? ` (currently ${u.managed_zone_name})` : ''}
                  </option>
                ))}
              </select>
              <button
                onClick={() => exec(async () => {
                  await adminApi.createZone({ name: zoneName, zm_user_id: zoneZmId ? Number(zoneZmId) : null })
                  setZoneName('')
                  setZoneZmId('')
                }, 'Zone added.')}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
              >
                Add
              </button>
            </div>
            <div className="space-y-1.5">
              {zones.map((z) => (
                <div key={z.zone_id} className="flex items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
                  <div>
                    <span className="font-semibold text-slate-800">{z.name}</span>
                    <span className="ml-2 text-slate-400">({z.tower_count} towers, {z.area_count} areas)</span>
                  </div>
                  <select
                    aria-label={`Zone Manager for ${z.name}`}
                    value={z.zm_user_id ? String(z.zm_user_id) : ''}
                    onChange={(e) => {
                      const nextVal = e.target.value
                      exec(
                        () => adminApi.updateZone(z.zone_id, { zm_user_id: nextVal ? Number(nextVal) : null }),
                        nextVal ? `Zone Manager updated for ${z.name}.` : `Zone Manager unassigned from ${z.name}.`
                      )
                    }}
                    className={`rounded border px-2 py-1 text-xs ${
                      z.zm_user_id
                        ? 'border-slate-200 bg-white text-slate-700'
                        : 'border-amber-300 bg-amber-50 text-amber-800'
                    }`}
                  >
                    <option value="">No ZM (Unassigned)</option>
                    {users.filter((u) => u.role === 'ZM').map((u) => (
                      <option key={u.user_id} value={u.user_id}>
                        {u.full_name}{!u.is_active ? ' [Inactive]' : ''}{u.managed_zone_id && u.managed_zone_id !== z.zone_id ? ` (moves from ${u.managed_zone_name})` : ''}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          </div>

          {/* Towers */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
            <h3 className="text-sm font-bold text-slate-900">Towers ({towers.length})</h3>
            <div className="flex gap-2">
              <input value={towerName} onChange={(e) => setTowerName(e.target.value)} placeholder="Tower name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
              <select value={towerZoneId} onChange={(e) => setTowerZoneId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
                <option value="">Select Zone *</option>
                {zones.map((z) => <option key={z.zone_id} value={z.zone_id}>{z.name}</option>)}
              </select>
              <button
                onClick={() => {
                  if (!towerZoneId) { setError('Select a zone for tower.'); return }
                  exec(async () => { await adminApi.createTower({ name: towerName, zone_id: Number(towerZoneId) }); setTowerName('') }, 'Tower added.')
                }}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
              >
                Add
              </button>
            </div>
            <div className="space-y-1.5 max-h-48 overflow-y-auto">
              {towers.map((t) => (
                <div key={t.tower_id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                  <span className="font-semibold text-slate-800">{t.name}</span>
                  <span className="text-slate-500">{t.zone_name} · {t.flat_count} flats</span>
                </div>
              ))}
            </div>
          </div>

          {/* Flats */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
            <h3 className="text-sm font-bold text-slate-900">Flats ({flats.length})</h3>
            <div className="flex gap-2">
              <select value={flatTowerId} onChange={(e) => setFlatTowerId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
                <option value="">Select Tower *</option>
                {towers.map((t) => <option key={t.tower_id} value={t.tower_id}>{t.name}</option>)}
              </select>
              <input value={flatNumber} onChange={(e) => setFlatNumber(e.target.value)} placeholder="Flat # (e.g. 901)" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
              <button
                onClick={() => {
                  if (!flatTowerId) { setError('Select a tower.'); return }
                  exec(async () => { await adminApi.createFlat({ tower_id: Number(flatTowerId), flat_number: flatNumber }); setFlatNumber('') }, 'Flat added.')
                }}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
              >
                Add
              </button>
            </div>
            <div className="space-y-1 max-h-48 overflow-y-auto">
              {flats.map((f) => (
                <div key={f.flat_id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-1.5">
                  <span className="font-semibold text-slate-800">{f.tower_name} — Flat {f.flat_number}</span>
                  <span className="text-slate-500">{f.zone_name}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Common Areas & Trades */}
          <div className="space-y-5">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
              <h3 className="text-sm font-bold text-slate-900">Common Areas ({areas.length})</h3>
              <div className="flex gap-2">
                <input value={areaName} onChange={(e) => setAreaName(e.target.value)} placeholder="Common area name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
                <select value={areaZoneId} onChange={(e) => setAreaZoneId(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5">
                  <option value="">Zone *</option>
                  {zones.map((z) => <option key={z.zone_id} value={z.zone_id}>{z.name}</option>)}
                </select>
                <button
                  onClick={() => {
                    if (!areaZoneId) { setError('Select zone.'); return }
                    exec(async () => { await adminApi.createArea({ name: areaName, zone_id: Number(areaZoneId) }); setAreaName('') }, 'Common area added.')
                  }}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
                >
                  Add
                </button>
              </div>
              <div className="space-y-1 max-h-36 overflow-y-auto">
                {areas.map((a) => (
                  <div key={a.common_area_id} className="flex justify-between rounded-lg bg-slate-50 px-3 py-1.5">
                    <span className="font-semibold text-slate-800">{a.name}</span>
                    <span className="text-slate-500">{a.zone_name}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-3">
              <h3 className="text-sm font-bold text-slate-900">Trades ({trades.length})</h3>
              <div className="flex gap-2">
                <input value={tradeName} onChange={(e) => setTradeName(e.target.value)} placeholder="New trade name" className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5" />
                <button
                  onClick={() => exec(async () => { await adminApi.createTrade({ name: tradeName }); setTradeName('') }, 'Trade added.')}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white"
                >
                  Add
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {trades.map((t) => (
                  <span key={t.trade_id} className="rounded-lg bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                    {t.name} ({t.vendor_count})
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
