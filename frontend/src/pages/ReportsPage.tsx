import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Clock, Download, Mail, Printer, RefreshCw, Send, UserX } from 'lucide-react'
import { apiDownloadBlob, apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { invalidateAllWorkflowQueries } from '@/hooks/useRealtimeSync'
import { formatDateTimeIST, formatINR } from '@/utils/format'
import type { AgentExecution, EmailDeliveryStatus, EmailDeliverySummary, EvidenceRecord, ReturnClaim, RiskAssessment } from '@/types/api'

interface ReportResponse {
  report_id: string
  generated_at: string
  claim: ReturnClaim
  customer: { customer_id: string; full_name: string; city: string; pin_code: string } | null
  order: { order_id: string; order_value_inr: number; payment_method: string } | null
  investigation: { investigation_id: string; summary: string; findings: Array<{ classification: string; description: string; source_ref: string }> } | null
  risk_assessment: RiskAssessment | null
  agent_executions: AgentExecution[]
  evidence?: EvidenceRecord[]
  analyst_decisions: Array<{ decision: string; analyst_name: string; notes: string; decided_at: string }>
  audit_trail: Array<{ sequence: number; event_type: string; actor_email: string; digest_short: string; timestamp_iso: string }>
  email_delivery?: EmailDeliverySummary | null
  disclaimer: string
}

function resolveDeliveryBadge(
  statusVal: EmailDeliveryStatus | undefined,
  deliveryState: string | undefined,
  inboxVerified: boolean | undefined,
): { label: string; badgeClass: string; Icon: typeof CheckCircle2 } {
  const state = (deliveryState || '').toUpperCase()
  if (state === 'DELIVERED' && inboxVerified) {
    return {
      label: 'Delivered (Verified)',
      badgeClass: 'bg-risk-low-bg text-risk-low-text border border-border',
      Icon: CheckCircle2,
    }
  }
  if (state === 'SMTP_ACCEPTED' || statusVal === 'sent') {
    return {
      label: 'SMTP Accepted · Inbox Unverified',
      badgeClass: 'bg-risk-medium-bg text-risk-medium-text border border-border',
      Icon: Mail,
    }
  }
  if (state === 'DEFERRED') {
    return {
      label: 'Deferred (4xx)',
      badgeClass: 'bg-risk-medium-bg text-risk-medium-text border border-border',
      Icon: Clock,
    }
  }
  if (state === 'BOUNCED') {
    return {
      label: 'Bounced',
      badgeClass: 'bg-risk-critical-bg text-risk-critical-text border border-border',
      Icon: AlertTriangle,
    }
  }
  if (state === 'REJECTED') {
    return {
      label: 'Rejected by SMTP',
      badgeClass: 'bg-risk-critical-bg text-risk-critical-text border border-border',
      Icon: AlertTriangle,
    }
  }
  if (statusVal === 'recipient_not_assigned') {
    return {
      label: 'Recipient Not Assigned',
      badgeClass: 'bg-surface-secondary text-text-secondary border border-border',
      Icon: UserX,
    }
  }
  if (state === 'FAILED' || statusVal === 'failed') {
    return {
      label: 'Email Failed',
      badgeClass: 'bg-risk-critical-bg text-risk-critical-text border border-border',
      Icon: AlertTriangle,
    }
  }
  if (state === 'DISPATCHING') {
    return {
      label: 'Dispatching',
      badgeClass: 'bg-risk-medium-bg text-risk-medium-text border border-border',
      Icon: Clock,
    }
  }
  return {
    label: state === 'QUEUED' || statusVal === 'pending' ? 'Email Pending (Queued)' : (state || 'Unknown'),
    badgeClass: 'bg-risk-medium-bg text-risk-medium-text border border-border',
    Icon: Clock,
  }
}

const SUPERVISOR_OR_ADMIN_ROLES = new Set([
  'admin',
  'System Administrator',
  'Investigation Supervisor',
])

export function ReportsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedClaim = searchParams.get('claim') || 'CLM-2085'
  const [downloading, setDownloading] = useState(false)
  const [actionBanner, setActionBanner] = useState<string | null>(null)
  const canManageDeliveryEmail = Boolean(user && SUPERVISOR_OR_ADMIN_ROLES.has(user.role))

  const { data: claimsData } = useQuery({
    queryKey: ['claims-report-select'],
    queryFn: () => apiFetch<{ items: ReturnClaim[] }>('/claims?page_size=50'),
  })

  const { data: report, isLoading, error } = useQuery({
    queryKey: ['report', selectedClaim],
    queryFn: () => apiFetch<ReportResponse>(`/reports/${selectedClaim}`),
    refetchInterval: 15000,
  })

  const finalizeMutation = useMutation({
    mutationFn: () => apiFetch<ReportResponse>(`/reports/${selectedClaim}/generate`, { method: 'POST' }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['report', selectedClaim], updated)
      invalidateAllWorkflowQueries(queryClient, selectedClaim)
      setActionBanner(
        `Internal investigation report ${updated.report_id} generated and persisted to Audit Trail. Forward via Workstation for Supervisor review.`
      )
    },
    onError: (err) => setActionBanner(err instanceof Error ? err.message : 'Report generation failed'),
  })

  const resendMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ email_delivery: EmailDeliverySummary }>(`/reports/${selectedClaim}/resend-email`, {
        method: 'POST',
      }),
    onSuccess: (res) => {
      invalidateAllWorkflowQueries(queryClient, selectedClaim)
      const st = res.email_delivery?.status
      setActionBanner(
        st === 'sent'
          ? 'Delivery-agent PDF report re-sent successfully via SMTP.'
          : res.email_delivery?.error_message || `Resend status: ${st}`
      )
    },
    onError: (err) => setActionBanner(err instanceof Error ? err.message : 'Resend failed'),
  })

  const retryAssignmentEmailMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ delivery: EmailDeliverySummary }>(`/claims/${selectedClaim}/retry-assignment-notification`, {
        method: 'POST',
      }),
    onSuccess: (res) => {
      invalidateAllWorkflowQueries(queryClient, selectedClaim)
      const st = res.delivery?.status
      setActionBanner(
        st === 'sent'
          ? 'Initial assignment notification email sent successfully.'
          : res.delivery?.error_message || `Assignment notification status: ${st}`
      )
    },
    onError: (err) => setActionBanner(err instanceof Error ? err.message : 'Assignment email retry failed'),
  })

  const handleDownloadPdf = async () => {
    setDownloading(true)
    try {
      const blob = await apiDownloadBlob(`/reports/${selectedClaim}/pdf`)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `RPT-${selectedClaim.replace('CLM-', '')}.pdf`
      a.click()
      URL.revokeObjectURL(url)
      queryClient.invalidateQueries({ queryKey: ['report', selectedClaim] })
      queryClient.invalidateQueries({ queryKey: ['audit-logs'] })
    } finally {
      setDownloading(false)
    }
  }

  const delivery = report?.email_delivery
  const deliveryStatus: EmailDeliveryStatus = delivery?.status || 'pending'
  const statusMeta = resolveDeliveryBadge(
    deliveryStatus,
    delivery?.delivery_state,
    delivery?.inbox_delivery_verified,
  )
  const StatusIcon = statusMeta.Icon
  const assignMeta = delivery?.assignment_notification
    ? resolveDeliveryBadge(
        delivery.assignment_notification.status,
        delivery.assignment_notification.delivery_state,
        delivery.assignment_notification.inbox_delivery_verified,
      )
    : null

  return (
    <>
      <div className="no-print flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">
            Investigation Case Report {report ? `· ${report.report_id}` : ''}
          </h1>
          <p className="font-body text-body-md text-text-secondary">
            Print-structured dossier compiling claim facts, all 7 specialist agent findings, analyst determinations, and automated delivery-agent dispatch.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-sm">
          <select
            aria-label="Select case report"
            value={selectedClaim}
            onChange={(e) => {
              setActionBanner(null)
              setSearchParams({ claim: e.target.value })
            }}
            className="rounded-sm border-border bg-surface text-body-md py-gutter-xs px-gutter-md"
          >
            {(claimsData?.items || []).map((c) => (
              <option key={c.claim_id} value={c.claim_id}>
                {c.claim_id} · {c.product_name}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label hover:bg-surface-secondary"
          >
            <Printer className="w-4 h-4" />
            <span>Print</span>
          </button>

          <button
            type="button"
            disabled={finalizeMutation.isPending || !report}
            onClick={() => finalizeMutation.mutate()}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-text-primary text-label-md font-label hover:bg-surface-secondary disabled:opacity-60"
          >
            <Send className="w-4 h-4 text-primary" />
            <span>{finalizeMutation.isPending ? 'Generating Report...' : 'Generate Investigation Report'}</span>
          </button>

          <button
            type="button"
            disabled={downloading || !report}
            onClick={handleDownloadPdf}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-60"
          >
            <Download className="w-4 h-4" />
            <span>{downloading ? 'Exporting PDF...' : 'Export PDF'}</span>
          </button>
        </div>
      </div>

      {actionBanner && (
        <div className="no-print p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm text-text-primary">
          {actionBanner}
        </div>
      )}

      {isLoading ? (
        <LoadingPanel label="Generating investigation dossier..." />
      ) : error || !report ? (
        <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load report'} />
      ) : (
        <>
          <section
            data-testid="email-delivery-card"
            className="no-print bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md max-w-4xl"
          >
            <div className="flex flex-wrap items-center justify-between gap-gutter-md">
              <div className="flex items-center gap-gutter-sm">
                <Mail className="w-4 h-4 text-primary" />
                <h2 className="font-title text-title-md text-text-primary">Delivery Agent PDF Dispatch</h2>
                <span
                  data-testid="email-delivery-status-badge"
                  className={`inline-flex items-center gap-1 px-gutter-sm py-0.5 rounded-xs text-label-sm font-label ${statusMeta.badgeClass}`}
                >
                  <StatusIcon className="w-3.5 h-3.5" />
                  <span>{statusMeta.label}</span>
                </span>
              </div>

              {canManageDeliveryEmail && (
                <button
                  type="button"
                  disabled={resendMutation.isPending || !delivery?.recipient_agent_id}
                  onClick={() => resendMutation.mutate()}
                  className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-label-md font-label text-text-primary hover:bg-surface-secondary disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${resendMutation.isPending ? 'animate-spin' : ''}`} />
                  <span>{resendMutation.isPending ? 'Resending...' : 'Resend Email'}</span>
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md text-body-sm">
              <div>
                <div className="text-label-sm font-label text-text-secondary uppercase">Current Canonical Recipient</div>
                <div className="text-text-primary font-medium mt-0.5">
                  {delivery?.recipient_name
                    ? `${delivery.recipient_name} (${delivery.recipient_agent_id})`
                    : 'Not Assigned'}
                </div>
                {(delivery?.recipient_email || delivery?.masked_recipient_email) && (
                  <div className="font-mono text-mono-sm text-text-secondary">
                    {canManageDeliveryEmail
                      ? delivery?.recipient_email || delivery?.masked_recipient_email
                      : delivery?.masked_recipient_email}
                  </div>
                )}
              </div>

              <div>
                <div className="text-label-sm font-label text-text-secondary uppercase">Investigation Report Email</div>
                <div className="text-text-primary tabular-nums mt-0.5">
                  {delivery?.sent_at ? formatDateTimeIST(delivery.sent_at) : 'Not dispatched yet'}
                </div>
                <div className="text-[11px] text-text-secondary mt-0.5">
                  State: <span className="font-mono">{delivery?.delivery_state || 'QUEUED'}</span>
                  {delivery?.smtp_code ? ` (${delivery.smtp_code})` : ''} · Inbox Verified:{' '}
                  <span className="font-mono">{delivery?.inbox_delivery_verified ? 'VERIFIED' : 'NOT VERIFIED'}</span>
                </div>
              </div>

              <div>
                <div className="text-label-sm font-label text-text-secondary uppercase">Report Version &amp; Telemetry</div>
                <div className="font-mono text-mono-sm text-text-secondary mt-0.5">
                  {delivery?.current_report_version || delivery?.report_version || report.report_id} · Operational Copy
                  {typeof delivery?.attempt_count === 'number' && delivery.attempt_count > 0
                    ? ` · Attempts: ${delivery.attempt_count}`
                    : ''}
                </div>
                {(delivery?.provider_queue_id || delivery?.provider_message_id || delivery?.last_retry_at) && (
                  <div className="font-mono text-[11px] text-text-secondary mt-0.5 break-all">
                    {delivery?.provider_queue_id || delivery?.provider_message_id
                      ? `Queue/Msg: ${delivery.provider_queue_id || delivery.provider_message_id}`
                      : ''}
                    {delivery?.last_retry_at ? ` · Last Retry: ${formatDateTimeIST(delivery.last_retry_at)}` : ''}
                  </div>
                )}
              </div>
            </div>

            {delivery?.status === 'sent' && !delivery?.inbox_delivery_verified && (
              <div className="p-gutter-sm rounded-xs bg-risk-medium-bg/40 border border-border text-[12px] text-text-primary">
                <strong>Report Email — SMTP Relay Accepted Only:</strong>{' '}
                {delivery.smtp_response || 'Accepted by Gmail SMTP relay (250 OK).'} Inbox placement vs Spam/Promotions is{' '}
                <span className="font-mono uppercase">NOT VERIFIED</span> by SMTP alone.
                {canManageDeliveryEmail && (
                  <span className="block text-[11px] text-text-secondary mt-0.5">
                    Retry/Resend is available via Supervisor/Admin above.
                  </span>
                )}
              </div>
            )}

            {delivery?.assignment_notification && (
              <div className="p-gutter-sm rounded-xs bg-surface-secondary border border-border flex flex-wrap items-center justify-between gap-gutter-sm text-body-sm">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-text-primary">Initial Assignment Email:</span>
                    {assignMeta && (
                      <span
                        data-testid="assignment-email-status-badge"
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-xs text-[11px] font-label ${assignMeta.badgeClass}`}
                      >
                        {assignMeta.label}
                      </span>
                    )}
                    {delivery.assignment_notification.delivery_state && (
                      <span className="font-mono text-mono-sm text-text-secondary">
                        {delivery.assignment_notification.delivery_state}
                        {delivery.assignment_notification.smtp_code ? ` (${delivery.assignment_notification.smtp_code})` : ''}
                      </span>
                    )}
                    {typeof delivery.assignment_notification.attempt_count === 'number' &&
                      delivery.assignment_notification.attempt_count > 0 && (
                        <span className="font-mono text-mono-sm text-text-secondary">
                          · Attempts: {delivery.assignment_notification.attempt_count}
                        </span>
                      )}
                    {delivery.assignment_notification.sent_at && (
                      <span className="text-text-secondary">
                        ({formatDateTimeIST(delivery.assignment_notification.sent_at)})
                      </span>
                    )}
                  </div>
                  {(delivery.assignment_notification.provider_queue_id ||
                    delivery.assignment_notification.provider_message_id ||
                    delivery.assignment_notification.smtp_response) && (
                    <div className="font-mono text-[11px] text-text-secondary mt-0.5 break-all">
                      {delivery.assignment_notification.smtp_response || ''}
                      {(delivery.assignment_notification.provider_queue_id ||
                        delivery.assignment_notification.provider_message_id) &&
                        ` · ID: ${
                          delivery.assignment_notification.provider_queue_id ||
                          delivery.assignment_notification.provider_message_id
                        }`}
                    </div>
                  )}
                  {delivery.assignment_notification.status === 'sent' && (
                    <div className="text-[11px] text-text-secondary mt-0.5">
                      SMTP relay accepted only (inbox placement requires recipient mailbox confirmation).
                    </div>
                  )}
                  {delivery.assignment_notification.error_message && (
                    <div className="text-risk-critical-text mt-0.5">{delivery.assignment_notification.error_message}</div>
                  )}
                </div>
                {canManageDeliveryEmail && delivery.assignment_notification.status !== 'sent' && (
                  <button
                    type="button"
                    disabled={retryAssignmentEmailMutation.isPending}
                    onClick={() => retryAssignmentEmailMutation.mutate()}
                    className="px-gutter-sm py-0.5 rounded-xs border border-border bg-surface hover:bg-surface-hover text-label-sm font-label"
                  >
                    {retryAssignmentEmailMutation.isPending ? 'Retrying...' : 'Retry Assignment Email'}
                  </button>
                )}
              </div>
            )}

            {delivery?.error_message && (
              <p className="text-body-sm text-risk-critical-text bg-risk-critical-bg border border-border rounded-xs px-gutter-md py-gutter-xs">
                {delivery.error_message}
              </p>
            )}
          </section>

          <article className="bg-surface border border-border rounded p-section flex flex-col gap-gutter-xl max-w-4xl">
          <header className="border-b border-border pb-gutter-lg flex flex-wrap items-start justify-between gap-gutter-md">
            <div>
              <span className="font-label text-label-sm text-text-secondary uppercase">
                Return Shield AI · Case Dossier
              </span>
              <h2 className="font-headline text-headline-md text-text-primary mt-gutter-xs">
                Claim {report.claim.claim_id} — Investigation Summary
              </h2>
            </div>
            <div className="text-right font-mono text-mono-sm text-text-secondary">
              <div>Report ID: {report.report_id}</div>
              <div>Generated: {formatDateTimeIST(report.generated_at)}</div>
              <div>Audit Trail Entries: {report.audit_trail.length}</div>
            </div>
          </header>

          <section className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg text-body-sm">
            <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border">
              <div className="text-label-sm font-label text-text-secondary uppercase mb-gutter-xs">Customer &amp; Order</div>
              <div className="font-medium text-text-primary">
                {report.customer?.full_name} ({report.claim.customer_id})
              </div>
              <div className="text-text-secondary font-mono">
                {report.claim.order_id} · {formatINR(report.claim.refund_amount_inr)}
              </div>
            </div>

            <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border">
              <div className="text-label-sm font-label text-text-secondary uppercase mb-gutter-xs">Composite Risk Score</div>
              <div className="mt-1">
                <RiskBadge
                  category={report.risk_assessment?.risk_category || report.claim.risk_category}
                  score={report.risk_assessment?.composite_score ?? report.claim.risk_score}
                />
              </div>
              <div className="text-text-secondary mt-1">
                Confidence: {report.risk_assessment?.confidence ?? 'N/A'} · Completeness:{' '}
                {report.risk_assessment?.data_completeness ?? 'N/A'}%
              </div>
            </div>

            <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border">
              <div className="text-label-sm font-label text-text-secondary uppercase mb-gutter-xs">Analyst Decision</div>
              <div className="font-medium text-text-primary">
                {report.analyst_decisions[0]?.decision || report.claim.status}
              </div>
              <div className="text-text-secondary">
                {report.analyst_decisions[0]
                  ? `By ${report.analyst_decisions[0].analyst_name}`
                  : 'Pending final analyst decision'}
              </div>
            </div>
          </section>

          <section className="flex flex-col gap-gutter-sm">
            <h3 className="font-title text-title-md text-text-primary">Executive Investigation Summary</h3>
            <p className="text-body-md text-text-primary">
              {report.investigation?.summary || 'No investigation executed yet for this claim.'}
            </p>
          </section>

          <section className="flex flex-col gap-gutter-sm">
            <h3 className="font-title text-title-md text-text-primary">Seven Specialist Agent Outputs</h3>
            <div className="divide-y divide-border border border-border rounded-sm">
              {report.agent_executions.map((ex) => (
                <div key={ex.execution_id} className="p-gutter-md text-body-sm flex flex-col gap-1">
                  <div className="flex justify-between font-medium text-text-primary">
                    <span>{ex.agent_code} · {ex.agent_name}</span>
                    <span className="font-mono text-mono-sm text-text-secondary">
                      {ex.status} · {ex.execution_time_ms}ms
                    </span>
                  </div>
                  <p className="text-text-secondary">{String((ex.outputs as Record<string, unknown>)?.summary || '')}</p>
                </div>
              ))}
            </div>
          </section>

          {report.evidence && report.evidence.length > 0 && (
            <section className="flex flex-col gap-gutter-sm">
              <h3 className="font-title text-title-md text-text-primary">
                Attached Evidence Inventory ({report.evidence.length})
              </h3>
              <div className="divide-y divide-border border border-border rounded-sm text-body-sm">
                {report.evidence.map((ev) => {
                  const src =
                    ev.evidence_category === 'customer_submitted_evidence' ||
                    ev.evidence_source === 'customer_submitted_bulk_import'
                      ? 'Customer-Submitted Evidence'
                      : ev.uploaded_by_role === 'Delivery Agent' ||
                          ev.evidence_category === 'delivery_inspection_evidence'
                        ? 'Delivery Agent Inspection Evidence'
                        : 'Analyst Evidence Upload'
                  return (
                    <div key={ev.evidence_id} className="p-gutter-sm flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-mono text-text-primary">{ev.evidence_id}</span> ·{' '}
                        <span className="font-medium text-primary">{src}</span> ·{' '}
                        <span className="font-mono text-text-secondary">{ev.original_filename || ev.filename}</span>
                      </div>
                      <span className="font-mono text-[11px] text-text-secondary">
                        SHA-256: {ev.sha256.slice(0, 16)}...
                      </span>
                    </div>
                  )
                })}
              </div>
            </section>
          )}

          <section className="flex flex-col gap-gutter-sm border-t border-border pt-gutter-lg">
            <h3 className="font-title text-title-md text-text-primary">Audit References</h3>
            {report.audit_trail.length === 0 ? (
              <p className="text-body-sm text-text-secondary">No claim-specific audit records yet.</p>
            ) : (
              <ul className="text-body-sm text-text-secondary space-y-1 font-mono">
                {report.audit_trail.map((a) => (
                  <li key={a.sequence}>
                    #{a.sequence} · {a.event_type} · {a.actor_email} · {a.digest_short}
                  </li>
                ))}
              </ul>
            )}
            <p className="text-body-sm text-text-secondary italic mt-gutter-sm">{report.disclaimer}</p>
          </section>
        </article>
        </>
      )}
    </>
  )
}
