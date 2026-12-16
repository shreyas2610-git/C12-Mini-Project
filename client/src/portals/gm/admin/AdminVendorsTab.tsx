import { useState } from 'react'
import { Plus } from 'lucide-react'
import { AdminTrade, AdminVendor, adminApi } from '../../../api/endpoints/gm'
import { toggleInList } from './useGMAdmin'

interface AdminVendorsTabProps {
  vendors: AdminVendor[]
  trades: AdminTrade[]
  onError: (msg: string) => void
  onExec: (fn: () => Promise<unknown>, successMsg: string) => Promise<void>
}

export function AdminVendorsTab({
  vendors,
  trades,
  onError,
  onExec,
}: AdminVendorsTabProps) {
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

  return (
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
            if (vMaxJobs < 1) { onError('max_concurrent_jobs must be >= 1.'); return }
            if (!vTrades.length) { onError('Select at least one trade.'); return }
            onExec(async () => {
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
                          if (editVMax < 1) { onError('max_concurrent_jobs must be >= 1.'); return }
                          onExec(async () => {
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
                          onExec(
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
  )
}
