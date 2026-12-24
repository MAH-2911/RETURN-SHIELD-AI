import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ChevronRight,
  FileText,
  Play,
  ScanEye,
  Send,
  Share2,
} from 'lucide-react'
import { apiFetch } from '@/api/client'
import { AuthImage } from '@/components/AuthImage'
import { ErrorBanner, LoadingPanel, RiskBadge, StatusBadge } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { invalidateAllWorkflowQueries } from '@/hooks/useRealtimeSync'
import { formatDateDDMMMYYYY, formatDateTimeIST, formatINR } from '@/utils/format'
import type {
  AgentExecution,
  DeliveryFeedbackItem,
  EvidenceRecord,
  ReturnClaim,
  RiskAssessment,
  SupervisorDecisionItem,
} from '@/types/api'

interface ClaimDetailResponse {
  claim: ReturnClaim
  customer: {
    customer_id: string
    full_name: string
    city: string
    pin_code: string
    created_at: string
    device_ids: string[]
  } | null
  customer_stats: {
    total_orders: number
    prior_returns: number
    return_rate_pct: number
    lifetime_refunds_inr: number
  }
  prior_claims: ReturnClaim[]
  order: { order_id: string; sku: string; order_value_inr: number; delivered_at: string; payment_method: string } | null
  product: { sku: string; name: string; category: string } | null
  delivery_agent?: { user_code: string; full_name: string; email?: string; email_verified?: boolean; eligible?: boolean } | null
  delivery_feedback?: DeliveryFeedbackItem[]
  evidence: EvidenceRecord[]
  investigation: {
    investigation_id: string
    summary: string
    explanation_source?: string
    llm_provider?: string
    llm_model?: string
    llm_error?: string | null
    structured_explanation?: {
      investigation_summary: string
      key_findings: string[]
      suspicious_indicators: string[]
      supporting_evidence: string[]
      evidence_gaps: string[]
      risk_explanation: string
      recommended_action: string
      confidence_or_uncertainty: string
      human_review_required: boolean
    } | null
    timeline: Array<{ step: number; event: string; timestamp: string }>
    policy_evaluation?: {
      policy_version: string
      recommended_action: string
      triggered_rules: Array<{ rule_code: string; severity: string; message: string }>
      recommendations: string[]
    }
  } | null
  agent_executions: AgentExecution[]
  risk_assessment: RiskAssessment | null
  decisions: SupervisorDecisionItem[]
}

