import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Clock,
  Filter,
  LogOut,
  RefreshCw,
  Users,
} from 'lucide-react'
import { clearSession, UserSession } from '../../session/useSession'
import { AssignVendorsModal } from './AssignVendorsModal'
import { ZMActionQueueTab } from './components/ZMActionQueueTab'
import {
  ZMCloseDuplicateModal,
  ZMDisputeModal,
  ZMEscalateModal,
  ZMReworkModal,
  ZMSendBackModal,
  ZMVerifyModal,
} from './components/ZMActionModals'
import { ZMComplaintsTab } from './components/ZMComplaintsTab'
import { ZMMetricsGrid } from './components/ZMMetricsGrid'
import { ZMTicketDetailModal } from './components/ZMTicketDetailModal'
import { ZMVendorsTab } from './components/ZMVendorsTab'
import { useZoneManagerDashboard } from './hooks/useZoneManagerDashboard'

interface ZMDashboardProps {
  user: UserSession
  onNavigate: (page: string) => void
}

export function ZoneManagerDashboard({ user, onNavigate }: ZMDashboardProps) {
  const {
    activeTab,
    setActiveTab,
    stats,
    queue,
    vendors,
    loading,
    error,
    successMsg,
    filterStatus,
    setFilterStatus,
    filterPriority,
    setFilterPriority,
    searchTerm,
    setSearchTerm,
    filteredComplaints,
    selectedTicket,
    modalType,
    setModalType,
    actionLoading,
    loadData,
    showNotification,
    openActionModal,
    closeModal,
    handleTakeOver,
    handleConfirm,
    handleVerifySubmit,
    handleReworkSubmit,
    handleSendBackSubmit,
    handleCloseDuplicateSubmit,
    handleDisputeSubmit,
    handleEscalateSubmit,
  } = useZoneManagerDashboard()

  function handleLogout() {
    clearSession()
    onNavigate('login')
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white shadow-xs">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
              <Building2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-slate-900">Zone Manager Portal</span>
                <span className="inline-flex items-center rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-700/10">
                  {stats?.zone_name || user.zone_name || 'Unassigned'}
                </span>
              </div>
              <p className="text-xs text-slate-500">
                Logged in as <span className="font-medium text-slate-700">{user.full_name}</span> ({user.role})
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={() => loadData()}
              disabled={loading}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-xs hover:bg-slate-50 transition"
              title="Refresh Queue and Metrics"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600 shadow-xs hover:border-red-200 hover:bg-red-50 hover:text-red-600 transition"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          </div>
        </div>
      </header>

      {successMsg && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-3 text-sm font-medium text-white shadow-lg animate-bounce">
          <CheckCircle2 className="h-5 w-5" />
          <span>{successMsg}</span>
        </div>
      )}

      <main className="mx-auto max-w-7xl px-6 py-6 space-y-6">
        {stats && <ZMMetricsGrid stats={stats} />}

        <div className="flex border-b border-slate-200">
          <button
            onClick={() => setActiveTab('queue')}
            className={`flex items-center gap-2 border-b-2 px-5 py-3 text-sm font-semibold transition ${
              activeTab === 'queue'
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Clock className="h-4 w-4" />
            Priority Action Queue (Rule C11)
            {queue.length > 0 && (
              <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-xs text-indigo-700">
                {queue.length}
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveTab('all')}
            className={`flex items-center gap-2 border-b-2 px-5 py-3 text-sm font-semibold transition ${
              activeTab === 'all'
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Filter className="h-4 w-4" />
            All Zone Complaints
          </button>

          <button
            onClick={() => setActiveTab('vendors')}
            className={`flex items-center gap-2 border-b-2 px-5 py-3 text-sm font-semibold transition ${
              activeTab === 'vendors'
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Users className="h-4 w-4" />
            Vendors Load & Capacity
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 flex items-center gap-2">
            <AlertTriangle className="h-5 w-5 text-red-600 flex-shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {activeTab === 'queue' && (
          <ZMActionQueueTab
            queue={queue}
            zoneName={stats?.zone_name}
            loading={loading}
            actionLoading={actionLoading}
            onConfirm={handleConfirm}
            onTakeOver={handleTakeOver}
            onOpenModal={openActionModal}
          />
        )}

        {activeTab === 'all' && (
          <ZMComplaintsTab
            complaints={filteredComplaints}
            searchTerm={searchTerm}
            filterStatus={filterStatus}
            filterPriority={filterPriority}
            onSearchTermChange={setSearchTerm}
            onFilterStatusChange={setFilterStatus}
            onFilterPriorityChange={setFilterPriority}
            onOpenDetail={(c) => openActionModal(c, 'detail')}
          />
        )}

        {activeTab === 'vendors' && <ZMVendorsTab vendors={vendors} />}
      </main>

      {modalType === 'detail' && selectedTicket && (
        <ZMTicketDetailModal
          ticket={selectedTicket}
          actionLoading={actionLoading}
          onClose={closeModal}
          onConfirm={handleConfirm}
          onOpenModal={openActionModal}
        />
      )}

      {modalType === 'assign' && selectedTicket && (
        <AssignVendorsModal
          ticket={selectedTicket}
          onClose={closeModal}
          onAssigned={(cid) => {
            showNotification(`Vendors assigned to Ticket #${cid} successfully.`)
            closeModal()
            loadData()
          }}
          onTicketReload={() => loadData()}
          onEscalateRequested={() => setModalType('escalate')}
        />
      )}

      {modalType === 'verify' && selectedTicket && (
        <ZMVerifyModal
          ticket={selectedTicket}
          actionLoading={actionLoading}
          onClose={closeModal}
          onSubmit={handleVerifySubmit}
        />
      )}

      {modalType === 'rework' && selectedTicket && (
        <ZMReworkModal
          ticket={selectedTicket}
          actionLoading={actionLoading}
          onClose={closeModal}
          onSubmit={handleReworkSubmit}
        />
      )}

      {modalType === 'sendback' && selectedTicket && (
        <ZMSendBackModal
          actionLoading={actionLoading}
          onClose={closeModal}
          onSubmit={handleSendBackSubmit}
        />
      )}

      {modalType === 'duplicate' && selectedTicket && (
        <ZMCloseDuplicateModal
          actionLoading={actionLoading}
          onClose={closeModal}
          onSubmit={handleCloseDuplicateSubmit}
        />
      )}

      {modalType === 'dispute' && selectedTicket && (
        <ZMDisputeModal
          actionLoading={actionLoading}
          onClose={closeModal}
          onSubmit={handleDisputeSubmit}
        />
      )}

      {modalType === 'escalate' && selectedTicket && (
        <ZMEscalateModal
          ticket={selectedTicket}
          actionLoading={actionLoading}
          onClose={closeModal}
          onSubmit={handleEscalateSubmit}
        />
      )}
    </div>
  )
}
