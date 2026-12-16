import { useState, useEffect, useCallback, useMemo } from 'react'
import {
  Complaint,
  DashboardStats,
  Vendor,
  fetchZMDashboard,
  fetchZMQueue,
  fetchZMComplaints,
  fetchVendors,
  apiTakeOver,
  apiConfirm,
  apiSendBack,
  apiCloseDuplicate,
  apiVerifyFix,
  apiOrderRework,
  apiDisputeDecision,
  apiEscalate,
} from '../../../api/endpoints/zm'

export type TabType = 'queue' | 'all' | 'vendors'
export type ZMModalType =
  | 'detail'
  | 'assign'
  | 'verify'
  | 'rework'
  | 'sendback'
  | 'duplicate'
  | 'dispute'
  | 'escalate'
  | null

export function useZoneManagerDashboard() {
  const [activeTab, setActiveTab] = useState<TabType>('queue')
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [queue, setQueue] = useState<Complaint[]>([])
  const [complaints, setComplaints] = useState<Complaint[]>([])
  const [vendors, setVendors] = useState<Vendor[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  const [filterStatus, setFilterStatus] = useState<string>('')
  const [filterPriority, setFilterPriority] = useState<string>('')
  const [searchTerm, setSearchTerm] = useState<string>('')

  const [selectedTicket, setSelectedTicket] = useState<Complaint | null>(null)
  const [modalType, setModalType] = useState<ZMModalType>(null)
  const [actionLoading, setActionLoading] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [dashData, queueData, allData, vendorData] = await Promise.all([
        fetchZMDashboard(),
        fetchZMQueue(50),
        fetchZMComplaints({
          status: filterStatus || undefined,
          priority: filterPriority || undefined,
          page: 1,
          page_size: 50,
        }),
        fetchVendors(),
      ])
      setStats(dashData)
      setQueue(queueData)
      setComplaints(allData)
      setVendors(vendorData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dashboard data')
    } finally {
      setLoading(false)
    }
  }, [filterStatus, filterPriority])

  useEffect(() => {
    loadData()
  }, [loadData])

  const showNotification = useCallback((msg: string) => {
    setSuccessMsg(msg)
    setTimeout(() => setSuccessMsg(null), 4000)
  }, [])

  const openActionModal = useCallback((ticket: Complaint, type: Exclude<ZMModalType, null>) => {
    setSelectedTicket(ticket)
    setModalType(type)
  }, [])

  const closeModal = useCallback(() => {
    setSelectedTicket(null)
    setModalType(null)
  }, [])

  const runAction = useCallback(
    async (action: () => Promise<unknown>, successMessage: string, fallbackError: string) => {
      setActionLoading(true)
      try {
        await action()
        showNotification(successMessage)
        closeModal()
        loadData()
      } catch (err) {
        alert(err instanceof Error ? err.message : fallbackError)
      } finally {
        setActionLoading(false)
      }
    },
    [closeModal, loadData, showNotification]
  )

  const handleTakeOver = useCallback(
    (ticket: Complaint) =>
      runAction(
        () => apiTakeOver(ticket.complaint_id, ticket.version),
        `Ticket #${ticket.complaint_id} taken over to your desk.`,
        'Take over failed'
      ),
    [runAction]
  )

  const handleConfirm = useCallback(
    (ticket: Complaint) =>
      runAction(
        () => apiConfirm(ticket.complaint_id, ticket.version),
        `Ticket #${ticket.complaint_id} confirmed as genuine in ${stats?.zone_name || 'your zone'}.`,
        'Confirm failed'
      ),
    [runAction, stats?.zone_name]
  )

  const handleVerifySubmit = useCallback(() => {
    if (!selectedTicket) return
    return runAction(
      () => apiVerifyFix(selectedTicket.complaint_id, selectedTicket.version),
      `Ticket #${selectedTicket.complaint_id} verified. 48-hour resident confirmation clock started.`,
      'Verification failed'
    )
  }, [runAction, selectedTicket])

  const handleReworkSubmit = useCallback(
    (reworkReason: string) => {
      if (!selectedTicket || !reworkReason.trim()) {
        alert('Please enter instructions for the rework.')
        return
      }
      return runAction(
        () => apiOrderRework(selectedTicket.complaint_id, selectedTicket.version, reworkReason),
        `Rework ordered for Ticket #${selectedTicket.complaint_id}.`,
        'Rework request failed'
      )
    },
    [runAction, selectedTicket]
  )

  const handleSendBackSubmit = useCallback(
    (sendBackCode: 'Wrong zone' | 'Not genuine', sendBackReason: string) => {
      if (!selectedTicket || !sendBackReason.trim()) {
        alert('Please enter a reason for sending back the ticket.')
        return
      }
      return runAction(
        () => apiSendBack(selectedTicket.complaint_id, selectedTicket.version, sendBackCode, sendBackReason),
        `Ticket #${selectedTicket.complaint_id} sent back with reason: ${sendBackCode}.`,
        'Send-back failed'
      )
    },
    [runAction, selectedTicket]
  )

  const handleCloseDuplicateSubmit = useCallback(
    (duplicateOriginalId: string) => {
      if (!selectedTicket || !duplicateOriginalId) {
        alert('Please specify the original complaint ID.')
        return
      }
      return runAction(
        () => apiCloseDuplicate(selectedTicket.complaint_id, selectedTicket.version, Number(duplicateOriginalId)),
        `Ticket #${selectedTicket.complaint_id} closed as duplicate of #${duplicateOriginalId}.`,
        'Duplicate closure failed'
      )
    },
    [runAction, selectedTicket]
  )

  const handleDisputeSubmit = useCallback(
    (disputeDecision: 'uphold' | 'reject', disputeReason: string) => {
      if (!selectedTicket) return
      return runAction(
        () => apiDisputeDecision(selectedTicket.complaint_id, selectedTicket.version, disputeDecision, disputeReason),
        `Dispute for Ticket #${selectedTicket.complaint_id} resolved (${disputeDecision}).`,
        'Dispute decision failed'
      )
    },
    [runAction, selectedTicket]
  )

  const handleEscalateSubmit = useCallback(
    (escalateReason: string) => {
      if (!selectedTicket || !escalateReason.trim()) {
        alert('Please enter an escalation reason.')
        return
      }
      return runAction(
        () => apiEscalate(selectedTicket.complaint_id, selectedTicket.version, escalateReason),
        `Ticket #${selectedTicket.complaint_id} escalated to GM's desk.`,
        'Escalation failed'
      )
    },
    [runAction, selectedTicket]
  )

  const filteredComplaints = useMemo(
    () =>
      complaints?.filter((c) => {
        if (!searchTerm) return true
        const term = searchTerm.toLowerCase()
        return (
          c.description.toLowerCase().includes(term) ||
          (c.title && c.title.toLowerCase().includes(term)) ||
          (c.tower_name && c.tower_name.toLowerCase().includes(term)) ||
          (c.category_name && c.category_name.toLowerCase().includes(term)) ||
          String(c.complaint_id).includes(term)
        )
      }) ?? [],
    [complaints, searchTerm]
  )

  return {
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
  }
}
