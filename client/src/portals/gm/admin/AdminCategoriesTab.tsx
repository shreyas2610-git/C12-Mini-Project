import { useState } from 'react'
import { AdminCategory, AdminTrade, adminApi } from '../../../api/endpoints/gm'

interface AdminCategoriesTabProps {
  categories: AdminCategory[]
  trades: AdminTrade[]
  onError: (msg: string) => void
  onExec: (fn: () => Promise<unknown>, successMsg: string) => Promise<void>
}

export function AdminCategoriesTab({
  categories,
  trades,
  onError,
  onExec,
}: AdminCategoriesTabProps) {
  const [catName, setCatName] = useState('')
  const [catSeverity, setCatSeverity] = useState<'Low' | 'Medium' | 'High' | 'Critical'>('Medium')
  const [catLevel, setCatLevel] = useState(2)
  const [catPoints, setCatPoints] = useState(24)
  const [catRespSla, setCatRespSla] = useState(6)
  const [catResSla, setCatResSla] = useState(48)
  const [catTradeId, setCatTradeId] = useState('')
  const [catSensitive, setCatSensitive] = useState(false)
  const [editingCatId, setEditingCatId] = useState<number | null>(null)

  return (
    <div className="space-y-5">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 space-y-4">
        <h3 className="text-sm font-bold text-slate-900">
          {editingCatId ? `Edit Category #${editingCatId}` : 'Create Category'} (SLA changes apply to new tickets only)
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
          <input value={catName} onChange={(e) => setCatName(e.target.value)} placeholder="Category name *" className="rounded-lg border border-slate-300 px-3 py-2" />
          <select value={catSeverity} onChange={(e) => setCatSeverity(e.target.value as 'Low' | 'Medium' | 'High' | 'Critical')} className="rounded-lg border border-slate-300 px-3 py-2">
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
              if (!catName.trim()) { onError('Category name required.'); return }
              if (catRespSla <= 0 || catResSla <= 0) { onError('SLA hours must be > 0.'); return }
              if (catPoints < 12 || catPoints > 60) { onError('Severity weight must be between 12 and 60.'); return }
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
                onExec(async () => {
                  await adminApi.updateCategory(editingCatId, payload)
                  setEditingCatId(null)
                  setCatName('')
                }, 'Category updated (applies to new complaints).')
              } else {
                onExec(async () => {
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
  )
}
