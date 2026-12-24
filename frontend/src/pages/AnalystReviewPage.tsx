import React, { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, ClipboardCheck, ShieldX, Truck } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { AuthImage } from '@/components/AuthImage'
import { ErrorBanner, LoadingPanel, RiskBadge, StatusBadge } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { invalidateAllWorkflowQueries } from '@/hooks/useRealtimeSync'
import { formatDateTimeIST, formatINR } from '@/utils/format'
import type {
  AgentExecution,
  AssignmentHistoryItem,
  DeliveryFeedbackItem,
  EvidenceRecord,
  ReturnClaim,
  RiskAssessment,
  SupervisorDecisionItem,
} from '@/types/api'

interface SupervisorQueueClaim extends ReturnClaim {
  can_finalize_decision?: boolean
  blocking_reason?: string | null
}

interface SupervisorReviewsResponse {
  ready_for_review: SupervisorQueueClaim[]
  awaiting_feedback: SupervisorQueueClaim[]
  additional_investigation_required: SupervisorQueueClaim[]
  decided: SupervisorQueueClaim[]
  all_claims: SupervisorQueueClaim[]
  decisions: SupervisorDecisionItem[]
}

interface SupervisorDossierResponse {
  claim: ReturnClaim
  customer: { customer_id: string; full_name: string; city: string; pin_code: string } | null
  order: { order_id: string; sku: string; order_value_inr: number; payment_method: string; outbound_weight_grams?: number } | null
  investigation: {
    investigation_id: string
    summary: string
    explanation_source?: string
    llm_model?: string
    findings: Array<{ finding_id: string; classification: string; description: string; source_ref: string }>
  } | null
  investigation_history_count: number
  agent_executions: AgentExecution[]
  risk_assessment: RiskAssessment | null
  evidence: EvidenceRecord[]
  delivery_agent: { user_code: string; full_name: string; email?: string; email_verified?: boolean } | null
  assignment_history: AssignmentHistoryItem[]
  delivery_feedback: DeliveryFeedbackItem[]
  latest_delivery_feedback: DeliveryFeedbackItem | null
  supervisor_decisions: SupervisorDecisionItem[]
  audit_trail: Array<{ sequence: number; event_type: string; actor_email: string; digest_short: string; timestamp_iso: string }>
  can_finalize_decision: boolean
  blocking_reason?: string | null
}

