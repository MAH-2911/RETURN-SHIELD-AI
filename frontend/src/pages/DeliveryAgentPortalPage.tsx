import React, { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Lock, PackageCheck, Trash2, Truck, Upload } from 'lucide-react'
import { ApiError, apiFetch } from '@/api/client'
import { AuthImage } from '@/components/AuthImage'
import { ErrorBanner, LoadingPanel, StatusBadge } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { invalidateAllWorkflowQueries } from '@/hooks/useRealtimeSync'
import { formatDateTimeIST } from '@/utils/format'
import type { DeliveryAgentClaimView, DeliveryFeedbackItem } from '@/types/api'

interface DeliveryDetailResponse {
  claim: DeliveryAgentClaimView
  feedback_history: DeliveryFeedbackItem[]
  evidence: Array<{
    evidence_id: string
    filename: string
    content_type: string
    verified_format?: string
    uploaded_at: string
    file_size_bytes: number
  }>
}

const ALLOWED_LOCAL_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/bmp'])

export function DeliveryAgentPortalPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isDeliveryAgent = user?.role === 'Delivery Agent'

  const [selectedClaimId, setSelectedClaimId] = useState<string>('')
  const [inspectionStatus, setInspectionStatus] = useState('Parcel Inspected')
  const [productCondition, setProductCondition] = useState('Intact / Unused')
  const [packagingCondition, setPackagingCondition] = useState('Factory Sealed')
  const [tamperingFlag, setTamperingFlag] = useState('None')
  const [observations, setObservations] = useState('')
  const [remarks, setRemarks] = useState('')
  const [attachedEvidenceIds, setAttachedEvidenceIds] = useState<string[]>([])
  const [localPreviews, setLocalPreviews] = useState<Record<string, { url: string; filename: string; status: string }>>({})
  const [uploadingPhoto, setUploadingPhoto] = useState(false)
  const [uploadMsg, setUploadMsg] = useState<string | null>(null)
  const [uploadErr, setUploadErr] = useState<string | null>(null)
  const [saveMsg, setSaveMsg] = useState<string | null>(null)
  const [saveErr, setSaveErr] = useState<string | null>(null)

  const { data: listData, isLoading, error } = useQuery({
    queryKey: ['delivery-assigned-claims'],
    queryFn: () => apiFetch<{ items: DeliveryAgentClaimView[]; total: number }>('/delivery/claims'),
    enabled: isDeliveryAgent,
    refetchInterval: 15000,
  })

  useEffect(() => {
    if (!selectedClaimId && listData?.items?.length) {
      setSelectedClaimId(listData.items[0].claim_id)
    }
  }, [listData, selectedClaimId])

  const { data: detailData } = useQuery({
    queryKey: ['delivery-claim-detail', selectedClaimId],
    queryFn: () => apiFetch<DeliveryDetailResponse>(`/delivery/claims/${selectedClaimId}`),
    enabled: isDeliveryAgent && Boolean(selectedClaimId),
    refetchInterval: 15000,
  })

  useEffect(() => {
    const latest = detailData?.claim?.latest_feedback
    if (latest) {
      setInspectionStatus(latest.inspection_status)
      setProductCondition(latest.product_condition)
      setPackagingCondition(latest.packaging_condition)
      setTamperingFlag(latest.tampering_or_usage_flag || 'None')
      setObservations(latest.observations)
      setRemarks(latest.remarks || '')
      setAttachedEvidenceIds(latest.evidence_ids || [])
    } else {
      setInspectionStatus('Parcel Inspected')
      setProductCondition('Intact / Unused')
      setPackagingCondition('Factory Sealed')
      setTamperingFlag('None')
      setObservations('')
      setRemarks('')
      setAttachedEvidenceIds([])
    }
    setLocalPreviews({})
    setUploadErr(null)
  }, [detailData?.claim?.claim_id, detailData?.claim?.latest_feedback?.feedback_id])

  const activeClaim = detailData?.claim
  const isFinalized = activeClaim?.status === 'ACCEPTED' || activeClaim?.status === 'REJECTED'
  const isReopened = Boolean(activeClaim?.delivery_feedback_reopened)
  const hasSubmittedFeedback = Boolean(
    activeClaim?.delivery_feedback_locked ||
      (activeClaim?.latest_feedback && activeClaim?.delivery_feedback_status === 'submitted')
  )
  const isFeedbackLocked = isFinalized || (hasSubmittedFeedback && !isReopened)

  const submitFeedbackMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/delivery/claims/${selectedClaimId}/feedback`, {
        method: 'POST',
        body: JSON.stringify({
          inspection_status: inspectionStatus,
          product_condition: productCondition,
          packaging_condition: packagingCondition,
          tampering_or_usage_flag: tamperingFlag,
          observations: observations.trim(),
          evidence_ids: attachedEvidenceIds,
          remarks: remarks.trim() || null,
        }),
      }),
    onSuccess: () => {
      setSaveErr(null)
      setSaveMsg('Feedback submitted and synchronized for Supervisor review.')
      invalidateAllWorkflowQueries(queryClient, selectedClaimId)
    },
    onError: (err) => {
      setSaveMsg(null)
      const msg = err instanceof Error ? err.message : 'Failed to submit feedback'
      setSaveErr(msg)
      if (err instanceof ApiError && err.status === 409) {
        invalidateAllWorkflowQueries(queryClient, selectedClaimId)
      }
    },
  })

  const handleUploadEvidence = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file || !selectedClaimId || isFeedbackLocked) return
    setUploadMsg(null)
    setUploadErr(null)

    if (file.size === 0) {
      setUploadErr('Selected image file is empty. Please choose a valid image.')
      e.target.value = ''
      return
    }
    if (file.type && !ALLOWED_LOCAL_TYPES.has(file.type.toLowerCase())) {
      setUploadErr('Unsupported image format. Upload a PNG, JPEG, WEBP, or BMP photograph.')
      e.target.value = ''
      return
    }
    if (file.size > 10 * 1024 * 1024) {
      setUploadErr('Inspection image exceeds maximum 10 MB limit.')
      e.target.value = ''
      return
    }

    const formData = new FormData()
    formData.append('note', 'Delivery inspection photo')
    formData.append('file', file)
    setUploadingPhoto(true)
    try {
      const uploaded = await apiFetch<{ evidence_id: string; filename: string }>(
        `/delivery/claims/${selectedClaimId}/evidence`,
        { method: 'POST', body: formData }
      )
      let previewUrl = ''
      try {
        if (typeof URL.createObjectURL === 'function') {
          previewUrl = URL.createObjectURL(file)
        }
      } catch {
        previewUrl = ''
      }
      setAttachedEvidenceIds((prev) => Array.from(new Set([...prev, uploaded.evidence_id])))
      setLocalPreviews((prev) => ({
        ...prev,
        [uploaded.evidence_id]: {
          url: previewUrl,
          filename: uploaded.filename || file.name,
          status: 'Uploaded & Verified',
        },
      }))
      setUploadMsg(`Inspection photo "${uploaded.filename || file.name}" uploaded (${uploaded.evidence_id}).`)
      queryClient.invalidateQueries({ queryKey: ['delivery-claim-detail', selectedClaimId] })
    } catch (err) {
      setUploadErr(err instanceof Error ? err.message : 'Photo upload failed')
    } finally {
      setUploadingPhoto(false)
      e.target.value = ''
    }
  }

  const handleRemoveStagedEvidence = async (evId: string) => {
    if (!selectedClaimId || isFeedbackLocked) return
    setUploadErr(null)
    try {
      await apiFetch(`/delivery/claims/${selectedClaimId}/evidence/${evId}`, { method: 'DELETE' })
      setAttachedEvidenceIds((prev) => prev.filter((id) => id !== evId))
      setLocalPreviews((prev) => {
        const next = { ...prev }
        delete next[evId]
        return next
      })
      setUploadMsg(`Removed staged photo ${evId}. Attach at least one valid image before submitting.`)
      queryClient.invalidateQueries({ queryKey: ['delivery-claim-detail', selectedClaimId] })
    } catch (err) {
      setUploadErr(err instanceof Error ? err.message : 'Could not remove photo')
    }
  }

  if (!isDeliveryAgent) {
    return <ErrorBanner message="Access restricted to Delivery Agent accounts." />
  }
  if (isLoading) return <LoadingPanel label="Loading claims assigned to your Delivery Agent account..." />
  if (error || !listData) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load assigned deliveries'} />
  }

  const activeEvidenceItems = (detailData?.evidence || []).filter((ev) =>
    attachedEvidenceIds.includes(ev.evidence_id)
  )
  const canSubmitFeedback =
    !isFeedbackLocked &&
    !uploadingPhoto &&
    !submitFeedbackMutation.isPending &&
    observations.trim().length >= 5 &&
    attachedEvidenceIds.length >= 1

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Delivery Inspection Portal</h1>
          <p className="font-body text-body-md text-text-secondary">
            View strictly assigned return pickups, upload mandatory physical inspection photographs, and submit one verified feedback record per claim.
          </p>
          {user && (
            <div
              data-testid="delivery-agent-account-email"
              className="mt-1 inline-flex flex-wrap items-center gap-2 text-[12px] text-text-secondary"
            >
              <span>Account: <span className="font-mono text-text-primary">{user.user_code}</span></span>
              <span>· Notification Email: <span className="font-mono text-text-primary">{user.email}</span></span>
              <span
                className={`px-1.5 py-0.5 rounded-xs text-[10px] font-label border border-border ${
                  user.email_verified ? 'bg-risk-low-bg text-risk-low-text' : 'bg-risk-medium-bg text-risk-medium-text'
                }`}
              >
                {user.email_verified ? 'Verified' : 'Unverified'}
              </span>
            </div>
          )}
        </div>
        <span className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-xs bg-surface-secondary border border-border text-label-md font-label">
          <Truck className="w-4 h-4 text-primary" />
          <span>{listData.total} Assigned Return(s)</span>
        </span>
      </div>

      {listData.items.length === 0 ? (
        <div className="bg-surface border border-border rounded p-gutter-xl text-body-md text-text-secondary">
          No return claims are currently assigned to your Delivery Agent account ({user?.user_code}).
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg">
          {/* Assigned Claims List */}
          <section className="xl:col-span-5 bg-surface border border-border rounded overflow-hidden">
            <header className="px-gutter-lg py-gutter-md border-b border-border flex items-center justify-between">
              <h2 className="font-title text-title-md text-text-primary">My Assigned Return Claims</h2>
              <span className="font-mono text-mono-sm text-text-secondary">{user?.user_code}</span>
            </header>
            <div className="divide-y divide-border">
              {listData.items.map((item) => {
                const selected = item.claim_id === selectedClaimId
                return (
                  <button
                    key={item.claim_id}
                    type="button"
                    onClick={() => {
                      setSaveMsg(null)
                      setSaveErr(null)
                      setUploadMsg(null)
                      setUploadErr(null)
                      setSelectedClaimId(item.claim_id)
                    }}
                    className={`w-full text-left p-gutter-md transition-colors ${
                      selected ? 'bg-primary-container/40 border-l-4 border-primary' : 'hover:bg-surface-secondary'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-gutter-sm">
                      <span className="font-mono text-primary font-medium">{item.claim_id}</span>
                      <StatusBadge status={item.status} />
                    </div>
                    <div className="text-body-sm font-medium text-text-primary mt-1">{item.product_name}</div>
                    <div className="flex items-center justify-between text-body-sm text-text-secondary mt-1">
                      <span>Order: {item.order_id} · {item.shipping_city} ({item.shipping_pin})</span>
                      <span className="font-label text-label-sm uppercase">
                        Feedback: {item.delivery_feedback_status}
                      </span>
                    </div>
                  </button>
                )
              })}
            </div>
          </section>

          {/* Operational Detail & Feedback Submission */}
          <section className="xl:col-span-7 flex flex-col gap-gutter-lg">
            {activeClaim ? (
              <>
                <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
                  <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
                    <div className="flex items-center gap-gutter-sm">
                      <PackageCheck className="w-5 h-5 text-primary" />
                      <h2 className="font-title text-title-md text-text-primary">
                        {activeClaim.claim_id} · Return Inspection Brief
                      </h2>
                    </div>
                    <div className="flex items-center gap-gutter-sm">
                      <span className="font-mono text-mono-sm text-text-secondary">
                        Updated: {formatDateTimeIST(activeClaim.updated_at || activeClaim.created_at)}
                      </span>
                      <StatusBadge status={activeClaim.status} />
                    </div>
                  </header>

                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm text-body-sm">
                    <div>
                      <dt className="text-text-secondary">Order ID &amp; SKU</dt>
                      <dd className="font-mono text-text-primary">
                        {activeClaim.order_id} · {activeClaim.product_sku || 'N/A'}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Product</dt>
                      <dd className="text-text-primary font-medium">{activeClaim.product_name}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Pickup / Hub Location</dt>
                      <dd className="text-text-primary">{activeClaim.shipping_city} · PIN {activeClaim.shipping_pin}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Expected Outbound Weight</dt>
                      <dd className="font-mono text-text-primary">
                        {activeClaim.outbound_weight_grams != null ? `${activeClaim.outbound_weight_grams} g` : 'Standard weight'}
                      </dd>
                    </div>
                  </dl>

                  <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm">
                    <div className="text-label-sm font-label text-text-secondary uppercase mb-1">
                      Operational Handling Instructions ({activeClaim.return_reason_category})
                    </div>
                    <p className="text-text-primary">{activeClaim.handling_instructions}</p>
                  </div>

                  {activeClaim.delivery_feedback_requested_note && (
                    <div className="p-gutter-sm rounded-sm bg-risk-medium-bg border border-border text-risk-medium-text text-body-sm">
                      <strong>Supervisor Clarification Request (Reopened):</strong> {activeClaim.delivery_feedback_requested_note}
                    </div>
                  )}
                </article>

                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    setSaveMsg(null)
                    setSaveErr(null)
                    if (attachedEvidenceIds.length === 0) {
                      setUploadErr('At least one valid inspection image is required before submitting feedback.')
                      return
                    }
                    submitFeedbackMutation.mutate()
                  }}
                  className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md"
                >
                  <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
                    <h2 className="font-title text-title-md text-text-primary">
                      {isReopened
                        ? 'Submit Amended Operational Inspection Feedback'
                        : 'Submit Operational Inspection Feedback'}
                    </h2>
                    {activeClaim.latest_feedback && (
                      <span className="inline-flex items-center gap-1 text-label-sm font-label text-risk-low-text">
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Submitted {formatDateTimeIST(activeClaim.latest_feedback.submitted_at)}</span>
                      </span>
                    )}
                  </header>

                  {isFeedbackLocked && (
                    <div
                      data-testid="feedback-locked-banner"
                      className="p-gutter-md rounded-sm bg-risk-low-bg border border-border text-risk-low-text flex items-center gap-gutter-sm text-body-sm font-medium"
                    >
                      <Lock className="w-4 h-4 shrink-0" />
                      <div>
                        <div>Feedback already submitted for this claim.</div>
                        {activeClaim.latest_feedback?.submitted_at && (
                          <div className="text-body-sm font-normal">
                            Recorded at {formatDateTimeIST(activeClaim.latest_feedback.submitted_at)}. Duplicate submissions are blocked; only a Supervisor request can reopen this claim for amendment.
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md text-body-sm">
                    <label className="flex flex-col gap-1">
                      <span className="text-label-md font-label">Inspection Status *</span>
                      <select
                        disabled={isFeedbackLocked}
                        value={inspectionStatus}
                        onChange={(e) => setInspectionStatus(e.target.value)}
                        className="rounded-sm border-border disabled:bg-surface-secondary"
                      >
                        <option>Parcel Inspected</option>
                        <option>Damaged Packaging Observed</option>
                        <option>Item Condition Verified</option>
                        <option>Mismatch / Missing Suspected</option>
                        <option>Follow-Up Info Provided</option>
                      </select>
                    </label>
                    <label className="flex flex-col gap-1">
                      <span className="text-label-md font-label">Product Condition *</span>
                      <select
                        disabled={isFeedbackLocked}
                        value={productCondition}
                        onChange={(e) => setProductCondition(e.target.value)}
                        className="rounded-sm border-border disabled:bg-surface-secondary"
                      >
                        <option>Intact / Unused</option>
                        <option>Used / Worn</option>
                        <option>Physically Damaged</option>
                        <option>Wrong Item Inside</option>
                        <option>Missing Parts / Empty</option>
                      </select>
                    </label>
                    <label className="flex flex-col gap-1">
                      <span className="text-label-md font-label">Packaging Condition *</span>
                      <select
                        disabled={isFeedbackLocked}
                        value={packagingCondition}
                        onChange={(e) => setPackagingCondition(e.target.value)}
                        className="rounded-sm border-border disabled:bg-surface-secondary"
                      >
                        <option>Factory Sealed</option>
                        <option>Opened / Resealed</option>
                        <option>Torn / Crushed</option>
                        <option>Tampered Label</option>
                      </select>
                    </label>
                    <label className="flex flex-col gap-1">
                      <span className="text-label-md font-label">Usage / Tampering Flag</span>
                      <select
                        disabled={isFeedbackLocked}
                        value={tamperingFlag}
                        onChange={(e) => setTamperingFlag(e.target.value)}
                        className="rounded-sm border-border disabled:bg-surface-secondary"
                      >
                        <option>None</option>
                        <option>Used Product</option>
                        <option>Damaged</option>
                        <option>Missing Item</option>
                        <option>Tampered Seal</option>
                      </select>
                    </label>
                  </div>

                  <label className="flex flex-col gap-1 text-body-sm">
                    <span className="text-label-md font-label">Physical Delivery / Return Observations *</span>
                    <textarea
                      required
                      minLength={5}
                      rows={3}
                      disabled={isFeedbackLocked}
                      value={observations}
                      onChange={(e) => setObservations(e.target.value)}
                      placeholder="Describe outer box condition, seal integrity, hub scale reading, and contents observed..."
                      className="rounded-sm border-border disabled:bg-surface-secondary"
                    />
                  </label>

                  <label className="flex flex-col gap-1 text-body-sm">
                    <span className="text-label-md font-label">Additional Remarks (optional)</span>
                    <input
                      type="text"
                      disabled={isFeedbackLocked}
                      value={remarks}
                      onChange={(e) => setRemarks(e.target.value)}
                      placeholder="Any courier handoff context..."
                      className="rounded-sm border-border disabled:bg-surface-secondary"
                    />
                  </label>

                  {/* Mandatory Inspection Image Upload */}
                  <div className="border-t border-border pt-gutter-sm flex flex-col gap-gutter-sm">
                    <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                      <div>
                        <span className="text-label-md font-label text-text-primary">
                          Mandatory Inspection Photo * (At least 1 image required)
                        </span>
                        <p className="text-body-sm text-text-secondary">
                          PNG, JPEG, WEBP, or BMP (max 10 MB). Verified server-side before acceptance.
                        </p>
                      </div>
                      <label
                        className={`inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label ${
                          isFeedbackLocked || uploadingPhoto
                            ? 'opacity-50 cursor-not-allowed'
                            : 'hover:bg-surface-secondary cursor-pointer'
                        }`}
                      >
                        <Upload className="w-4 h-4 text-primary" />
                        <span>
                          {uploadingPhoto
                            ? 'Uploading...'
                            : attachedEvidenceIds.length > 0
                              ? 'Add / Replace Inspection Photo'
                              : 'Upload Inspection Photo'}
                        </span>
                        <input
                          data-testid="inspection-photo-input"
                          type="file"
                          accept="image/png,image/jpeg,image/webp,image/bmp"
                          disabled={isFeedbackLocked || uploadingPhoto}
                          onChange={handleUploadEvidence}
                          className="hidden"
                        />
                      </label>
                    </div>

                    {!isFeedbackLocked && attachedEvidenceIds.length === 0 && (
                      <p data-testid="mandatory-image-error" className="text-body-sm text-risk-medium-text">
                        At least one valid inspection image must be uploaded before you can submit feedback.
                      </p>
                    )}

                    {uploadErr && <ErrorBanner message={uploadErr} />}
                    {uploadMsg && <p className="text-body-sm text-primary">{uploadMsg}</p>}

                    {(activeEvidenceItems.length > 0 || Object.keys(localPreviews).length > 0) && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm pt-gutter-xs">
                        {attachedEvidenceIds.map((eid) => {
                          const ev = activeEvidenceItems.find((x) => x.evidence_id === eid)
                          const local = localPreviews[eid]
                          const fname = ev?.filename || local?.filename || eid
                          return (
                            <div
                              key={eid}
                              className="border border-border rounded-xs p-2 bg-surface-secondary flex items-center gap-gutter-sm"
                            >
                              {local?.url ? (
                                <img
                                  src={local.url}
                                  alt={fname}
                                  className="w-16 h-16 object-cover rounded-xs border border-border shrink-0"
                                />
                              ) : (
                                <AuthImage
                                  path={`/evidence/file/${eid}`}
                                  alt={fname}
                                  className="w-16 h-16 object-cover rounded-xs border border-border shrink-0"
                                />
                              )}
                              <div className="min-w-0 flex-1 text-body-sm">
                                <div className="font-medium text-text-primary truncate">{fname}</div>
                                <div className="font-mono text-mono-sm text-risk-low-text">
                                  {local?.status || 'Saved Inspection Image'} · {eid}
                                </div>
                              </div>
                              {!isFeedbackLocked && (
                                <button
                                  type="button"
                                  aria-label={`Remove ${fname}`}
                                  onClick={() => handleRemoveStagedEvidence(eid)}
                                  className="p-1.5 rounded-xs border border-border bg-surface hover:bg-risk-critical-bg text-risk-critical-text"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>

                  <div className="flex justify-end border-t border-border pt-gutter-sm">
                    <button
                      type="submit"
                      disabled={!canSubmitFeedback}
                      className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      {submitFeedbackMutation.isPending
                        ? 'Submitting...'
                        : isFeedbackLocked
                          ? 'Feedback Submitted (Locked)'
                          : isReopened
                            ? 'Submit Amended Inspection Feedback'
                            : 'Submit Inspection Feedback'}
                    </button>
                  </div>

                  {saveMsg && <p className="text-body-sm text-risk-low-text">{saveMsg}</p>}
                  {saveErr && <ErrorBanner message={saveErr} />}
                </form>

                {(detailData?.feedback_history || []).length > 0 && (
                  <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
                    <h3 className="font-title text-title-sm text-text-primary">My Prior Feedback History</h3>
                    <div className="divide-y divide-border text-body-sm">
                      {detailData!.feedback_history.map((fb) => (
                        <div key={fb.feedback_id} className="py-gutter-xs">
                          <div className="flex flex-wrap justify-between gap-2 font-medium text-text-primary">
                            <span>
                              v{fb.version || 1} {fb.is_active === false ? '(Historical)' : '(Active)'} ·{' '}
                              {fb.inspection_status} · {fb.product_condition} ({fb.packaging_condition})
                            </span>
                            <span className="font-mono text-mono-sm text-text-secondary">
                              {formatDateTimeIST(fb.submitted_at)}
                            </span>
                          </div>
                          <p className="text-text-secondary">{fb.observations}</p>
                          {fb.reopened_reason && (
                            <p className="text-body-sm text-risk-medium-text mt-0.5">
                              Reopen reason: {fb.reopened_reason}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  </article>
                )}
              </>
            ) : (
              <LoadingPanel label="Loading inspection details..." />
            )}
          </section>
        </div>
      )}
    </>
  )
}
