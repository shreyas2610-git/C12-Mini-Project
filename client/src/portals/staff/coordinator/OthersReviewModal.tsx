import { useState } from 'react'
import {
  X,
  AlertCircle,
  Sparkles,
  FolderSync,
  SlidersHorizontal,
  Clock,
  Zap,
  ChevronDown,
  ChevronUp,
} from 'lucide-react'
import {
  Category,
  Complaint,
  changeCategory,
  reviewOthersComplaint,
} from '../../../api/endpoints/complaints'
import { Trade } from '../../../api/endpoints/lookup'

interface OthersReviewModalProps {
  complaint: Complaint
  categories: Category[]
  trades: Trade[]
  onClose: () => void
  onSuccess: () => void
}

type ReviewMode = 'SET_PRIORITY' | 'ASSIGN_CATEGORY'
type PriorityLevel = 'Low' | 'Medium' | 'High' | 'Critical'

const SLA_PRESETS = [4, 12, 24, 48, 72, 120]

function computeScorePreview(
  priority: PriorityLevel,
  resolutionSlaH: number,
  urgentFlag: boolean
): { score: number; defaultRespH: number } {
  const sla = Number.isFinite(resolutionSlaH) && resolutionSlaH > 0 ? resolutionSlaH : 72
  let base = 24
  let defaultRespH = 6

  if (priority === 'Critical') {
    base = sla <= 4 ? 60 : sla <= 12 ? 58 : sla <= 24 ? 56 : 54
    defaultRespH = 1
  } else if (priority === 'High') {
    base = sla <= 12 ? 48 : sla <= 24 ? 46 : sla <= 48 ? 44 : 42
    defaultRespH = 2
  } else if (priority === 'Medium') {
    base = sla <= 24 ? 36 : sla <= 48 ? 32 : sla <= 72 ? 24 : 20
    defaultRespH = 6
  } else {
    base = sla <= 48 ? 18 : sla <= 72 ? 16 : sla <= 120 ? 12 : 10
    defaultRespH = 12
  }

  return { score: base + (urgentFlag ? 15 : 0), defaultRespH }
}

function defaultResolutionForPriority(p: PriorityLevel): number {
  switch (p) {
    case 'Critical':
      return 4
    case 'High':
      return 12
    case 'Medium':
      return 48
    case 'Low':
      return 120
  }
}