export function WorkstationPage() {
  const { user } = useAuth()
  const { claimId: routeClaimId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const activeClaimId = routeClaimId || 'CLM-2085'
  const isSupervisor = user?.role === 'Investigation Supervisor'
  const isAdmin = user?.role === 'admin' || user?.role === 'System Administrator'

  const [notes, setNotes] = useState('')
  const [workflowMsg, setWorkflowMsg] = useState<string | null>(null)
  const [workflowErr, setWorkflowErr] = useState<string | null>(null)
  const [invStatusMsg, setInvStatusMsg] = useState<string | null>(null)
  const [editingClaim, setEditingClaim] = useState(false)
  const [editWeight, setEditWeight] = useState('')
  const [editReason, setEditReason] = useState('')
  const [editMsg, setEditMsg] = useState<string | null>(null)

  const { data: claimList } = useQuery({
    queryKey: ['claims-selector'],
    queryFn: () => apiFetch<{ items: ReturnClaim[] }>('/claims?page_size=50'),
    refetchInterval: 15000,
  })

  const { data, isLoading, error } = useQuery({
    queryKey: ['claim-detail', activeClaimId],
    queryFn: () => apiFetch<ClaimDetailResponse>(`/claims/${activeClaimId}`),
    refetchInterval: 15000,
  })

  const runInvestigationMutation = useMutation({
    mutationFn: () => apiFetch(`/investigations/run/${activeClaimId}`, { method: 'POST' }),
    onSuccess: () => {
      setInvStatusMsg('All 7 specialist agents completed and persisted findings to MongoDB.')
      invalidateAllWorkflowQueries(queryClient, activeClaimId)
    },
    onError: (err) => setInvStatusMsg(err instanceof Error ? err.message : 'Investigation failed'),
  })

  const saveNoteMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/claims/${activeClaimId}/notes`, {
        method: 'POST',
        body: JSON.stringify({ note: notes.trim() }),
      }),
    onSuccess: () => {
      setWorkflowErr(null)
      setWorkflowMsg('Investigation note saved to MongoDB and Audit Trail.')
      setNotes('')
      invalidateAllWorkflowQueries(queryClient, activeClaimId)
    },
    onError: (err) => setWorkflowErr(err instanceof Error ? err.message : 'Failed to save note'),
  })

  const forwardSupervisorMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/claims/${activeClaimId}/forward-to-supervisor`, {
        method: 'POST',
        body: JSON.stringify({ notes: notes.trim() || undefined }),
      }),
    onSuccess: () => {
      setWorkflowErr(null)
      setWorkflowMsg('Investigation report PDF generated, persisted, forwarded to Supervisor, and queued for Delivery Agent email.')
      setNotes('')
      invalidateAllWorkflowQueries(queryClient, activeClaimId)
    },
    onError: (err) => setWorkflowErr(err instanceof Error ? err.message : 'Failed to forward investigation'),
  })

  const adminReassignMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/claims/${activeClaimId}/assign-delivery-agent`, {
        method: 'POST',
        body: JSON.stringify({ reason: 'Admin assignment recovery for pending or ineligible Delivery Agent.' }),
      }),
    onSuccess: () => {
      setWorkflowErr(null)
      setWorkflowMsg('Assigned an eligible Delivery Agent and logged assignment history.')
      invalidateAllWorkflowQueries(queryClient, activeClaimId)
    },
    onError: (err) => setWorkflowErr(err instanceof Error ? err.message : 'Assignment failed'),
  })

  const updateClaimMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/claims/${activeClaimId}`, {
        method: 'PATCH',
        body: JSON.stringify({
          courier_inbound_weight_grams: editWeight.trim() ? Number(editWeight) : null,
          return_reason_text: editReason.trim() || undefined,
        }),
      }),
    onSuccess: () => {
      setEditMsg('Claim details updated in MongoDB & Audit Trail.')
      setEditingClaim(false)
      invalidateAllWorkflowQueries(queryClient, activeClaimId)
    },
    onError: (err) => setEditMsg(err instanceof Error ? err.message : 'Update failed'),
  })

  if (isLoading) return <LoadingPanel label={`Loading investigation workstation for ${activeClaimId}...`} />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Claim not found'} />
  }

  const { claim, customer, customer_stats, prior_claims, order, product, evidence, investigation, agent_executions, risk_assessment, decisions } = data
  const allFindings = agent_executions.flatMap((ex) => ex.findings || [])

  return (
    <>
      {/* Case Header Strip */}
      <section className="bg-surface border border-border rounded px-gutter-xl py-gutter-lg flex flex-wrap items-center justify-between gap-gutter-lg">
        <div>
          <div className="flex flex-wrap items-center gap-gutter-sm">
            <select
              aria-label="Select claim to investigate"
              value={activeClaimId}
              onChange={(e) => navigate(`/workstation/${e.target.value}`)}
              className="rounded-sm border-border bg-surface font-mono text-title-md text-text-primary py-1 px-gutter-sm"
            >
              {(claimList?.items || [claim]).map((c) => (
                <option key={c.claim_id} value={c.claim_id}>
                  {c.claim_id} · {c.product_name}
                </option>
              ))}
            </select>
            <RiskBadge category={claim.risk_category} score={claim.risk_score} />
            <StatusBadge status={claim.status} />
          </div>
          <p className="font-body text-body-sm text-text-secondary mt-gutter-xs">
            Customer: <strong className="text-text-primary">{customer?.full_name || claim.customer_id}</strong> (
            <span className="font-mono">{claim.customer_id}</span>) · Order:{' '}
            <span className="font-mono">{claim.order_id}</span> · Assigned:{' '}
            <strong className="text-text-primary">{claim.assigned_analyst || 'Unassigned'}</strong>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-sm">
          <button
            type="button"
            disabled={runInvestigationMutation.isPending}
            onClick={() => {
              setInvStatusMsg(null)
              runInvestigationMutation.mutate()
            }}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-60"
          >
            <Play className="w-3.5 h-3.5" />
            <span>
              {runInvestigationMutation.isPending
                ? 'Running 7 Agents...'
                : investigation
                  ? 'Re-Run 7-Agent Investigation'
                  : 'Initiate Investigation'}
            </span>
          </button>
          <Link
            to={`/fraud-network?customer=${claim.customer_id}`}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label text-text-primary hover:bg-surface-secondary"
          >
            <Share2 className="w-3.5 h-3.5 text-primary" />
            <span>Inspect Graph</span>
          </Link>
          <Link
            to={`/evidence-inspector?claim=${claim.claim_id}`}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label text-text-primary hover:bg-surface-secondary"
          >
            <ScanEye className="w-3.5 h-3.5 text-primary" />
            <span>Inspect Photo</span>
          </Link>
          <Link
            to={`/reports?claim=${claim.claim_id}`}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label text-text-primary hover:bg-surface-secondary"
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Case Report</span>
          </Link>
        </div>
      </section>

      {invStatusMsg && (
        <div className="p-gutter-sm rounded-sm bg-primary-container border border-border text-on-primary-container text-body-sm">
          {invStatusMsg}
        </div>
      )}

      {/* Three-Column Investigation Workstation */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg">
        {/* LEFT COLUMN (3 cols) */}
        <div className="xl:col-span-3 flex flex-col gap-gutter-lg">
          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-sm text-text-primary">Customer Profile</h2>
              <span className="font-mono text-mono-sm text-text-secondary">{claim.customer_id}</span>
            </header>
            <dl className="flex flex-col gap-gutter-sm text-body-sm">
              <div className="flex justify-between">
                <dt className="text-text-secondary">Account Created</dt>
                <dd className="text-text-primary tabular-nums">{formatDateDDMMMYYYY(customer?.created_at)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Total Orders</dt>
                <dd className="text-text-primary tabular-nums">{customer_stats.total_orders} orders</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Prior Returns</dt>
                <dd className="text-risk-high-text font-medium tabular-nums">
                  {customer_stats.prior_returns} ({customer_stats.return_rate_pct}%)
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Prior Refunds</dt>
                <dd className="text-text-primary tabular-nums">{formatINR(customer_stats.lifetime_refunds_inr)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">City / PIN</dt>
                <dd className="text-text-primary">
                  {customer?.city || '—'} · {customer?.pin_code || '—'}
                </dd>
              </div>
            </dl>
          </article>

          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-sm text-text-primary">Order &amp; Claim Details</h2>
              <div className="flex items-center gap-gutter-sm">
                <span className="font-mono text-mono-sm text-text-secondary">{claim.order_id}</span>
                <button
                  type="button"
                  onClick={() => {
                    setEditWeight(claim.courier_inbound_weight_grams != null ? String(claim.courier_inbound_weight_grams) : '')
                    setEditReason(claim.return_reason_text)
                    setEditMsg(null)
                    setEditingClaim((v) => !v)
                  }}
                  className="text-label-sm font-label text-primary hover:underline"
                >
                  {editingClaim ? 'Cancel' : 'Edit'}
                </button>
              </div>
            </header>
            <dl className="flex flex-col gap-gutter-sm text-body-sm">
              <div className="flex flex-col gap-gutter-xs">
                <dt className="text-text-secondary">Product</dt>
                <dd className="text-text-primary font-medium">
                  {product?.name || claim.product_name} ({claim.product_sku || order?.sku})
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Refund Requested</dt>
                <dd className="text-text-primary tabular-nums">{formatINR(claim.refund_amount_inr)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Inbound Weight</dt>
                <dd className="text-text-primary tabular-nums">
                  {claim.courier_inbound_weight_grams != null ? `${claim.courier_inbound_weight_grams} g` : 'Pending scan'}
                </dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Delivered</dt>
                <dd className="text-text-primary tabular-nums">{formatDateDDMMMYYYY(order?.delivered_at)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Claim Filed</dt>
                <dd className="text-text-primary tabular-nums">{formatDateDDMMMYYYY(claim.created_at)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Delivery Agent</dt>
                <dd className="text-text-primary text-right">
                  {data.delivery_agent ? (
                    <span>
                      {data.delivery_agent.full_name} ({data.delivery_agent.user_code})
                      {!data.delivery_agent.eligible && (
                        <span className="block text-label-sm text-risk-critical-text">Account Ineligible</span>
                      )}
                    </span>
                  ) : (
                    <span className="text-risk-medium-text">delivery_assignment_pending</span>
                  )}
                </dd>
              </div>
              {isAdmin && (!data.delivery_agent || !data.delivery_agent.eligible) && claim.status !== 'ACCEPTED' && claim.status !== 'REJECTED' && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => adminReassignMutation.mutate()}
                    className="text-label-sm font-label text-primary hover:underline"
                  >
                    Admin: Assign Eligible Delivery Agent
                  </button>
                </div>
              )}
              <div className="flex flex-col gap-gutter-xs pt-gutter-xs border-t border-border">
                <dt className="text-text-secondary">Reported Reason ({claim.return_reason_category})</dt>
                <dd className="text-text-primary">{claim.return_reason_text}</dd>
              </div>
            </dl>
            {editingClaim && (
              <div className="pt-gutter-sm border-t border-border flex flex-col gap-gutter-xs text-body-sm">
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-label text-text-secondary">Inbound Weight (grams)</span>
                  <input
                    type="number"
                    min={0}
                    value={editWeight}
                    onChange={(e) => setEditWeight(e.target.value)}
                    placeholder="e.g. 380"
                    className="rounded-sm border-border text-body-sm tabular-nums"
                  />
                </label>
                <label className="flex flex-col gap-1">
                  <span className="text-label-sm font-label text-text-secondary">Claim Narrative</span>
                  <textarea
                    rows={2}
                    value={editReason}
                    onChange={(e) => setEditReason(e.target.value)}
                    className="rounded-sm border-border text-body-sm"
                  />
                </label>
                <p className="text-label-sm text-text-secondary">
                  Delivery Agent assignment is automatic and cannot be changed manually here.
                </p>
                <button
                  type="button"
                  disabled={updateClaimMutation.isPending}
                  onClick={() => updateClaimMutation.mutate()}
                  className="px-gutter-md py-1 rounded-sm bg-primary text-on-primary text-label-sm font-label hover:bg-primary-hover"
                >
                  {updateClaimMutation.isPending ? 'Saving...' : 'Save Claim Updates'}
                </button>
              </div>
            )}
            {editMsg && <p className="text-body-sm text-risk-low-text">{editMsg}</p>}
          </article>

          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-sm text-text-primary">Customer Prior Claims</h2>
              <span className="text-label-sm font-label text-text-secondary">{prior_claims.length} Prior</span>
            </header>
            <div className="flex flex-col gap-gutter-sm text-body-sm">
              {prior_claims.length === 0 ? (
                <p className="text-text-secondary">No prior return claims for this customer.</p>
              ) : (
                prior_claims.map((pc) => (
                  <Link
                    key={pc.claim_id}
                    to={`/workstation/${pc.claim_id}`}
                    className="p-gutter-sm rounded-sm bg-surface-secondary border border-border hover:bg-surface-hover block"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1 font-mono text-mono-sm">
                      <span className="text-primary shrink-0">{pc.claim_id}</span>
                      <span className="text-text-primary text-[11px] truncate max-w-full">{pc.status}</span>
                    </div>
                    <p className="text-text-secondary mt-0.5">
                      {pc.order_id} · {formatINR(pc.refund_amount_inr)}
                    </p>
                  </Link>
                ))
              )}
            </div>
          </article>

          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
            <header className="flex items-center justify-between">
              <h2 className="font-title text-title-sm text-text-primary">
                Attached Evidence ({evidence.length})
              </h2>
              <Link to={`/evidence-inspector?claim=${claim.claim_id}`} className="text-label-md font-label text-primary hover:underline">
                Compare
              </Link>
            </header>
            {evidence.length > 0 ? (
              <div className="flex flex-col gap-gutter-sm">
                {evidence.map((ev) => {
                  const isCustomer =
                    ev.evidence_category === 'customer_submitted_evidence' ||
                    ev.evidence_source === 'customer_submitted_bulk_import'
                  const isDelivery =
                    ev.uploaded_by_role === 'Delivery Agent' ||
                    ev.evidence_category === 'delivery_inspection_evidence'
                  const badgeLabel = isCustomer
                    ? 'Customer Submitted'
                    : isDelivery
                      ? 'Delivery Inspection'
                      : 'Analyst Upload'
                  return (
                    <div key={ev.evidence_id} className="p-2 rounded-sm border border-border bg-surface-secondary flex flex-col gap-1.5">
                      <div className="flex items-center justify-between gap-2 text-[11px]">
                        <span className="px-1.5 py-0.5 rounded-xs bg-primary-container text-on-primary-container font-medium">
                          {badgeLabel}
                        </span>
                        <span className="font-mono text-text-secondary truncate">{ev.original_filename || ev.filename}</span>
                      </div>
                      <Link to={`/evidence-inspector?claim=${claim.claim_id}&evidence=${ev.evidence_id}`}>
                        <AuthImage
                          path={`/evidence/file/${ev.evidence_id}`}
                          alt={`Evidence ${ev.filename} for ${claim.claim_id}`}
                          className="w-full h-32 object-cover rounded-xs border border-border bg-surface"
                        />
                      </Link>
                      {ev.evidence_description && (
                        <p className="text-[11px] text-text-primary">{ev.evidence_description}</p>
                      )}
                      <p className="font-body text-[11px] text-text-secondary">
                        pHash similarity: {ev.analysis?.phash_similarity_pct ?? 'N/A'}% vs catalog reference. Supporting signal only.
                      </p>
                    </div>
                  )
                })}
              </div>
            ) : (
              <p className="font-body text-body-sm text-text-secondary">
                No photo uploaded yet. Upload in Evidence Inspector to include visual analysis.
              </p>
            )}
          </article>
        </div>

        {/* CENTER COLUMN (6 cols) */}
        <div className="xl:col-span-6 flex flex-col gap-gutter-lg">
          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex flex-wrap items-center justify-between gap-gutter-sm">
              <div className="flex items-center gap-gutter-sm">
                <h2 className="font-title text-title-md text-text-primary">Investigation Summary</h2>
                {investigation && (
                  <span
                    data-testid="explanation-provider-badge"
                    className={`px-gutter-xs py-0.5 rounded-xs text-label-sm font-label ${
                      investigation.explanation_source === 'gemini'
                        ? 'bg-primary-container text-on-primary-container'
                        : 'bg-surface-secondary text-text-secondary border border-border'
                    }`}
                  >
                    {investigation.explanation_source === 'gemini'
                      ? `Gemini (${investigation.llm_model || 'gemini-3.5-flash-lite'})`
                      : 'Deterministic Fallback'}
                  </span>
                )}
              </div>
              <span className="font-body text-body-sm text-text-secondary">
                {claim.is_synthetic ? 'Synthetic Demonstration Case' : 'Live Case'}
              </span>
            </header>
            <p className="font-body text-body-md text-text-primary">
              {investigation?.summary ||
                'No investigation executed yet. Click "Initiate Investigation" above to run all 7 specialist agents.'}
            </p>
            {investigation?.llm_error && (
              <p className="font-body text-body-sm text-risk-medium-text">
                Fallback note: {investigation.llm_error}
              </p>
            )}
            {investigation?.structured_explanation && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-sm text-body-sm border-t border-border pt-gutter-sm">
                <div>
                  <div className="text-label-sm font-label text-text-secondary uppercase mb-1">Key Findings</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-text-primary">
                    {investigation.structured_explanation.key_findings.slice(0, 3).map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <div className="text-label-sm font-label text-text-secondary uppercase mb-1">Evidence Gaps &amp; Uncertainty</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-text-secondary">
                    {investigation.structured_explanation.evidence_gaps.slice(0, 3).map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
            {investigation?.policy_evaluation && (
              <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm">
                <strong className="text-text-primary">Policy Guidance ({investigation.policy_evaluation.policy_version}):</strong>{' '}
                {investigation.policy_evaluation.recommended_action}
                {investigation.policy_evaluation.triggered_rules?.length > 0 && (
                  <ul className="list-disc pl-5 mt-1 text-text-secondary">
                    {investigation.policy_evaluation.triggered_rules.map((r) => (
                      <li key={r.rule_code}>
                        <span className="font-mono text-text-primary">{r.rule_code}</span>: {r.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </article>

          {/* 7 Specialist Agent Executions */}
          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
              <div>
                <h2 className="font-title text-title-md text-text-primary">Specialist Agent Execution Details (7 Services)</h2>
                <p className="text-body-sm text-text-secondary">Click any service row to inspect inputs, tools, execution time, and findings.</p>
              </div>
              <div className="flex items-center gap-gutter-xs text-label-sm font-label">
                <span className="px-gutter-xs py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text">
                  {agent_executions.filter((e) => e.status === 'completed').length} Completed
                </span>
                <span className="px-gutter-xs py-0.5 rounded-xs bg-surface-secondary text-text-secondary border border-border">
                  {agent_executions.filter((e) => e.status !== 'completed').length} Partial/Skipped
                </span>
              </div>
            </header>

            <div className="divide-y divide-border">
              {agent_executions.length === 0 ? (
                <p className="py-gutter-md text-body-sm text-text-secondary">
                  No specialist agent executions recorded yet.
                </p>
              ) : (
                agent_executions.map((ex, idx) => (
                  <details key={ex.execution_id} open={idx === 0} className="py-gutter-sm group">
                    <summary className="flex items-center justify-between cursor-pointer list-none">
                      <div className="flex items-center gap-gutter-sm">
                        <ChevronRight className="w-4 h-4 text-text-secondary group-open:rotate-90 transition-transform" />
                        <span className="font-title text-title-sm text-text-primary">
                          {ex.agent_code}: {ex.agent_name}
                        </span>
                        <span
                          className={`px-gutter-xs py-0.5 rounded-xs text-label-sm font-label ${
                            ex.status === 'completed'
                              ? 'bg-risk-low-bg text-risk-low-text'
                              : ex.status === 'failed'
                                ? 'bg-risk-critical-bg text-risk-critical-text'
                                : 'bg-surface-secondary text-text-secondary border border-border'
                          }`}
                        >
                          {ex.status}
                        </span>
                      </div>
                      <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                        {ex.execution_time_ms}ms · {ex.evidence_refs?.[0] || ex.execution_id}
                      </span>
                    </summary>
                    <div className="mt-gutter-sm pl-6 text-body-sm flex flex-col gap-gutter-xs text-text-secondary">
                      <div>
                        <strong className="text-text-primary">Tools Used:</strong>{' '}
                        <span className="font-mono text-mono-sm">{ex.tools_used.join(', ')}</span>
                      </div>
                      <div>
                        <strong className="text-text-primary">Summary:</strong>{' '}
                        {String((ex.outputs as Record<string, unknown>)?.summary || 'Completed')}
                      </div>
                      {ex.error_message && (
                        <div className="text-risk-critical-text">
                          <strong>Error:</strong> {ex.error_message}
                        </div>
                      )}
                    </div>
                  </details>
                ))
              )}
            </div>
          </article>

          {/* Evidence Findings Table */}
          <article className="bg-surface border border-border rounded overflow-hidden">
            <header className="px-gutter-lg py-gutter-md border-b border-border flex items-center justify-between">
              <h2 className="font-title text-title-md text-text-primary">Evidence Findings</h2>
              <span className="font-body text-body-sm text-text-secondary">Observed vs Inferred vs Hypothesis</span>
            </header>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead className="bg-surface-secondary border-b border-border">
                  <tr>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">ID</th>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Description</th>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Classification</th>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-body-sm">
                  {allFindings.map((f, i) => (
                    <tr key={`${f.finding_id}-${i}`}>
                      <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-text-primary">{f.finding_id}</td>
                      <td className="px-gutter-md py-gutter-sm text-text-primary">{f.description}</td>
                      <td className="px-gutter-md py-gutter-sm">
                        <span
                          className={`px-gutter-xs py-0.5 rounded-xs text-label-sm font-label ${
                            f.classification === 'OBSERVED'
                              ? 'bg-primary-container text-on-primary-container'
                              : f.classification === 'INFERRED'
                                ? 'bg-risk-medium-bg text-risk-medium-text'
                                : 'bg-surface-secondary text-text-secondary border border-border'
                          }`}
                        >
                          {f.classification}
                        </span>
                      </td>
                      <td className="px-gutter-md py-gutter-sm font-mono text-mono-sm text-text-secondary">{f.source_ref}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>

          {/* Investigation Timeline */}
          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <h2 className="font-title text-title-md text-text-primary">Investigation Timeline</h2>
            <ol className="flex flex-col gap-gutter-sm text-body-sm">
              {(investigation?.timeline || []).map((t) => (
                <li key={t.step} className="flex items-center justify-between py-gutter-xs border-b border-border last:border-b-0">
                  <span className="text-text-primary">
                    {t.step}. {t.event}
                  </span>
                  <span className="font-mono text-mono-sm text-text-secondary tabular-nums">
                    {formatDateTimeIST(t.timestamp)}
                  </span>
                </li>
              ))}
            </ol>
          </article>
        </div>

        {/* RIGHT COLUMN (3 cols) */}
        <div className="xl:col-span-3 flex flex-col gap-gutter-lg">
          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between">
              <h2 className="font-title text-title-sm text-text-primary">Risk Assessment</h2>
              <RiskBadge category={risk_assessment?.risk_category || claim.risk_category} />
            </header>
            <div className="grid grid-cols-3 gap-gutter-xs text-center border-b border-border pb-gutter-md">
              <div className="p-gutter-xs rounded-xs bg-surface-secondary">
                <div className="text-label-sm font-label text-text-secondary">Score</div>
                <div className="font-headline text-title-lg text-text-primary tabular-nums">
                  {risk_assessment?.composite_score ?? claim.risk_score ?? '—'}
                </div>
              </div>
              <div className="p-gutter-xs rounded-xs bg-surface-secondary">
                <div className="text-label-sm font-label text-text-secondary">Confidence</div>
                <div className="font-headline text-title-lg text-text-primary tabular-nums">
                  {risk_assessment?.confidence ?? claim.confidence ?? '—'}
                </div>
              </div>
              <div className="p-gutter-xs rounded-xs bg-surface-secondary">
                <div className="text-label-sm font-label text-text-secondary">Complete</div>
                <div className="font-headline text-title-lg text-text-primary tabular-nums">
                  {risk_assessment ? `${risk_assessment.data_completeness}%` : '—'}
                </div>
              </div>
            </div>
            <div className="flex flex-col gap-gutter-sm text-body-sm">
              {(risk_assessment?.factors || []).map((fac) => (
                <div key={fac.factor_key} className="flex justify-between">
                  <span className="text-text-secondary">
                    {fac.factor_name.split(' ')[0]} ({fac.weight_percent}%)
                  </span>
                  <span className="font-mono tabular-nums">
                    {fac.is_missing ? 'Missing (0)' : `${fac.weighted_contribution} / ${fac.weight_percent}`}
                  </span>
                </div>
              ))}
            </div>
          </article>

          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm text-body-sm">
            <h2 className="font-title text-title-sm text-text-primary border-b border-border pb-gutter-xs">
              Safeguards &amp; Counter-Evidence
            </h2>
            <div>
              <span className="font-medium text-text-primary">Missing Evidence:</span>
              <p className="text-text-secondary">
                {risk_assessment?.missing_evidence?.length
                  ? risk_assessment.missing_evidence.join(' ')
                  : 'All primary evidence channels present.'}
              </p>
            </div>
            <div>
              <span className="font-medium text-risk-low-text">Counter-Evidence:</span>
              <p className="text-text-secondary">
                {risk_assessment?.counter_evidence?.length
                  ? risk_assessment.counter_evidence.join(' ')
                  : 'None recorded.'}
              </p>
            </div>
            <div className="p-gutter-sm rounded-xs bg-surface-secondary border border-border text-text-secondary">
              <strong className="text-text-primary">Escalation Rule:</strong>{' '}
              {risk_assessment?.critical_rule_applied || 'Scores >= 80 with >= 2 independent factors escalate to Supervisor.'}
            </div>
          </article>

          <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
            <header className="border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-sm text-text-primary">Investigation Handoff &amp; Forwarding</h2>
              <p className="font-body text-body-sm text-text-secondary">
                Analysts investigate and forward to Supervisor; only the Investigation Supervisor can Accept or Reject claims.
              </p>
            </header>

            <dl className="flex flex-col gap-gutter-xs text-body-sm bg-surface-secondary p-gutter-sm rounded-sm border border-border">
              <div className="flex justify-between">
                <dt className="text-text-secondary">Investigation Status</dt>
                <dd className="font-mono text-text-primary">{claim.investigation_status || 'pending'}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Forwarded to Supervisor</dt>
                <dd className="font-mono text-text-primary">{claim.forwarded_to_supervisor ? 'Yes' : 'No'}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Delivery Feedback</dt>
                <dd className="font-mono text-text-primary">{claim.delivery_feedback_status || 'pending'}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-text-secondary">Supervisor Status</dt>
                <dd className="font-mono text-text-primary">{claim.supervisor_review_status || 'pending'}</dd>
              </div>
            </dl>

            {claim.supervisor_feedback_to_analyst && (
              <div className="p-gutter-sm rounded-sm bg-risk-medium-bg border border-border text-risk-medium-text text-body-sm">
                <strong>Supervisor Note:</strong> {claim.supervisor_feedback_to_analyst}
              </div>
            )}

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-text-primary">Investigation Notes</span>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Document findings for the Investigation Supervisor..."
                className="w-full rounded-sm border-border bg-surface text-body-sm text-text-primary focus:border-primary focus:ring-1 focus:ring-primary"
              />
            </label>

            <div className="flex flex-col gap-gutter-sm">
              <button
                type="button"
                disabled={notes.trim().length < 3 || saveNoteMutation.isPending}
                onClick={() => saveNoteMutation.mutate()}
                className="w-full px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-text-primary text-label-md font-label hover:bg-surface-secondary disabled:opacity-50"
              >
                {saveNoteMutation.isPending ? 'Saving Note...' : 'Save Investigation Note'}
              </button>

              <button
                type="button"
                disabled={
                  !investigation ||
                  Boolean(claim.forwarded_to_supervisor) ||
                  claim.status === 'ACCEPTED' ||
                  claim.status === 'REJECTED' ||
                  forwardSupervisorMutation.isPending
                }
                onClick={() => forwardSupervisorMutation.mutate()}
                className="w-full px-gutter-md py-gutter-sm rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover flex items-center justify-between disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <span>
                  {claim.forwarded_to_supervisor
                    ? 'Forwarded to Supervisor'
                    : forwardSupervisorMutation.isPending
                      ? 'Forwarding...'
                      : 'Forward Completed Investigation to Supervisor'}
                </span>
                <Send className="w-4 h-4 shrink-0" />
              </button>

              {isSupervisor && (
                <Link
                  to={`/review-center?claim=${claim.claim_id}`}
                  className="w-full text-center px-gutter-md py-gutter-xs rounded-sm border border-primary text-primary text-label-md font-label hover:bg-primary-container"
                >
                  Open in Supervisor Review Center
                </Link>
              )}
            </div>

            {workflowMsg && (
              <div className="p-gutter-sm rounded-sm bg-risk-low-bg border border-border text-risk-low-text text-body-sm">
                {workflowMsg}
              </div>
            )}
            {workflowErr && <ErrorBanner message={workflowErr} />}

            {(claim.investigation_notes || []).length > 0 && (
              <div className="pt-gutter-sm border-t border-border text-body-sm space-y-1">
                <span className="text-label-sm font-label text-text-secondary uppercase">Saved Notes</span>
                {claim.investigation_notes!.slice(-3).map((n) => (
                  <div key={n.note_id} className="text-text-secondary">
                    <strong className="text-text-primary">{n.author_name}:</strong> {n.note}
                  </div>
                ))}
              </div>
            )}

            {decisions.length > 0 && (
              <div className="pt-gutter-sm border-t border-border text-body-sm">
                <span className="text-label-sm font-label text-text-secondary uppercase">Latest Supervisor Decision</span>
                <p className="text-text-primary font-medium mt-0.5">{decisions[0].decision}</p>
                <p className="text-text-secondary">
                  {decisions[0].supervisor_name || decisions[0].analyst_name} · {formatDateTimeIST(decisions[0].decided_at)}
                </p>
              </div>
            )}
          </article>
        </div>
      </div>
    </>
  )
}
