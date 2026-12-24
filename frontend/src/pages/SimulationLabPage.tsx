import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { FlaskConical, Play } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { formatINR } from '@/utils/format'
import type { RiskAssessment } from '@/types/api'

interface ScenarioItem {
  scenario_type: string
  label: string
  reason_category: string
  default_amount_inr: number
  description: string
}

interface SimulationResult {
  simulation_id: string
  scenario_type: string
  scenario_label: string
  is_synthetic: boolean
  persisted_claim_id: string | null
  assessment: RiskAssessment
  policy_evaluation: {
    policy_version: string
    recommended_action: string
    triggered_rules: Array<{ rule_code: string; message: string }>
  }
  summary: string
}

export function SimulationLabPage() {
  const { user } = useAuth()
  const isAnalyst = user?.role === 'Fraud Analyst' || user?.role === 'Senior Fraud Analyst'
  const [selectedScenario, setSelectedScenario] = useState('product_swapping_indicators')
  const [customerName, setCustomerName] = useState('Synthetic Test Subject')
  const [persistClaim, setPersistClaim] = useState(false)
  const [comparisons, setComparisons] = useState<SimulationResult[]>([])

  const { data: scenariosData, isLoading } = useQuery({
    queryKey: ['sim-scenarios'],
    queryFn: () => apiFetch<{ scenarios: ScenarioItem[] }>('/simulation/scenarios'),
  })

  const runSimMutation = useMutation({
    mutationFn: () =>
      apiFetch<SimulationResult>('/simulation/run', {
        method: 'POST',
        body: JSON.stringify({
          scenario_type: selectedScenario,
          customer_name: customerName,
          persist_claim: persistClaim,
        }),
      }),
    onSuccess: (res) => {
      setComparisons((prev) => [res, ...prev.slice(0, 4)])
    },
  })

  if (isLoading) return <LoadingPanel label="Loading synthetic scenarios..." />

  const latest = comparisons[0]

  return (
    <>
      <div>
        <h1 className="font-headline text-headline-lg text-text-primary">Fraud Simulation Lab</h1>
        <p className="font-body text-body-md text-text-secondary">
          Generate synthetic return-fraud scenarios, inspect risk-engine outputs, and compare outcomes. All generated records are explicitly marked <span className="font-mono">is_synthetic=true</span>.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
        <section className="lg:col-span-5 bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">1. Configure Synthetic Scenario</h2>

          <div className="flex flex-col gap-gutter-sm">
            {(scenariosData?.scenarios || []).map((sc) => (
              <label
                key={sc.scenario_type}
                className={`p-gutter-sm rounded-sm border cursor-pointer flex items-start gap-gutter-sm ${
                  selectedScenario === sc.scenario_type
                    ? 'border-primary bg-primary-container/30'
                    : 'border-border bg-surface hover:bg-surface-secondary'
                }`}
              >
                <input
                  type="radio"
                  name="scenario"
                  checked={selectedScenario === sc.scenario_type}
                  onChange={() => setSelectedScenario(sc.scenario_type)}
                  className="mt-1 text-primary focus:ring-primary"
                />
                <div className="text-body-sm">
                  <div className="font-medium text-text-primary">
                    {sc.label} · <span className="font-mono">{formatINR(sc.default_amount_inr)}</span>
                  </div>
                  <div className="text-text-secondary">{sc.description}</div>
                </div>
              </label>
            ))}
          </div>

          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Synthetic Customer Name</span>
            <input
              type="text"
              value={customerName}
              onChange={(e) => setCustomerName(e.target.value)}
              className="rounded-sm border-border text-body-md"
            />
          </label>

          {isAnalyst && (
            <label className="inline-flex items-center gap-gutter-sm text-body-sm text-text-primary cursor-pointer">
              <input
                type="checkbox"
                checked={persistClaim}
                onChange={(e) => setPersistClaim(e.target.checked)}
                className="rounded-xs border-border text-primary focus:ring-primary"
              />
              <span>Persist generated synthetic claim into MongoDB &amp; run all 7 agents</span>
            </label>
          )}

          <button
            type="button"
            disabled={runSimMutation.isPending}
            onClick={() => runSimMutation.mutate()}
            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-lg font-label hover:bg-primary-hover disabled:opacity-60"
          >
            <Play className="w-4 h-4" />
            <span>{runSimMutation.isPending ? 'Running Simulation...' : 'Run Simulation'}</span>
          </button>

          {runSimMutation.error && (
            <ErrorBanner message={runSimMutation.error instanceof Error ? runSimMutation.error.message : 'Simulation error'} />
          )}
        </section>

        <section className="lg:col-span-7 bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-lg">
          {!latest ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center py-section text-text-secondary gap-gutter-sm">
              <FlaskConical className="w-8 h-8 text-text-secondary" />
              <p className="text-body-md">Select a scenario on the left and click <strong>Run Simulation</strong> to evaluate risk factors.</p>
            </div>
          ) : (
            <>
              <header className="flex flex-wrap items-center justify-between border-b border-border pb-gutter-sm gap-gutter-sm">
                <div>
                  <h2 className="font-title text-title-md text-text-primary">
                    2. Simulation Results (<span className="font-mono">{latest.simulation_id}</span>)
                  </h2>
                  <p className="text-body-sm text-text-secondary">
                    Scenario: {latest.scenario_label} · <span className="font-mono">is_synthetic: true</span>
                  </p>
                </div>
                <RiskBadge category={latest.assessment.risk_category} score={latest.assessment.composite_score} />
              </header>

              <p className="text-body-md text-text-primary p-gutter-md rounded-sm bg-surface-secondary border border-border">
                {latest.summary}
              </p>

              {latest.persisted_claim_id && (
                <div className="p-gutter-sm rounded-sm bg-risk-low-bg border border-border text-risk-low-text text-body-sm flex items-center justify-between">
                  <span>
                    Persisted synthetic claim <strong className="font-mono">{latest.persisted_claim_id}</strong> to MongoDB.
                  </span>
                  <Link to={`/workstation/${latest.persisted_claim_id}`} className="font-label underline">
                    Open in Workstation
                  </Link>
                </div>
              )}

              <div className="flex flex-col gap-gutter-sm text-body-sm">
                <h3 className="text-label-md font-label text-text-primary">Factor Contributions</h3>
                {latest.assessment.factors.map((f) => (
                  <div key={f.factor_key} className="p-gutter-sm border border-border rounded-sm flex justify-between gap-gutter-md">
                    <div>
                      <div className="font-medium text-text-primary">{f.factor_name} ({f.weight_percent}%)</div>
                      <div className="text-text-secondary">{f.evidence_summary}</div>
                    </div>
                    <span className="font-mono text-text-primary shrink-0">
                      {f.is_missing ? 'Missing (0)' : `${f.weighted_contribution} / ${f.weight_percent}`}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}

          {comparisons.length > 1 && (
            <div className="border-t border-border pt-gutter-md">
              <h3 className="text-label-md font-label text-text-primary mb-gutter-sm">Recent Scenario Comparison</h3>
              <div className="divide-y divide-border text-body-sm">
                {comparisons.map((c) => (
                  <div key={c.simulation_id} className="py-gutter-xs flex items-center justify-between">
                    <span>{c.scenario_label} (<span className="font-mono">{c.simulation_id}</span>)</span>
                    <RiskBadge category={c.assessment.risk_category} score={c.assessment.composite_score} />
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      </div>
    </>
  )
}