export function OthersReviewModal({
  complaint,
  categories,
  trades,
  onClose,
  onSuccess,
}: OthersReviewModalProps) {
  const [mode, setMode] = useState<ReviewMode>('SET_PRIORITY')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Mode 1: Set Priority & Resolution SLA
  const [priority, setPriority] = useState<PriorityLevel>(complaint.urgent_flag ? 'High' : 'Medium')
  const [resolutionSlaH, setResolutionSlaH] = useState<number>(complaint.urgent_flag ? 12 : 48)
  const [selectedTradeId, setSelectedTradeId] = useState<number | ''>('')
  const [isSensitive, setIsSensitive] = useState(false)
  const [note, setNote] = useState('')

  // Optional 3-question Coordinator assessment helper
  const [showHelper, setShowHelper] = useState(false)
  const [qRisk, setQRisk] = useState<12 | 24 | 48>(12)
  const [qDisruption, setQDisruption] = useState<0 | 6 | 12>(0)
  const [qImpact, setQImpact] = useState<0 | 6 | 12>(0)

  // Mode 2: Reclassify into standard category
  const standardCategories = categories.filter(
    (c) => c.name.trim().toLowerCase() !== 'other' && c.name.trim().toLowerCase() !== 'others'
  )
  const [targetCategoryId, setTargetCategoryId] = useState<number | ''>(
    standardCategories[0]?.category_id ?? ''
  )

  const selectedStandardCat = standardCategories.find(
    (c) => c.category_id === Number(targetCategoryId)
  )

  const { score: previewScore, defaultRespH } = computeScorePreview(
    priority,
    resolutionSlaH,
    complaint.urgent_flag
  )

  function applyAssessmentHelper(risk: 12 | 24 | 48, disruption: 0 | 6 | 12, impact: 0 | 6 | 12) {
    setQRisk(risk)
    setQDisruption(disruption)
    setQImpact(impact)
    const total = Math.min(60, risk + disruption + impact)
    let recPriority: PriorityLevel = 'Low'
    let recSla = 120
    if (total >= 54) {
      recPriority = 'Critical'
      recSla = 4
    } else if (total >= 42) {
      recPriority = 'High'
      recSla = 12
    } else if (total >= 24) {
      recPriority = 'Medium'
      recSla = total >= 34 ? 24 : 48
    }
    setPriority(recPriority)
    setResolutionSlaH(recSla)
  }

  function handlePrioritySelect(p: PriorityLevel) {
    setPriority(p)
    setResolutionSlaH(defaultResolutionForPriority(p))
  }

  async function handleSavePriorityReview() {
    if (!Number.isFinite(resolutionSlaH) || resolutionSlaH < 1 || resolutionSlaH > 720) {
      setError('Resolution SLA must be between 1 and 720 hours.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await reviewOthersComplaint(complaint.complaint_id, {
        priority,
        resolution_sla_h: Math.round(resolutionSlaH),
        trade_id: selectedTradeId === '' ? null : Number(selectedTradeId),
        is_sensitive: isSensitive,
        note: note.trim() || null,
      })
      onSuccess()
    } catch (err: any) {
      setError(err.message || 'Failed to save priority review')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleAssignCategory() {
    if (!targetCategoryId) {
      setError('Please choose a standard category.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await changeCategory(complaint.complaint_id, Number(targetCategoryId))
      onSuccess()
    } catch (err: any) {
      setError(err.message || 'Failed to reclassify complaint')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs overflow-y-auto">
      <div className="relative w-full max-w-2xl max-h-[92vh] overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl ring-1 ring-gray-200 sm:p-8">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-gray-100 pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-bold text-gray-500">
                Ticket #{complaint.complaint_id}
              </span>
              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                Others — Needs Priority & SLA
              </span>
              {complaint.urgent_flag && (
                <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-700">
                  <Zap className="h-2.5 w-2.5 fill-red-600" /> URGENT (+15 pts)
                </span>
              )}
            </div>
            <h2 className="mt-1 text-lg font-bold text-gray-900">
              Review & Prioritize "Others" Complaint
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="mt-4 flex items-center gap-2 rounded-lg bg-red-50 p-3 text-xs text-red-700 ring-1 ring-red-200">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Complaint Snapshot */}
        <div className="mt-4 rounded-xl bg-gray-50 p-3.5 text-xs text-gray-700">
          <div className="font-semibold text-gray-900">{complaint.title || complaint.category_name}</div>
          <p className="mt-1 whitespace-pre-wrap text-gray-600">{complaint.description}</p>
          <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-gray-500">
            <span>
              Location:{' '}
              <strong>
                {complaint.common_area_name
                  ? complaint.common_area_name
                  : `Flat ${complaint.flat_number}, ${complaint.tower_name}`}
              </strong>
            </span>
            <span>•</span>
            <span>Zone: <strong>{complaint.zone_name}</strong></span>
            <span>•</span>
            <span>Submitted: <strong>{new Date(complaint.submitted_at).toLocaleString()}</strong></span>
          </div>
        </div>

        {/* Mode Switcher */}
        <div className="mt-5 grid grid-cols-2 gap-2 border-b border-gray-100 pb-3">
          <button
            type="button"
            onClick={() => setMode('SET_PRIORITY')}
            className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold transition ${
              mode === 'SET_PRIORITY'
                ? 'bg-purple-600 text-white shadow-xs'
                : 'border border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Set Priority & Resolution SLA
          </button>

          <button
            type="button"
            onClick={() => setMode('ASSIGN_CATEGORY')}
            className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold transition ${
              mode === 'ASSIGN_CATEGORY'
                ? 'bg-blue-600 text-white shadow-xs'
                : 'border border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
            }`}
          >
            <FolderSync className="h-3.5 w-3.5" />
            Move to Standard Category
          </button>
        </div>

        {/* MODE 1: Set Priority & SLA */}
        {mode === 'SET_PRIORITY' && (
          <div className="mt-4 space-y-4">
            {/* Optional 3-question Coordinator Helper */}
            <div className="rounded-xl border border-indigo-100 bg-indigo-50/40">
              <button
                type="button"
                onClick={() => setShowHelper((prev) => !prev)}
                className="flex w-full items-center justify-between px-3.5 py-2.5 text-left text-xs font-semibold text-indigo-900"
              >
                <span className="flex items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                  Guided Priority Assessment (Optional 3-Question Helper)
                </span>
                {showHelper ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
              </button>

              {showHelper && (
                <div className="space-y-3 border-t border-indigo-100 px-3.5 py-3 text-xs">
                  <div>
                    <div className="font-semibold text-gray-700">1. Safety or Damage Risk</div>
                    <div className="mt-1 grid grid-cols-3 gap-1.5">
                      {[
                        { val: 12 as const, label: 'Routine / Minor' },
                        { val: 24 as const, label: 'Damage / Hygiene' },
                        { val: 48 as const, label: 'Safety / Hazard' },
                      ].map((opt) => (
                        <button
                          key={opt.val}
                          type="button"
                          onClick={() => applyAssessmentHelper(opt.val, qDisruption, qImpact)}
                          className={`rounded-lg border px-2 py-1.5 font-medium transition ${
                            qRisk === opt.val
                              ? 'border-indigo-600 bg-indigo-600 text-white'
                              : 'border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <div className="font-semibold text-gray-700">2. Essential Usability</div>
                    <div className="mt-1 grid grid-cols-3 gap-1.5">
                      {[
                        { val: 0 as const, label: 'Still Usable' },
                        { val: 6 as const, label: 'Partially Blocked' },
                        { val: 12 as const, label: 'Completely Blocked' },
                      ].map((opt) => (
                        <button
                          key={opt.val}
                          type="button"
                          onClick={() => applyAssessmentHelper(qRisk, opt.val, qImpact)}
                          className={`rounded-lg border px-2 py-1.5 font-medium transition ${
                            qDisruption === opt.val
                              ? 'border-indigo-600 bg-indigo-600 text-white'
                              : 'border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <div className="font-semibold text-gray-700">3. Impact Spread / Escalation</div>
                    <div className="mt-1 grid grid-cols-3 gap-1.5">
                      {[
                        { val: 0 as const, label: 'Contained & Stable' },
                        { val: 6 as const, label: 'Recurring' },
                        { val: 12 as const, label: 'Spreading / Multi-Unit' },
                      ].map((opt) => (
                        <button
                          key={opt.val}
                          type="button"
                          onClick={() => applyAssessmentHelper(qRisk, qDisruption, opt.val)}
                          className={`rounded-lg border px-2 py-1.5 font-medium transition ${
                            qImpact === opt.val
                              ? 'border-indigo-600 bg-indigo-600 text-white'
                              : 'border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Priority Selector */}
            <div>
              <label className="text-xs font-semibold text-gray-700">Priority Level *</label>
              <div className="mt-1.5 grid grid-cols-4 gap-2">
                {(['Low', 'Medium', 'High', 'Critical'] as PriorityLevel[]).map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => handlePrioritySelect(p)}
                    className={`rounded-xl border py-2 text-xs font-bold transition ${
                      priority === p
                        ? p === 'Critical'
                          ? 'border-red-600 bg-red-600 text-white'
                          : p === 'High'
                            ? 'border-amber-600 bg-amber-600 text-white'
                            : p === 'Medium'
                              ? 'border-purple-600 bg-purple-600 text-white'
                              : 'border-gray-800 bg-gray-800 text-white'
                        : 'border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
                    }`}
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>

            {/* Resolution SLA */}
            <div>
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold text-gray-700">
                  Resolution SLA (Hours) *
                </label>
                <span className="text-[11px] text-gray-500">Tighter SLA increases priority score</span>
              </div>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                {SLA_PRESETS.map((h) => (
                  <button
                    key={h}
                    type="button"
                    onClick={() => setResolutionSlaH(h)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                      resolutionSlaH === h
                        ? 'border-purple-600 bg-purple-50 text-purple-800'
                        : 'border-gray-200 bg-white text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {h}h
                  </button>
                ))}
                <input
                  type="number"
                  min={1}
                  max={720}
                  value={resolutionSlaH}
                  onChange={(e) => setResolutionSlaH(Number(e.target.value))}
                  className="ml-auto w-24 rounded-lg border border-gray-300 bg-white px-2.5 py-1 text-xs font-semibold text-gray-900"
                />
                <span className="text-xs text-gray-500">hrs</span>
              </div>
            </div>

            {/* Optional Trade & Sensitive */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="text-xs font-semibold text-gray-700">Suggested Trade (Optional)</label>
                <select
                  value={selectedTradeId}
                  onChange={(e) => setSelectedTradeId(e.target.value === '' ? '' : Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-xs text-gray-900"
                >
                  <option value="">None (Let ZM assign trade)</option>
                  {trades.map((t) => (
                    <option key={t.trade_id} value={t.trade_id}>
                      {t.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-end">
                <label className="flex w-full cursor-pointer items-center gap-2 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-xs text-gray-700">
                  <input
                    type="checkbox"
                    checked={isSensitive}
                    onChange={(e) => setIsSensitive(e.target.checked)}
                    className="h-4 w-4 rounded border-gray-300 text-indigo-600"
                  />
                  <span>Route directly to GM (Sensitive)</span>
                </label>
              </div>
            </div>

            <div>
              <label className="text-xs font-semibold text-gray-700">Review Note (Optional)</label>
              <input
                type="text"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="e.g. Gate actuator failure affecting entry lane; High priority 12h SLA"
                className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-xs text-gray-900"
              />
            </div>

            {/* Generated Score Preview */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-purple-50 px-4 py-3 text-xs ring-1 ring-purple-200">
              <div className="flex items-center gap-2 text-purple-900">
                <Clock className="h-4 w-4 text-purple-600" />
                <span>Response SLA: <strong>{defaultRespH}h</strong></span>
                <span className="text-purple-300">•</span>
                <span>Resolution SLA: <strong>{resolutionSlaH || 0}h</strong></span>
              </div>
              <div className="text-right">
                <span className="text-purple-700">Generated Priority Score:</span>{' '}
                <strong className="text-sm font-extrabold text-purple-900">{previewScore} pts</strong>
              </div>
            </div>

            <button
              type="button"
              onClick={handleSavePriorityReview}
              disabled={submitting}
              className="w-full rounded-xl bg-purple-600 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-purple-700 disabled:opacity-50"
            >
              {submitting
                ? 'Saving & Moving to Queue…'
                : isSensitive
                  ? 'Generate Score & Route to GM'
                  : 'Generate Priority Score & Move to Triage Queue'}
            </button>
          </div>
        )}

        {/* MODE 2: Assign into Standard Category */}
        {mode === 'ASSIGN_CATEGORY' && (
          <div className="mt-4 space-y-4">
            <div className="rounded-xl border border-blue-100 bg-blue-50/50 p-3.5 text-xs text-blue-900">
              Assign this complaint to a standard category. Its priority score, response/resolution SLAs, and default trade will be computed automatically and moved to the{' '}
              <strong>Triage Queue</strong> (or <strong>GM</strong> if sensitive).
            </div>

            <div>
              <label className="text-xs font-semibold text-gray-700">Select Standard Category *</label>
              <select
                value={targetCategoryId}
                onChange={(e) => setTargetCategoryId(e.target.value === '' ? '' : Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-gray-300 bg-white px-3 py-2.5 text-xs text-gray-900"
              >
                <option value="">Choose a category…</option>
                {standardCategories.map((cat) => (
                  <option key={cat.category_id} value={cat.category_id}>
                    [{cat.severity}] {cat.name} — {cat.resolution_sla_h}h SLA ({cat.trade_name || 'GM Sensitive'})
                  </option>
                ))}
              </select>
            </div>

            {selectedStandardCat && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-blue-50 px-4 py-3 text-xs ring-1 ring-blue-200">
                <div className="flex items-center gap-2 text-blue-900">
                  <span>Severity: <strong>{selectedStandardCat.severity}</strong></span>
                  <span className="text-blue-300">•</span>
                  <span>Response: <strong>{selectedStandardCat.response_sla_h}h</strong></span>
                  <span className="text-blue-300">•</span>
                  <span>Resolution: <strong>{selectedStandardCat.resolution_sla_h}h</strong></span>
                </div>
                <div>
                  <span className="text-blue-700">Generated Score:</span>{' '}
                  <strong className="text-sm font-extrabold text-blue-900">
                    {selectedStandardCat.severity_points + (complaint.urgent_flag ? 15 : 0)} pts
                  </strong>
                </div>
              </div>
            )}

            <button
              type="button"
              onClick={handleAssignCategory}
              disabled={submitting || !targetCategoryId}
              className="w-full rounded-xl bg-blue-600 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-blue-700 disabled:opacity-50"
            >
              {submitting ? 'Moving to Category…' : 'Assign Category & Move to Triage Queue'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
