import { useState, Dispatch, SetStateAction } from 'react'
import { Trash2 } from 'lucide-react'
import { AdminCategory, AdminParametersResponse, adminApi } from '../../../api/endpoints/gm'

interface AdminParametersTabProps {
  paramData: AdminParametersResponse
  paramDrafts: Record<string, string>
  setParamDrafts: Dispatch<SetStateAction<Record<string, string>>>
  categories: AdminCategory[]
  onError: (msg: string) => void
  onExec: (fn: () => Promise<unknown>, successMsg: string) => Promise<void>
}

export function AdminParametersTab({
  paramData,
  paramDrafts,
  setParamDrafts,
  categories,
  onError,
  onExec,
}: AdminParametersTabProps) {
  const [ovrKey, setOvrKey] = useState('dispute_window_days')
  const [ovrCatId, setOvrCatId] = useState('')
  const [ovrVal, setOvrVal] = useState('')

  return (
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
                      onExec(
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
              if (!ovrCatId || !ovrVal.trim()) { onError('Category and value required for override.'); return }
              onExec(async () => {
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
                      onClick={() => onExec(() => adminApi.deleteParameterOverride(o.override_id), 'Override deleted.')}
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
  )
}
