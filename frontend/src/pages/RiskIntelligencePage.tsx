import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ShieldAlert } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge } from '@/components/RiskBadge'
import { formatDateTimeIST } from '@/utils/format'
import type { RiskAssessment } from '@/types/api'

interface RiskIntelResponse {
  featured_assessment: RiskAssessment | null
  risk_history: RiskAssessment[]
  model_metadata: {
    version: string
    model_type: string
    dataset_version: string
    synthetic_benchmark: {
      note: string
      precision_pct: number
      recall_pct: number
      f1_pct: number
      tp: number
      fn: number
      fp: number
      tn: number
    }
  } | null
  confirmed_post_review_labels: number
  calibrated_probability_available: boolean
  calibrated_probability_disclaimer: string
}

export function RiskIntelligencePage() {
  const [selectedClaim, setSelectedClaim] = useState('')

  const { data, isLoading, error } = useQuery({
    queryKey: ['risk-intelligence', selectedClaim],
    queryFn: () =>
      apiFetch<RiskIntelResponse>(
        selectedClaim ? `/analytics/risk-intelligence?claim_id=${selectedClaim}` : '/analytics/risk-intelligence'
      ),
    refetchInterval: 15000,
  })

  if (isLoading) return <LoadingPanel label="Loading risk intelligence breakdown..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load risk intelligence'} />
  }

  const feat = data.featured_assessment
  const bench = data.model_metadata?.synthetic_benchmark

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Risk Intelligence</h1>
          <p className="font-body text-body-md text-text-secondary">
            Explainable 5-factor weighted scoring, confidence &amp; completeness separation, and safeguard enforcement.
          </p>
        </div>
        <select
          aria-label="Inspect claim assessment"
          value={selectedClaim || feat?.claim_id || ''}
          onChange={(e) => setSelectedClaim(e.target.value)}
          className="rounded-sm border-border bg-surface text-body-md py-gutter-xs px-gutter-md font-mono"
        >
          {data.risk_history.map((h) => (
            <option key={h.assessment_id} value={h.claim_id}>
              {h.claim_id} · {h.composite_score}/100 ({h.risk_category})
            </option>
          ))}
        </select>
      </div>

      {/* Calibrated Probability Safeguard */}
      <div className="p-gutter-md rounded bg-surface border border-border flex items-start gap-gutter-md">
        <ShieldAlert className="w-4 h-4 text-primary shrink-0 mt-0.5" />
        <div className="text-body-sm text-text-primary">
          <strong>Scoring Methodology Notice:</strong> {data.calibrated_probability_disclaimer} Confirmed post-review labels collected: <strong>{data.confirmed_post_review_labels}</strong>.
        </div>
      </div>

      {feat && (
        <section className="bg-surface border border-border rounded overflow-hidden">
          <header className="px-gutter-lg py-gutter-md border-b border-border flex flex-wrap items-center justify-between gap-gutter-md">
            <div>
              <h2 className="font-title text-title-md text-text-primary">
                Factor Contributions · <span className="font-mono">{feat.claim_id}</span>
              </h2>
              <p className="font-body text-body-sm text-text-secondary">{feat.critical_rule_applied}</p>
            </div>
            <div className="flex items-center gap-gutter-md">
              <RiskBadge category={feat.risk_category} score={feat.composite_score} />
              <span className="font-mono text-mono-sm text-text-secondary">
                Confidence: {feat.confidence} · Completeness: {feat.data_completeness}%
              </span>
            </div>
          </header>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-secondary border-b border-border">
                <tr>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Risk Factor</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Weight</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Raw Score</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Contribution</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Evidence &amp; Refs</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-body-sm">
                {feat.factors.map((f) => (
                  <tr key={f.factor_key}>
                    <td className="px-gutter-lg py-gutter-md font-medium text-text-primary">{f.factor_name}</td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">{f.weight_percent}%</td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">
                      {f.is_missing ? 'Missing (0)' : `${f.raw_factor_score} / 100`}
                    </td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right font-medium">
                      {f.weighted_contribution}
                    </td>
                    <td className="px-gutter-lg py-gutter-md text-text-secondary">
                      {f.evidence_refs.length > 0 && (
                        <span className="font-mono text-text-primary mr-2">{f.evidence_refs.join(', ')}</span>
                      )}
                      {f.evidence_summary}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {bench && (
        <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-lg">
          <header className="flex flex-wrap items-center justify-between gap-gutter-md border-b border-border pb-gutter-sm">
            <div>
              <h2 className="font-title text-title-md text-text-primary">Model Evaluation Metrics</h2>
              <p className="font-body text-body-sm text-text-secondary">{bench.note}</p>
            </div>
            <span className="px-gutter-sm py-gutter-xs rounded-xs bg-risk-medium-bg text-risk-medium-text text-label-sm font-label">
              SYNTHETIC BENCHMARK · NOT LIVE ACCURACY
            </span>
          </header>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
            <div className="lg:col-span-5 grid grid-cols-3 gap-gutter-md">
              <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border">
                <span className="text-label-sm font-label text-text-secondary uppercase">Precision (Synth)</span>
                <p className="font-headline text-headline-md text-text-primary tabular-nums mt-gutter-xs">{bench.precision_pct}%</p>
              </div>
              <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border">
                <span className="text-label-sm font-label text-text-secondary uppercase">Recall (Synth)</span>
                <p className="font-headline text-headline-md text-text-primary tabular-nums mt-gutter-xs">{bench.recall_pct}%</p>
              </div>
              <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border">
                <span className="text-label-sm font-label text-text-secondary uppercase">F1 Score (Synth)</span>
                <p className="font-headline text-headline-md text-text-primary tabular-nums mt-gutter-xs">{bench.f1_pct}%</p>
              </div>
            </div>

            <div className="lg:col-span-7 overflow-x-auto">
              <table className="w-full text-left border-collapse border border-border text-body-sm">
                <thead className="bg-surface-secondary border-b border-border">
                  <tr>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Synthetic Holdout</th>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Predicted Flagged (60+)</th>
                    <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Predicted Normal (&lt;60)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  <tr>
                    <td className="px-gutter-md py-gutter-sm font-medium text-text-primary">Actual Fraud (Synthetic)</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums text-right text-risk-low-text">TP: {bench.tp}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums text-right text-risk-high-text">FN: {bench.fn}</td>
                  </tr>
                  <tr>
                    <td className="px-gutter-md py-gutter-sm font-medium text-text-primary">Actual Legitimate (Synthetic)</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums text-right text-risk-medium-text">FP: {bench.fp}</td>
                    <td className="px-gutter-md py-gutter-sm font-mono tabular-nums text-right text-risk-low-text">TN: {bench.tn}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* Recent Risk Calculation History */}
      <section className="bg-surface border border-border rounded overflow-hidden">
        <header className="px-gutter-lg py-gutter-md border-b border-border">
          <h2 className="font-title text-title-md text-text-primary">Risk Score Calculation History</h2>
        </header>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-body-sm">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Assessment ID</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Claim</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Score</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Confidence</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Completeness</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Calculated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.risk_history.slice(0, 10).map((r) => (
                <tr key={r.assessment_id}>
                  <td className="px-gutter-lg py-gutter-sm font-mono">{r.assessment_id}</td>
                  <td className="px-gutter-lg py-gutter-sm font-mono text-primary">{r.claim_id}</td>
                  <td className="px-gutter-lg py-gutter-sm"><RiskBadge category={r.risk_category} score={r.composite_score} /></td>
                  <td className="px-gutter-lg py-gutter-sm font-mono tabular-nums text-right">{r.confidence}</td>
                  <td className="px-gutter-lg py-gutter-sm font-mono tabular-nums text-right">{r.data_completeness}%</td>
                  <td className="px-gutter-lg py-gutter-sm font-mono text-mono-sm text-text-secondary">{formatDateTimeIST(r.calculated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}
