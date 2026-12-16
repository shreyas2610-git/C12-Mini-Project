import { Vendor } from '../../../api/endpoints/zm'

interface ZMVendorsTabProps {
  vendors: Vendor[]
}

export function ZMVendorsTab({ vendors }: ZMVendorsTabProps) {
  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-base font-bold text-slate-900">Vendors & Trade Capacities</h3>
        <p className="text-xs text-slate-500">
          Live workload monitoring of all active township contractors. Sorted by highest available free slots.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {vendors.map((v) => {
          const loadPercent = Math.min(100, Math.round((v.current_load / (v.capacity || 1)) * 100))
          const isFull = v.free_slots <= 0

          return (
            <div
              key={v.vendor_id}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition hover:shadow-sm"
            >
              <div className="flex items-start justify-between">
                <div>
                  <h4 className="font-bold text-slate-900">{v.company_name}</h4>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {v.trade_names.map((t, idx) => (
                      <span
                        key={idx}
                        className="rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                    isFull
                      ? 'bg-red-100 text-red-700'
                      : v.free_slots <= 1
                      ? 'bg-amber-100 text-amber-700'
                      : 'bg-emerald-100 text-emerald-700'
                  }`}
                >
                  {isFull ? 'Full' : `${v.free_slots} slots free`}
                </span>
              </div>

              <div className="mt-4 space-y-1.5">
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>Current Load: {v.current_load}</span>
                  <span>Capacity: {v.capacity} jobs</span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full transition-all ${
                      loadPercent >= 100
                        ? 'bg-red-500'
                        : loadPercent >= 75
                        ? 'bg-amber-500'
                        : 'bg-emerald-500'
                    }`}
                    style={{ width: `${loadPercent}%` }}
                  />
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
