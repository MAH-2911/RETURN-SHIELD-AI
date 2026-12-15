import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Download, Printer } from 'lucide-react'
import { apiDownloadBlob, apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge } from '@/components/RiskBadge'
import { formatDateTimeIST, formatINR } from '@/utils/format'
import type { AgentExecution, ReturnClaim, RiskAssessment } from '@/types/api'

interface ReportResponse {
  report_id: string
  generated_at: string
  claim: ReturnClaim
  customer: { customer_id: string; full_name: string; city: string; pin_code: string } | null
  order: { order_id: string; order_value_inr: number; payment_method: string } | null
  investigation: { investigation_id: string; summary: string; findings: Array<{ classification: string; description: string; source_ref: string }> } | null
  risk_assessment: RiskAssessment | null
  agent_executions: AgentExecution[]
  analyst_decisions: Array<{ decision: string; analyst_name: string; notes: string; decided_at: string }>
  audit_trail: Array<{ sequence: number; event_type: string; actor_email: string; digest_short: string; timestamp_iso: string }>
  disclaimer: string
}

export function ReportsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedClaim = searchParams.get('claim') || 'CLM-2085'
  const [downloading, setDownloading] = useState(false)

  const { data: claimsData } = useQuery({
    queryKey: ['claims-report-select'],
    queryFn: () => apiFetch<{ items: ReturnClaim[] }>('/claims?page_size=50'),
  })

  const { data: report, isLoading, error } = useQuery({
    queryKey: ['report', selectedClaim],
    queryFn: () => apiFetch<ReportResponse>(`/reports/${selectedClaim}`),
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
    } finally {
      setDownloading(false)
    }
  }

  return (
    <>
      <div className="no-print flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">
            Investigation Case Report {report ? `· ${report.report_id}` : ''}
          </h1>
          <p className="font-body text-body-md text-text-secondary">
            Print-structured dossier compiling claim facts, all 7 specialist agent findings, analyst determinations, and audit hashes.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-sm">
          <select
            aria-label="Select case report"
            value={selectedClaim}
            onChange={(e) => setSearchParams({ claim: e.target.value })}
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
            disabled={downloading || !report}
            onClick={handleDownloadPdf}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-60"
          >
            <Download className="w-4 h-4" />
            <span>{downloading ? 'Exporting PDF...' : 'Export PDF'}</span>
          </button>
        </div>
      </div>

      {isLoading ? (
        <LoadingPanel label="Generating investigation dossier..." />
      ) : error || !report ? (
        <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load report'} />
      ) : (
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
      )}
    </>
  )
}
