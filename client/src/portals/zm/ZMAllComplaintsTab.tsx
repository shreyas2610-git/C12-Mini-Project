import { Search } from 'lucide-react'
import { Complaint } from '../../api/endpoints/zm'
import { ZMModalType } from './useZMDashboard'

interface ZMAllComplaintsTabProps {
  complaints: Complaint[]
  searchTerm: string
  filterStatus: string
  filterPriority: string
  onSearchChange: (val: string) => void
  onStatusChange: (val: string) => void
  onPriorityChange: (val: string) => void
  onOpenModal: (ticket: Complaint, type: Exclude<ZMModalType, null>) => void
}

export function ZMAllComplaintsTab({
  complaints,
  searchTerm,
  filterStatus,
  filterPriority,
  onSearchChange,
  onStatusChange,
  onPriorityChange,
  onOpenModal,
}: ZMAllComplaintsTabProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            placeholder="Search by description, ID, tower..."
            value={searchTerm}
            onChange={(e) => onSearchChange(e.target.value)}
            className="w-full rounded-lg border border-slate-200 pl-9 pr-4 py-1.5 text-xs text-slate-800 placeholder-slate-400 focus:border-indigo-500 focus:outline-hidden"
          />
        </div>

        <div className="flex items-center gap-2">
          <select
            value={filterStatus}
            onChange={(e) => onStatusChange(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-indigo-500 focus:outline-hidden"
          >
            <option value="">All Statuses</option>
            <option value="Reported">Reported</option>
            <option value="In Progress">In Progress</option>
            <option value="Under Review">Under Review</option>
            <option value="Closed">Closed</option>
            <option value="Disputed">Disputed</option>
          </select>

          <select
            value={filterPriority}
            onChange={(e) => onPriorityChange(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 focus:border-indigo-500 focus:outline-hidden"
          >
            <option value="">All Priorities</option>
            <option value="Critical">Critical</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>
        </div>
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
          <thead className="bg-slate-50 font-semibold text-slate-600">
            <tr>
              <th className="px-4 py-3">ID</th>
              <th className="px-4 py-3">Complaint</th>
              <th className="px-4 py-3">Location</th>
              <th className="px-4 py-3">Status / Phase</th>
              <th className="px-4 py-3">Priority</th>
              <th className="px-4 py-3">Handler</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {complaints.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-slate-400">
                  No complaints match your filters in this zone.
                </td>
              </tr>
            ) : (
              complaints.map((c) => (
                <tr key={c.complaint_id} className="hover:bg-slate-50/80 transition">
                  <td className="px-4 py-3 font-mono font-medium text-slate-500">#{c.complaint_id}</td>
                  <td className="px-4 py-3">
                    <p className="font-semibold text-slate-800 line-clamp-1">{c.description}</p>
                    <span className="text-[11px] text-slate-400">{c.category_name}</span>
                  </td>
                  <td className="px-4 py-3 text-slate-600">
                    {c.location_type === 'Flat'
                      ? `T-${c.tower_name} F-${c.flat_number}`
                      : c.common_area_name}
                  </td>
                  <td className="px-4 py-3">
                    <span className="inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                      {c.status} {c.phase ? `(${c.phase})` : ''}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        c.priority === 'Critical'
                          ? 'bg-red-100 text-red-700'
                          : c.priority === 'High'
                          ? 'bg-amber-100 text-amber-700'
                          : 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {c.priority || 'Medium'}
                    </span>
                  </td>
                  <td className="px-4 py-3 font-medium text-slate-600">{c.handler}</td>
                  <td className="px-4 py-3 text-right">
                    <button
                      onClick={() => onOpenModal(c, 'detail')}
                      className="rounded-md border border-slate-200 px-2 py-1 font-medium text-slate-600 hover:bg-slate-100 transition"
                    >
                      Manage
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
