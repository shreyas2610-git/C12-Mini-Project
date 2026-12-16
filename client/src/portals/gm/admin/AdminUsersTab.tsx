import { useState } from 'react'
import { Plus } from 'lucide-react'
import { AdminFlat, AdminTrade, AdminUser, AdminZone, adminApi } from '../../../api/endpoints/gm'
import { toggleInList } from './useGMAdmin'

interface AdminUsersTabProps {
  users: AdminUser[]
  zones: AdminZone[]
  flats: AdminFlat[]
  trades: AdminTrade[]
  onError: (msg: string) => void
  onExec: (fn: () => Promise<unknown>, successMsg: string) => Promise<void>
}

export function AdminUsersTab({
  users,
  zones,
  flats,
  trades,
  onError,
  onExec,
}: AdminUsersTabProps) {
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

  return (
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
              onError('Full name, email, and phone are required.')
              return
            }
            onExec(async () => {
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
                    onChange={(e) => onExec(() => adminApi.updateUser(u.user_id, { role: e.target.value }), `Role updated for ${u.full_name}.`)}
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
                        onExec(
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
                      onExec(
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
  )
}