export function AnalystReviewPage() {
  const { user } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const isSupervisor = user?.role === 'Investigation Supervisor'

  const [queueTab, setQueueTab] = useState<'ready' | 'awaiting' | 'all' | 'decided'>('all')
  const [selectedClaimId, setSelectedClaimId] = useState(searchParams.get('claim') || '')
  const [justification, setJustification] = useState('')
  const [actionMsg, setActionMsg] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const { data: overview, isLoading, error } = useQuery({
    queryKey: ['supervisor-reviews'],
    queryFn: () => apiFetch<SupervisorReviewsResponse>('/supervisor/reviews'),
    enabled: isSupervisor,
    refetchInterval: 15000,
  })

  useEffect(() => {
    const paramClaim = searchParams.get('claim')
    if (paramClaim) {
      setSelectedClaimId(paramClaim)
    } else if (!selectedClaimId && overview) {
      const preferred = overview.ready_for_review[0] || overview.awaiting_feedback[0] || overview.all_claims[0]
      if (preferred) setSelectedClaimId(preferred.claim_id)
    }
  }, [overview, searchParams, selectedClaimId])

  const { data: dossier, isLoading: loadingDossier } = useQuery({
    queryKey: ['supervisor-dossier', selectedClaimId],
    queryFn: () => apiFetch<SupervisorDossierResponse>(`/supervisor/claims/${selectedClaimId}`),
    enabled: isSupervisor && Boolean(selectedClaimId),
    refetchInterval: 15000,
  })

  const refreshSupervisor = () => {
    invalidateAllWorkflowQueries(queryClient, selectedClaimId)
  }

  const finalDecisionMutation = useMutation({
    mutationFn: (decision: 'ACCEPTED' | 'REJECTED') =>
      apiFetch(`/supervisor/claims/${selectedClaimId}/decision`, {
        method: 'POST',
        body: JSON.stringify({ decision, justification: justification.trim() }),
      }),
    onSuccess: (_res, decision) => {
      setActionError(null)
      setActionMsg(`Supervisor final decision "${decision}" recorded and audited for ${selectedClaimId}.`)
      setJustification('')
      refreshSupervisor()
    },
    onError: (err) => {
      setActionMsg(null)
      setActionError(err instanceof Error ? err.message : 'Decision submission failed')
    },
  })

  const requestInvestigationMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/supervisor/claims/${selectedClaimId}/request-investigation`, {
        method: 'POST',
        body: JSON.stringify({ reason: justification.trim() }),
      }),
    onSuccess: () => {
      setActionError(null)
      setActionMsg(`Further investigation requested from Analyst for ${selectedClaimId}.`)
      setJustification('')
      refreshSupervisor()
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : 'Request failed'),
  })

  const requestDeliveryInfoMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/supervisor/claims/${selectedClaimId}/request-delivery-info`, {
        method: 'POST',
        body: JSON.stringify({ reason: justification.trim() }),
      }),
    onSuccess: () => {
      setActionError(null)
      setActionMsg(`Additional Delivery Agent inspection info requested for ${selectedClaimId}.`)
      setJustification('')
      refreshSupervisor()
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : 'Request failed'),
  })

  if (!isSupervisor) {
    return (
      <ErrorBanner message="Supervisor Review & Final Approval is restricted exclusively to the Investigation Supervisor role." />
    )
  }
  if (isLoading) return <LoadingPanel label="Loading Supervisor Review Center..." />
  if (error || !overview) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load supervisor reviews'} />
  }

  const queueClaims =
    queueTab === 'ready'
      ? overview.ready_for_review
      : queueTab === 'awaiting'
        ? overview.awaiting_feedback
        : queueTab === 'decided'
          ? overview.decided
          : overview.all_claims

  const fb = dossier?.latest_delivery_feedback

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Supervisor Review &amp; Approval Center</h1>
          <p className="font-body text-body-md text-text-secondary">
            Compare AI investigation dossiers with independent Delivery Agent operational feedback before executing final ACCEPT or REJECT decisions.
          </p>
        </div>
        <div className="flex flex-wrap gap-gutter-xs text-label-sm font-label">
          <span className="px-gutter-sm py-1 rounded-xs bg-risk-low-bg text-risk-low-text">
            Ready: {overview.ready_for_review.length}
          </span>
          <span className="px-gutter-sm py-1 rounded-xs bg-risk-medium-bg text-risk-medium-text">
            Awaiting Feedback: {overview.awaiting_feedback.length}
          </span>
          <span className="px-gutter-sm py-1 rounded-xs bg-surface-secondary text-text-primary border border-border">
            Finalized: {overview.decided.length}
          </span>
        </div>
      </div>

      {/* Queue Selector & Table */}
      <section className="bg-surface border border-border rounded overflow-hidden">
        <header className="px-gutter-lg py-gutter-sm border-b border-border flex flex-wrap items-center justify-between gap-gutter-sm">
          <div className="flex flex-wrap gap-gutter-xs">
            {[
              { id: 'all', label: `All Claims (${overview.all_claims.length})` },
              { id: 'ready', label: `Ready for Decision (${overview.ready_for_review.length})` },
              { id: 'awaiting', label: `Awaiting Delivery Feedback (${overview.awaiting_feedback.length})` },
              { id: 'decided', label: `Accepted / Rejected (${overview.decided.length})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setQueueTab(tab.id as 'ready' | 'awaiting' | 'all' | 'decided')}
                className={`px-gutter-md py-1 rounded-xs text-label-sm font-label border ${
                  queueTab === tab.id
                    ? 'bg-primary text-on-primary border-primary'
                    : 'bg-surface border-border text-text-secondary hover:bg-surface-secondary'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </header>

        <div className="overflow-x-auto max-h-64 overflow-y-auto">
          <table className="w-full text-left border-collapse text-body-sm">
            <thead className="bg-surface-secondary border-b border-border sticky top-0">
              <tr>
                <th className="px-gutter-md py-gutter-xs text-label-sm font-label text-text-secondary uppercase">Claim</th>
                <th className="px-gutter-md py-gutter-xs text-label-sm font-label text-text-secondary uppercase">Product</th>
                <th className="px-gutter-md py-gutter-xs text-label-sm font-label text-text-secondary uppercase">Risk</th>
                <th className="px-gutter-md py-gutter-xs text-label-sm font-label text-text-secondary uppercase">Status</th>
                <th className="px-gutter-md py-gutter-xs text-label-sm font-label text-text-secondary uppercase">Feedback Gate</th>
                <th className="px-gutter-md py-gutter-xs text-label-sm font-label text-text-secondary uppercase text-right">Review</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {queueClaims.map((clm) => (
                <tr
                  key={clm.claim_id}
                  className={clm.claim_id === selectedClaimId ? 'bg-primary-container/30' : 'hover:bg-surface-secondary'}
                >
                  <td className="px-gutter-md py-gutter-xs font-mono text-primary">{clm.claim_id}</td>
                  <td className="px-gutter-md py-gutter-xs text-text-primary">{clm.product_name}</td>
                  <td className="px-gutter-md py-gutter-xs">
                    <RiskBadge category={clm.risk_category} score={clm.risk_score} />
                  </td>
                  <td className="px-gutter-md py-gutter-xs">
                    <StatusBadge status={clm.status} />
                  </td>
                  <td className="px-gutter-md py-gutter-xs text-label-sm font-label">
                    {clm.can_finalize_decision ? (
                      <span className="text-risk-low-text">Ready for Decision</span>
                    ) : (
                      <span className="text-risk-medium-text">{clm.blocking_reason || 'Pending'}</span>
                    )}
                  </td>
                  <td className="px-gutter-md py-gutter-xs text-right">
                    <button
                      type="button"
                      onClick={() => {
                        setActionMsg(null)
                        setActionError(null)
                        setSelectedClaimId(clm.claim_id)
                        setSearchParams({ claim: clm.claim_id })
                      }}
                      className="px-gutter-sm py-0.5 rounded-xs border border-border bg-surface hover:bg-surface-hover text-label-sm"
                    >
                      Inspect Case
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Side-by-Side Supervisor Comparison Dossier */}
      {loadingDossier || !dossier ? (
        <LoadingPanel label="Loading investigation & delivery feedback dossier..." />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg">
          {/* Left: Investigation Report + 7 Agents + Analyst Notes */}
          <section className="xl:col-span-6 bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
              <div>
                <h2 className="font-title text-title-md text-text-primary">
                  AI Investigation Dossier · {dossier.claim.claim_id}
                </h2>
                <p className="text-body-sm text-text-secondary">
                  {dossier.customer?.full_name} ({dossier.claim.customer_id}) · {dossier.order?.order_id} ·{' '}
                  {formatINR(dossier.claim.refund_amount_inr)}
                </p>
              </div>
              <div className="flex items-center gap-gutter-xs">
                <RiskBadge category={dossier.risk_assessment?.risk_category || dossier.claim.risk_category} score={dossier.risk_assessment?.composite_score ?? dossier.claim.risk_score} />
                <Link
                  to={`/workstation/${dossier.claim.claim_id}`}
                  className="text-label-sm font-label text-primary hover:underline"
                >
                  Full Workstation
                </Link>
              </div>
            </header>

            <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm">
              <div className="text-label-sm font-label text-text-secondary uppercase mb-1">
                AG-07 Investigation Summary ({dossier.investigation?.explanation_source || 'pending'})
              </div>
              <p className="text-text-primary">
                {dossier.investigation?.summary || 'Investigation not completed yet.'}
              </p>
            </div>

            <div>
              <h3 className="text-label-md font-label text-text-primary mb-gutter-xs">
                Seven Agent Signals ({dossier.agent_executions.length} services · v{dossier.investigation_history_count})
              </h3>
              <div className="divide-y divide-border border border-border rounded-sm text-body-sm">
                {dossier.agent_executions.map((ex) => (
                  <div key={ex.execution_id} className="px-gutter-sm py-1.5 flex justify-between gap-gutter-sm">
                    <span className="font-medium text-text-primary shrink-0">{ex.agent_code}: {ex.agent_name}</span>
                    <span className="text-text-secondary truncate">{String((ex.outputs as Record<string, unknown>)?.summary || '')}</span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="text-label-md font-label text-text-primary mb-gutter-xs">
                Customer-Submitted &amp; Analyst Evidence ({dossier.evidence.filter((ev) => ev.uploaded_by_role !== 'Delivery Agent' && ev.evidence_category !== 'delivery_inspection_evidence').length})
              </h3>
              {(() => {
                const customerAndAnalystEvidence = dossier.evidence.filter(
                  (ev) =>
                    ev.uploaded_by_role !== 'Delivery Agent' &&
                    ev.evidence_category !== 'delivery_inspection_evidence'
                )
                if (customerAndAnalystEvidence.length === 0) {
                  return (
                    <p className="text-body-sm text-text-secondary">
                      No customer-submitted or analyst evidence images attached to this claim.
                    </p>
                  )
                }
                return (
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-gutter-xs" data-testid="supervisor-customer-evidence-grid">
                    {customerAndAnalystEvidence.map((ev) => (
                      <div key={ev.evidence_id} className="p-1.5 rounded-xs border border-border bg-surface-secondary flex flex-col gap-1">
                        <AuthImage
                          path={`/evidence/file/${ev.evidence_id}`}
                          alt={ev.original_filename || ev.filename}
                          className="w-full h-20 object-cover rounded-xs"
                        />
                        <div className="text-[10px] font-medium text-primary truncate">
                          {ev.evidence_category === 'customer_submitted_evidence' ||
                          ev.evidence_source === 'customer_submitted_bulk_import'
                            ? 'Customer Submitted'
                            : 'Analyst Upload'}
                        </div>
                        <div className="text-[10px] font-mono text-text-secondary truncate">
                          {ev.original_filename || ev.filename}
                        </div>
                      </div>
                    ))}
                  </div>
                )
              })()}
            </div>

            <div>
              <h3 className="text-label-md font-label text-text-primary mb-gutter-xs">Analyst Investigation Notes</h3>
              {(dossier.claim.investigation_notes || []).length === 0 ? (
                <p className="text-body-sm text-text-secondary">No analyst investigation notes added.</p>
              ) : (
                <ul className="space-y-1 text-body-sm">
                  {dossier.claim.investigation_notes!.map((n) => (
                    <li key={n.note_id} className="p-gutter-xs rounded-xs bg-surface-secondary border border-border">
                      <strong>{n.author_name}:</strong> {n.note}{' '}
                      <span className="font-mono text-mono-sm text-text-secondary">
                        ({formatDateTimeIST(n.created_at)})
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>

          {/* Right: Delivery Agent Feedback + Supervisor Decision Box */}
          <section className="xl:col-span-6 flex flex-col gap-gutter-lg">
            <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
              <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
                <div className="flex items-center gap-gutter-sm">
                  <Truck className="w-4 h-4 text-primary" />
                  <h2 className="font-title text-title-md text-text-primary">Delivery Agent Operational Feedback</h2>
                </div>
                <span className="font-mono text-mono-sm text-text-secondary">
                  {dossier.delivery_agent
                    ? `${dossier.delivery_agent.full_name} (${dossier.delivery_agent.user_code})`
                    : 'Unassigned'}
                </span>
              </header>

              {!fb || dossier.claim.delivery_feedback_status !== 'submitted' ? (
                <div
                  data-testid="awaiting-feedback-banner"
                  className="p-gutter-md rounded-sm bg-risk-medium-bg border border-border text-risk-medium-text flex items-center gap-gutter-sm text-body-sm font-medium"
                >
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>AWAITING DELIVERY AGENT FEEDBACK — Final ACCEPT or REJECT is blocked until physical inspection feedback is submitted.</span>
                </div>
              ) : (
                <div className="flex flex-col gap-gutter-sm text-body-sm">
                  <dl className="grid grid-cols-2 gap-gutter-sm">
                    <div>
                      <dt className="text-text-secondary">Inspection Status</dt>
                      <dd className="font-medium text-text-primary">{fb.inspection_status}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Product Condition</dt>
                      <dd className="font-medium text-text-primary">{fb.product_condition}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Packaging Condition</dt>
                      <dd className="font-medium text-text-primary">{fb.packaging_condition}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Tampering / Usage Flag</dt>
                      <dd className="font-medium text-text-primary">{fb.tampering_or_usage_flag}</dd>
                    </div>
                  </dl>
                  <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border">
                    <div className="text-label-sm font-label text-text-secondary uppercase">Observations</div>
                    <p className="text-text-primary mt-0.5">{fb.observations}</p>
                    {fb.remarks && <p className="text-text-secondary mt-1">Remarks: {fb.remarks}</p>}
                    <div className="font-mono text-mono-sm text-text-secondary mt-1">
                      Submitted: {formatDateTimeIST(fb.submitted_at)}
                    </div>
                  </div>

                  {fb.evidence_ids?.length > 0 && (
                    <div className="grid grid-cols-3 gap-gutter-xs">
                      {fb.evidence_ids.map((eid) => (
                        <AuthImage
                          key={eid}
                          path={`/evidence/file/${eid}`}
                          alt={eid}
                          className="w-full h-20 object-cover rounded-xs border border-border"
                        />
                      ))}
                    </div>
                  )}
                </div>
              )}
            </article>

            {/* Supervisor Approval Actions */}
            <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
              <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
                <div className="flex items-center gap-gutter-sm">
                  <ClipboardCheck className="w-4 h-4 text-primary" />
                  <h2 className="font-title text-title-md text-text-primary">Supervisor Final Decision Controls</h2>
                </div>
                <StatusBadge status={dossier.claim.status} />
              </header>

              {!dossier.can_finalize_decision && (
                <p className="text-body-sm text-risk-medium-text">
                  Decision Gate: {dossier.blocking_reason}
                </p>
              )}

              <label className="flex flex-col gap-1 text-body-sm">
                <span className="text-label-md font-label text-text-primary">Mandatory Supervisor Justification *</span>
                <textarea
                  rows={3}
                  minLength={5}
                  value={justification}
                  onChange={(e) => setJustification(e.target.value)}
                  placeholder="Cite both AI investigation findings and Delivery Agent inspection observations..."
                  className="rounded-sm border-border"
                />
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
                <button
                  type="button"
                  disabled={!dossier.can_finalize_decision || justification.trim().length < 5 || finalDecisionMutation.isPending}
                  onClick={() => finalDecisionMutation.mutate('ACCEPTED')}
                  className="inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-sm bg-risk-low text-on-risk-low text-label-md font-label hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  <Check className="w-4 h-4" />
                  <span>ACCEPT Return Claim</span>
                </button>

                <button
                  type="button"
                  disabled={!dossier.can_finalize_decision || justification.trim().length < 5 || finalDecisionMutation.isPending}
                  onClick={() => finalDecisionMutation.mutate('REJECTED')}
                  className="inline-flex items-center justify-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-sm bg-risk-critical text-on-risk-critical text-label-md font-label hover:opacity-90 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  <ShieldX className="w-4 h-4" />
                  <span>REJECT Return Claim</span>
                </button>

                <button
                  type="button"
                  disabled={
                    dossier.claim.status === 'ACCEPTED' ||
                    dossier.claim.status === 'REJECTED' ||
                    justification.trim().length < 5 ||
                    requestInvestigationMutation.isPending
                  }
                  onClick={() => requestInvestigationMutation.mutate()}
                  className="px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label hover:bg-surface-secondary disabled:opacity-40"
                >
                  Request Further Investigation (Analyst)
                </button>

                <button
                  type="button"
                  disabled={
                    dossier.claim.status === 'ACCEPTED' ||
                    dossier.claim.status === 'REJECTED' ||
                    !dossier.delivery_agent ||
                    justification.trim().length < 5 ||
                    requestDeliveryInfoMutation.isPending
                  }
                  onClick={() => requestDeliveryInfoMutation.mutate()}
                  className="px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label hover:bg-surface-secondary disabled:opacity-40"
                >
                  Request Delivery Info
                </button>
              </div>

              {actionMsg && (
                <div className="p-gutter-sm rounded-sm bg-risk-low-bg border border-border text-risk-low-text text-body-sm">
                  {actionMsg}
                </div>
              )}
              {actionError && <ErrorBanner message={actionError} />}
            </article>
          </section>
        </div>
      )}

      {/* Historical Supervisor Decisions */}
      <section className="bg-surface border border-border rounded overflow-hidden">
        <header className="px-gutter-lg py-gutter-md border-b border-border">
          <h2 className="font-title text-title-md text-text-primary">Supervisor Decision Audit History</h2>
        </header>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-body-sm">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Decision ID</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Claim</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Action / Decision</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Supervisor</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Justification</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {overview.decisions.map((d) => (
                <tr key={d.decision_id}>
                  <td className="px-gutter-lg py-gutter-sm font-mono">{d.decision_id}</td>
                  <td className="px-gutter-lg py-gutter-sm font-mono text-primary">{d.claim_id}</td>
                  <td className="px-gutter-lg py-gutter-sm font-medium text-text-primary">{d.decision}</td>
                  <td className="px-gutter-lg py-gutter-sm text-text-secondary">{d.supervisor_name || d.analyst_name}</td>
                  <td className="px-gutter-lg py-gutter-sm text-text-secondary">{d.justification || d.notes}</td>
                  <td className="px-gutter-lg py-gutter-sm font-mono text-mono-sm text-text-secondary">{formatDateTimeIST(d.decided_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

