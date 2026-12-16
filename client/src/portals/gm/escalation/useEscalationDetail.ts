import { useState, useEffect, useCallback } from 'react'
import {
  AdminVendor,
  GMEscalationDetail,
  fetchGMEscalationDetail,
} from '../../../api/endpoints/gm'

export type EscalationActionMode =
  | 'resolve'
  | 'sendback'
  | 'reassign'
  | 'personal'
  | 'reopen'
  | 'dispute'
  | null

export function useEscalationDetail(
  complaintId: number,
  vendors: AdminVendor[],
  onRefresh: () => void,
) {
  const [ticket, setTicket] = useState<GMEscalationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [mode, setMode] = useState<EscalationActionMode>(null)

  const [resolution, setResolution] = useState<'Resolved' | 'Invalid' | 'Duplicate' | 'Unresolved'>('Resolved')
  const [resolveNote, setResolveNote] = useState('')
  const [duplicateOf, setDuplicateOf] = useState('')
  const [sendBackReason, setSendBackReason] = useState('')

  const [priority, setPriority] = useState<'Low' | 'Medium' | 'High' | 'Critical'>('High')
  const [dueAtLocal, setDueAtLocal] = useState('')
  const [reassignReason, setReassignReason] = useState('')
  const [roleAssignments, setRoleAssignments] = useState<Record<number, number>>({})
  const [extraTradeId, setExtraTradeId] = useState<string>('')

  const [personalNote, setPersonalNote] = useState('')
  const [personalCloseRes, setPersonalCloseRes] = useState<'Resolved' | 'Unresolved' | 'Invalid'>('Resolved')
  const [reopenReason, setReopenReason] = useState('')
  const [disputeDecision, setDisputeDecision] = useState<'uphold' | 'reject'>('uphold')
  const [disputeReason, setDisputeReason] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await fetchGMEscalationDetail(complaintId)
      setTicket(data)
      setPriority((data.priority as 'Low' | 'Medium' | 'High' | 'Critical') || 'High')
      const initialRoles: Record<number, number> = {}
      data.roles.forEach((r) => {
        if (r.vendor_id) {
          initialRoles[r.trade_id] = r.vendor_id
        } else {
          const match = vendors.find((v) => v.is_active && v.trade_ids.includes(r.trade_id))
          if (match) initialRoles[r.trade_id] = match.vendor_id
        }
      })
      setRoleAssignments(initialRoles)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load ticket detail.')
    } finally {
      setLoading(false)
    }
  }, [complaintId, vendors])

  useEffect(() => {
    load()
  }, [load])

  async function runAction(fn: () => Promise<GMEscalationDetail>, msg: string) {
    setSubmitting(true)
    setError(null)
    try {
      const updated = await fn()
      setTicket(updated)
      setToast(msg)
      setMode(null)
      onRefresh()
      setTimeout(() => setToast(null), 4000)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed.')
    } finally {
      setSubmitting(false)
    }
  }

  function addTradeToAssign() {
    const tid = Number(extraTradeId)
    if (!tid || roleAssignments[tid] !== undefined) return
    const firstActive = vendors.find((v) => v.is_active && v.trade_ids.includes(tid))
    setRoleAssignments((prev) => ({
      ...prev,
      [tid]: firstActive ? firstActive.vendor_id : 0,
    }))
    setExtraTradeId('')
  }

  return {
    ticket,
    loading,
    error,
    toast,
    submitting,
    mode,
    setMode,
    resolution,
    setResolution,
    resolveNote,
    setResolveNote,
    duplicateOf,
    setDuplicateOf,
    sendBackReason,
    setSendBackReason,
    priority,
    setPriority,
    dueAtLocal,
    setDueAtLocal,
    reassignReason,
    setReassignReason,
    roleAssignments,
    setRoleAssignments,
    extraTradeId,
    setExtraTradeId,
    personalNote,
    setPersonalNote,
    personalCloseRes,
    setPersonalCloseRes,
    reopenReason,
    setReopenReason,
    disputeDecision,
    setDisputeDecision,
    disputeReason,
    setDisputeReason,
    runAction,
    addTradeToAssign,
  }
}
