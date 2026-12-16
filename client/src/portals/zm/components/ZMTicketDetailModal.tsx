import { X } from 'lucide-react'
import { Complaint } from '../../../api/endpoints/zm'
import { ZMModalType } from '../hooks/useZoneManagerDashboard'

interface ZMTicketDetailModalProps {
  ticket: Complaint
  actionLoading: boolean
  onClose: () => void
  onConfirm: (ticket: Complaint) => void
  onOpenModal: (ticket: Complaint, type: Exclude<ZMModalType, null>) => void
}

export function ZMTicketDetailModal({
  ticket,
  actionLoading,
  onClose,
  onConfirm,
  onOpenModal,
}: ZMTicketDetailModalProps) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="w-full max-w-2xl rounded-2xl bg-white p-6 shadow-xl max-h-[90vh] overflow-y-auto space-y-5">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <span className="font-mono text-xs font-bold text-slate-400">
              Complaint #{ticket.complaint_id}
            </span>
            <h3 className="text-lg font-bold text-slate-900">{ticket.category_name}</h3>
          </div>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="rounded-xl bg-slate-50 p-4 text-xs space-y-2">
          <p className="text-sm font-medium text-slate-800">{ticket.description}</p>
          <div className="grid grid-cols-2 gap-2 text-slate-500 pt-2 border-t border-slate-200">
            <div>
              <strong>Location: </strong>
              {ticket.location_type === 'Flat'
                ? `Tower ${ticket.tower_name} Flat ${ticket.flat_number}`
                : ticket.common_area_name}
            </div>
            <div>
              <strong>Status / Phase: </strong>
              {ticket.status} ({ticket.phase || 'N/A'})
            </div>
            <div>
              <strong>Priority: </strong>
              {ticket.priority || ticket.category_severity}
            </div>
            <div>
              <strong>Handler: </strong>
              {ticket.handler}
            </div>
            <div>
              <strong>Reopen Count: </strong>
              {ticket.reopen_count} / 2
            </div>
            <div>
              <strong>Send-Back Count: </strong>
              {ticket.send_back_count}
            </div>
          </div>
        </div>

        {ticket.roles.length > 0 && (
          <div>
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">Assigned Roles</h4>
            <div className="space-y-2">
              {ticket.roles.map((r) => (
                <div
                  key={r.ticket_role_id}
                  className="flex items-center justify-between rounded-lg border border-slate-200 p-3 text-xs"
                >
                  <div>
                    <span className="font-semibold text-slate-800">{r.trade_name}</span>
                    <p className="text-slate-500">{r.vendor_name || 'No vendor assigned yet'}</p>
                  </div>
                  <span className="rounded-md bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                    {r.role_status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
          {ticket.phase === 'Triage' && (
            <>
              {!ticket.confirmed_at && (
                <button
                  onClick={() => onConfirm(ticket)}
                  disabled={actionLoading}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                >
                  Confirm Genuine
                </button>
              )}
              <button
                onClick={() => onOpenModal(ticket, 'assign')}
                className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Assign Vendors
              </button>
              <button
                onClick={() => onOpenModal(ticket, 'sendback')}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Send Back
              </button>
              <button
                onClick={() => onOpenModal(ticket, 'duplicate')}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Close as Duplicate
              </button>
            </>
          )}

          {ticket.phase === 'Verifying' && (
            <>
              <button
                onClick={() => onOpenModal(ticket, 'verify')}
                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                Verify Fix
              </button>
              <button
                onClick={() => onOpenModal(ticket, 'rework')}
                className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
              >
                Order Rework
              </button>
            </>
          )}

          <button
            onClick={() => onOpenModal(ticket, 'escalate')}
            className="rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-100"
          >
            Escalate to GM
          </button>
        </div>
      </div>
    </div>
  )
}
