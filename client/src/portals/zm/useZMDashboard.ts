import { useState, useEffect, useCallback } from 'react'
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
} from '../../api/endpoints/zm'

export type ZMTabType = 'queue' | 'all' | 'vendors'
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

export function useZMDashboard() {
  const [activeTab, setActiveTab] = useState<ZMTabType>('queue')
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

  const [reworkReason, setReworkReason] = useState<string>('')
  const [sendBackCode, setSendBackCode] = useState<'Wrong zone' | 'Not genuine'>('Wrong zone')
  const [sendBackReason, setSendBackReason] = useState<string>('')
  const [duplicateOriginalId, setDuplicateOriginalId] = useState<string>('')
  const [disputeDecision, setDisputeDecision] = useState<'uphold' | 'reject'>('uphold')
  const [disputeReason, setDisputeReason] = useState<string>('')
  const [escalateReason, setEscalateReason] = useState<string>('')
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

  function showNotification(msg: string) {
    setSuccessMsg(msg)
    setTimeout(() => setSuccessMsg(null), 4000)
  }

  function openActionModal(ticket: Complaint, type: Exclude<ZMModalType, null>) {
    setSelectedTicket(ticket)
    setModalType(type)
  }

  function closeModal() {
    setSelectedTicket(null)
    setModalType(null)
    setReworkReason('')
    setSendBackReason('')
    setDuplicateOriginalId('')
    setDisputeReason('')
    setEscalateReason('')
  }

  async function runTicketAction(fn: () => Promise<unknown>, successMessage: string, fallbackError: string) {
    setActionLoading(true)
    try {
      await fn()
      showNotification(successMessage)
      closeModal()
      loadData()
    } catch (err) {
      alert(err instanceof Error ? err.message : fallbackError)
    } finally {
      setActionLoading(false)
    }
  }

  async function handleTakeOver(ticket: Complaint) {
    await runTicketAction(
      () => apiTakeOver(ticket.complaint_id, ticket.version),
      `Ticket #${ticket.complaint_id} taken over to your desk.`,
      'Take over failed',
    )
  }

  async function handleConfirm(ticket: Complaint) {
    await runTicketAction(
      () => apiConfirm(ticket.complaint_id, ticket.version),
      `Ticket #${ticket.complaint_id} confirmed as genuine in ${stats?.zone_name || 'your zone'}.`,
      'Confirm failed',
    )
  }

  async function handleVerifySubmit() {
    if (!selectedTicket) return
    await runTicketAction(
      () => apiVerifyFix(selectedTicket.complaint_id, selectedTicket.version),
      `Ticket #${selectedTicket.complaint_id} verified. 48-hour resident confirmation clock started.`,
      'Verification failed',
    )
  }

  async function handleReworkSubmit() {
    if (!selectedTicket || !reworkReason.trim()) {
      alert('Please enter instructions for the rework.')
      return
    }
    await runTicketAction(
      () => apiOrderRework(selectedTicket.complaint_id, selectedTicket.version, reworkReason),
      `Rework ordered for Ticket #${selectedTicket.complaint_id}.`,
      'Rework request failed',
    )
  }

  async function handleSendBackSubmit() {
    if (!selectedTicket || !sendBackReason.trim()) {
      alert('Please enter a reason for sending back the ticket.')
      return
    }
    await runTicketAction(
      () => apiSendBack(selectedTicket.complaint_id, selectedTicket.version, sendBackCode, sendBackReason),
      `Ticket #${selectedTicket.complaint_id} sent back with reason: ${sendBackCode}.`,
      'Send-back failed',
    )
  }

  async function handleCloseDuplicateSubmit() {
    if (!selectedTicket || !duplicateOriginalId) {
      alert('Please specify the original complaint ID.')
      return
    }
    await runTicketAction(
      () => apiCloseDuplicate(selectedTicket.complaint_id, selectedTicket.version, Number(duplicateOriginalId)),
      `Ticket #${selectedTicket.complaint_id} closed as duplicate of #${duplicateOriginalId}.`,
      'Duplicate closure failed',
    )
  }

  async function handleDisputeSubmit() {
    if (!selectedTicket) return
    await runTicketAction(
      () => apiDisputeDecision(selectedTicket.complaint_id, selectedTicket.version, disputeDecision, disputeReason),
      `Dispute for Ticket #${selectedTicket.complaint_id} resolved (${disputeDecision}).`,
      'Dispute decision failed',
    )
  }

  async function handleEscalateSubmit() {
    if (!selectedTicket || !escalateReason.trim()) {
      alert('Please enter an escalation reason.')
      return
    }
    await runTicketAction(
      () => apiEscalate(selectedTicket.complaint_id, selectedTicket.version, escalateReason),
      `Ticket #${selectedTicket.complaint_id} escalated to GM's desk.`,
      'Escalation failed',
    )
  }

  const filteredComplaints = complaints?.filter((c) => {
    if (!searchTerm) return true
    const term = searchTerm.toLowerCase()
    return (
      c.description.toLowerCase().includes(term) ||
      (c.title && c.title.toLowerCase().includes(term)) ||
      (c.tower_name && c.tower_name.toLowerCase().includes(term)) ||
      (c.category_name && c.category_name.toLowerCase().includes(term)) ||
      String(c.complaint_id).includes(term)
    )
  }) ?? []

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
    selectedTicket,
    modalType,
    setModalType,
    reworkReason,
    setReworkReason,
    sendBackCode,
    setSendBackCode,
    sendBackReason,
    setSendBackReason,
    duplicateOriginalId,
    setDuplicateOriginalId,
    disputeDecision,
    setDisputeDecision,
    disputeReason,
    setDisputeReason,
    escalateReason,
    setEscalateReason,
    actionLoading,
    filteredComplaints,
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
