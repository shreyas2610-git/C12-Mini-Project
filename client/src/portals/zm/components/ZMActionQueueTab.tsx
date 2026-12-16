import {
  Check,
  CheckCircle2,
  CornerUpLeft,
  Flame,
  MapPin,
  RefreshCw,
  RotateCcw,
  UserCheck,
} from 'lucide-react'
import { Complaint } from '../../../api/endpoints/zm'
import { ZMModalType } from '../hooks/useZoneManagerDashboard'

interface ZMActionQueueTabProps {
  queue: Complaint[]
  zoneName?: string
  loading: boolean
  actionLoading: boolean
  onConfirm: (ticket: Complaint) => void
  onTakeOver: (ticket: Complaint) => void
  onOpenModal: (ticket: Complaint, type: Exclude<ZMModalType, null>) => void
}

export function ZMActionQueueTab({
  queue,
  zoneName,
  loading,
  actionLoading,
  onConfirm,
  onTakeOver,
  onOpenModal,
}: ZMActionQueueTabProps) {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-base font-bold text-slate-900">Immediate Action Queue</h3>
          <p className="text-xs text-slate-500">
            Tickets needing your decision, sorted deterministically by Queue Score S (Severity × Urgency) + FIFO.
          </p>
        </div>
        <span className="text-xs text-slate-400">Total in queue: {queue.length}</span>
      </div>

      {loading && queue.length === 0 ? (
        <div className="flex h-48 items-center justify-center rounded-2xl border border-slate-200 bg-white">
          <RefreshCw className="h-6 w-6 animate-spin text-slate-400" />
        </div>
      ) : queue.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center">
          <CheckCircle2 className="mx-auto h-12 w-12 text-emerald-500" />
          <h4 className="mt-3 text-base font-semibold text-slate-900">Your Action Queue is Clear!</h4>
          <p className="mt-1 text-sm text-slate-500">
            No tickets currently require immediate Zone Manager review in {zoneName || 'this zone'}.
          </p>
        </div>
      ) : (
        <div className="grid gap-3">
          {queue.map((item) => {
            const isBreached = item.queue_score && item.queue_score >= 10
            const isTriage = item.phase === 'Triage'
            const isVerifying = item.phase === 'Verifying'
            const isDisputed = item.status === 'Disputed'

            return (
              <div
                key={item.complaint_id}
                className="group rounded-xl border border-slate-200 bg-white p-5 shadow-xs transition hover:border-slate-300 hover:shadow-sm"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono text-xs font-bold text-slate-500">
                        #{item.complaint_id}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                          item.priority === 'Critical'
                            ? 'bg-red-100 text-red-700'
                            : item.priority === 'High'
                            ? 'bg-amber-100 text-amber-700'
                            : item.priority === 'Low'
                            ? 'bg-slate-100 text-slate-700'
                            : 'bg-blue-100 text-blue-700'
                        }`}
                      >
                        {item.priority || item.category_severity || 'Medium'}
                      </span>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {item.category_name}
                      </span>
                      {item.status === 'Disputed' ? (
                        <span className="rounded-md bg-purple-100 px-2 py-0.5 text-xs font-bold text-purple-700">
                          Disputed
                        </span>
                      ) : (
                        <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-700">
                          {item.status} / {item.phase || 'N/A'}
                        </span>
                      )}
                      {isBreached && (
                        <span className="flex items-center gap-1 rounded-md bg-red-500 px-2 py-0.5 text-xs font-bold text-white">
                          <Flame className="h-3 w-3" /> SLA BREACH
                        </span>
                      )}
                    </div>

                    <h4 className="text-sm font-semibold text-slate-900 group-hover:text-indigo-600 transition">
                      {item.description}
                    </h4>

                    <div className="flex items-center gap-3 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5 text-slate-400" />
                        {item.location_type === 'Flat'
                          ? `Tower ${item.tower_name || ''} - Flat ${item.flat_number || ''}`
                          : `Common Area: ${item.common_area_name || ''}`}
                      </span>
                      <span>•</span>
                      <span>
                        Queue Score S: <strong className="text-slate-800">{item.queue_score ?? 'N/A'}</strong>
                      </span>
                      <span>•</span>
                      <span>Handler: <strong className="text-slate-700">{item.handler}</strong></span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 flex-wrap self-end sm:self-center">
                    {isTriage && (
                      <>
                        {!item.confirmed_at && (
                          <button
                            onClick={() => onConfirm(item)}
                            disabled={actionLoading}
                            className="flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 transition"
                          >
                            <Check className="h-3.5 w-3.5" /> Confirm
                          </button>
                        )}
                        <button
                          onClick={() => onOpenModal(item, 'assign')}
                          className="flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 transition"
                        >
                          Assign Vendors
                        </button>
                        <button
                          onClick={() => onOpenModal(item, 'sendback')}
                          className="flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition"
                        >
                          <CornerUpLeft className="h-3.5 w-3.5" /> Send Back
                        </button>
                      </>
                    )}

                    {isVerifying && (
                      <>
                        <button
                          onClick={() => onOpenModal(item, 'verify')}
                          className="flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 transition"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" /> Verify Fix
                        </button>
                        <button
                          onClick={() => onOpenModal(item, 'rework')}
                          className="flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100 transition"
                        >
                          <RotateCcw className="h-3.5 w-3.5" /> Order Rework
                        </button>
                      </>
                    )}

                    {isDisputed && (
                      <button
                        onClick={() => onOpenModal(item, 'dispute')}
                        className="flex items-center gap-1 rounded-lg bg-purple-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-purple-700 transition"
                      >
                        Resolve Dispute
                      </button>
                    )}

                    {item.handler !== 'ZM' && (
                      <button
                        onClick={() => onTakeOver(item)}
                        disabled={actionLoading}
                        className="flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 transition"
                      >
                        <UserCheck className="h-3.5 w-3.5" /> Take Over
                      </button>
                    )}

                    <button
                      onClick={() => onOpenModal(item, 'detail')}
                      className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 transition"
                    >
                      Details
                    </button>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
