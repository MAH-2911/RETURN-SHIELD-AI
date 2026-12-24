import { AlertCircle, CheckCircle2, Info, ShieldAlert, Sparkles } from 'lucide-react'
import { RiskBadge } from '@/components/RiskBadge'
import { formatDateTimeIST } from '@/utils/format'
import type { SimulationExplanationJustification } from '@/types/api'

interface Props {
  explanation: SimulationExplanationJustification
}

export function SimulationExplanationTab({ explanation }: Props) {
  const {
    executive_summary,
    risk_score_justification,
    agent_by_agent,
    evidence_and_indicators,
    policy_justification,
    alternative_outcomes,
    limitations_and_confidence,
    final_conclusion,
    generation_metadata,
  } = explanation

  const isGemini = generation_metadata.explanation_source === 'gemini'

  return (
    <div className="flex flex-col gap-gutter-lg" data-testid="simulation-explanation-justification">
      {/* Header & Source Badge */}
      <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-sm">
          <Sparkles className="w-4 h-4 text-primary" />
          <div>
            <h3 className="font-title text-title-sm text-text-primary">Simulation Explanation &amp; Justification</h3>
            <p className="text-caption text-text-secondary">
              Generated {formatDateTimeIST(generation_metadata.generated_at)} · Authoritative score &amp; policy rules locked
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-gutter-xs">
          <span
            data-testid="explanation-source-badge"
            className={`px-gutter-sm py-1 rounded-sm text-caption font-label border ${
              isGemini
                ? 'bg-primary-container/30 text-primary border-primary/40'
                : 'bg-surface text-text-secondary border-border'
            }`}
          >
            {isGemini
              ? `Gemini AI (${generation_metadata.llm_model})`
              : 'Deterministic Fallback Template'}
          </span>
        </div>
      </div>

      {/* 1. Executive Summary */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-xs">
          <h4 className="font-label text-label-lg text-text-primary">1. Executive Summary</h4>
          <RiskBadge
            category={executive_summary.risk_category}
            score={risk_score_justification.composite_score}
          />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-sm text-body-sm">
          <div>
            <span className="text-text-secondary block">Scenario Simulated</span>
            <span className="text-text-primary font-medium">{executive_summary.scenario_simulated}</span>
          </div>
          <div>
            <span className="text-text-secondary block">Final Result</span>
            <span className="text-text-primary font-medium">{executive_summary.final_result}</span>
          </div>
          <div className="md:col-span-2">
            <span className="text-text-secondary block">What Happened</span>
            <span className="text-text-primary">{executive_summary.what_happened}</span>
          </div>
          <div className="md:col-span-2 p-gutter-sm rounded-sm bg-surface-secondary border border-border">
            <p className="text-text-primary">{executive_summary.narrative}</p>
            <p className="text-text-secondary mt-gutter-xs">{executive_summary.what_it_means}</p>
          </div>
        </div>
      </section>

      {/* 2. Risk Score Justification */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <h4 className="font-label text-label-lg text-text-primary">2. Risk Score Justification</h4>
        <p className="text-body-sm text-text-primary">{risk_score_justification.narrative}</p>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-sm text-caption">
          <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border">
            <div className="font-label text-text-primary mb-1">Increased Risk</div>
            {risk_score_justification.increased_risk_factors.length > 0 ? (
              <ul className="list-disc pl-4 text-text-secondary space-y-0.5">
                {risk_score_justification.increased_risk_factors.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            ) : (
              <span className="text-text-secondary">None triggered above significant threshold.</span>
            )}
          </div>
          <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border">
            <div className="font-label text-text-primary mb-1">Kept Risk Low / Moderate</div>
            {risk_score_justification.low_or_neutral_factors.length > 0 ? (
              <ul className="list-disc pl-4 text-text-secondary space-y-0.5">
                {risk_score_justification.low_or_neutral_factors.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            ) : (
              <span className="text-text-secondary">All active factors elevated risk.</span>
            )}
          </div>
          <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border">
            <div className="font-label text-text-primary mb-1">Insufficient / Missing Data</div>
            {risk_score_justification.insufficient_data_factors.length > 0 ? (
              <ul className="list-disc pl-4 text-text-secondary space-y-0.5">
                {risk_score_justification.insufficient_data_factors.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            ) : (
              <span className="text-text-secondary">All 5 factor domains populated.</span>
            )}
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-body-sm">
            <thead>
              <tr className="border-b border-border text-text-secondary">
                <th className="py-1.5 pr-3">Factor</th>
                <th className="py-1.5 pr-3">Weight</th>
                <th className="py-1.5 pr-3">Raw Score</th>
                <th className="py-1.5 pr-3">Contribution</th>
                <th className="py-1.5">Influence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {risk_score_justification.factors.map((f) => (
                <tr key={f.factor_key}>
                  <td className="py-1.5 pr-3 text-text-primary font-medium">{f.factor_name}</td>
                  <td className="py-1.5 pr-3 font-mono text-text-secondary">{f.weight_percent}%</td>
                  <td className="py-1.5 pr-3 font-mono text-text-secondary">
                    {f.is_missing ? 'N/A' : `${f.raw_factor_score}/100`}
                  </td>
                  <td className="py-1.5 pr-3 font-mono text-text-primary">{f.weighted_contribution}</td>
                  <td className="py-1.5 text-caption">
                    {f.impact_direction === 'insufficient_data'
                      ? 'Missing (0 penalty)'
                      : f.impact_direction === 'increased_risk'
                      ? 'Increased Risk'
                      : f.impact_direction === 'kept_risk_low'
                      ? 'Low / Neutral'
                      : 'Moderate Signal'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 3. Agent-by-Agent Explanation */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <h4 className="font-label text-label-lg text-text-primary">3. Agent-by-Agent Explanation (AG-01 – AG-07)</h4>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-sm">
          {agent_by_agent.map((ag) => (
            <div key={ag.agent_code} className="p-gutter-sm rounded-sm border border-border bg-surface-secondary text-body-sm flex flex-col gap-1">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-text-primary">
                  <span className="font-mono text-primary mr-1">{ag.agent_code}</span>
                  {ag.agent_name}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-sm text-caption font-label ${
                    ag.status === 'not_executed'
                      ? 'bg-surface text-text-secondary border border-border'
                      : ag.risk_impact === 'increased_risk'
                      ? 'bg-risk-high-bg text-risk-high-text'
                      : 'bg-risk-low-bg text-risk-low-text'
                  }`}
                >
                  {ag.status === 'not_executed'
                    ? 'Not executed'
                    : ag.risk_impact === 'increased_risk'
                    ? 'Increased Risk'
                    : ag.risk_impact === 'kept_risk_low'
                    ? 'Low / Neutral'
                    : 'Synthesized'}
                </span>
              </div>
              <div className="text-caption text-text-secondary">{ag.investigated}</div>
              {ag.status === 'not_executed' ? (
                <div className="text-caption italic text-text-secondary">
                  Not executed — no findings fabricated.
                </div>
              ) : (
                <ul className="list-disc pl-4 text-caption text-text-primary space-y-0.5">
                  {ag.findings.map((f, i) => (
                    <li key={i}>{f}</li>
                  ))}
                </ul>
              )}
              <div className="text-caption text-text-secondary border-t border-border pt-1 mt-1">
                <strong>Why it matters:</strong> {ag.why_it_matters}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 4. Evidence & Indicators */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <h4 className="font-label text-label-lg text-text-primary">4. Evidence and Indicators Classification</h4>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-sm text-caption">
          {[
            ['Observed Facts', evidence_and_indicators.observed_facts],
            ['Derived Signals', evidence_and_indicators.derived_signals],
            ['Statistical Anomalies', evidence_and_indicators.statistical_anomalies],
            ['Graph-Based Relationships', evidence_and_indicators.graph_relationships],
            ['Model-Generated Interpretations', evidence_and_indicators.model_interpretations],
            ['Missing / Insufficient Evidence', evidence_and_indicators.missing_or_insufficient],
          ].map(([title, list]) => (
            <div key={String(title)} className="p-gutter-sm rounded-sm bg-surface-secondary border border-border">
              <div className="font-label text-text-primary mb-1">{title}</div>
              <ul className="list-disc pl-4 text-text-secondary space-y-0.5">
                {(list as string[]).map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      {/* 5. Policy Justification */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
          <h4 className="font-label text-label-lg text-text-primary">
            5. Policy Justification (<span className="font-mono">{policy_justification.policy_version}</span>)
          </h4>
          <span className="px-gutter-sm py-1 rounded-sm bg-primary-container/30 text-primary text-caption font-label">
            Recommendation: {policy_justification.recommended_action}
          </span>
        </div>
        <p className="text-body-sm text-text-secondary">{policy_justification.why_recommended}</p>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-caption">
            <thead>
              <tr className="border-b border-border text-text-secondary">
                <th className="py-1.5 pr-2">Rule</th>
                <th className="py-1.5 pr-2">Policy Condition</th>
                <th className="py-1.5 pr-2">Threshold</th>
                <th className="py-1.5 pr-2">Scenario Value</th>
                <th className="py-1.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {policy_justification.conditions_evaluated.map((cond) => (
                <tr key={cond.rule_code}>
                  <td className="py-1.5 pr-2 font-mono text-text-primary">{cond.rule_code}</td>
                  <td className="py-1.5 pr-2 text-text-primary">{cond.condition}</td>
                  <td className="py-1.5 pr-2 font-mono text-text-secondary">{cond.threshold_value}</td>
                  <td className="py-1.5 pr-2 text-text-primary">{cond.observed_value}</td>
                  <td className="py-1.5">
                    {cond.satisfied ? (
                      <span className="inline-flex items-center gap-1 text-risk-high-text font-label">
                        <AlertCircle className="w-3.5 h-3.5" /> Triggered
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-risk-low-text font-label">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Clear
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 6. Alternative Outcomes (Counterfactuals) */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <h4 className="font-label text-label-lg text-text-primary">6. Alternative Outcomes (Isolated Engine Counterfactuals)</h4>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-sm text-body-sm">
          {alternative_outcomes.map((cf) => (
            <div key={cf.counterfactual_key} className="p-gutter-sm rounded-sm bg-surface-secondary border border-border flex flex-col gap-1">
              <div className="font-medium text-text-primary">{cf.scenario_question}</div>
              <div className="font-mono text-caption text-text-primary">
                Score: {cf.resulting_score}/100 ({cf.score_delta >= 0 ? `+${cf.score_delta}` : cf.score_delta} pts) · {cf.resulting_risk_category}
              </div>
              <div className="text-caption text-text-secondary">
                Policy Action: {cf.resulting_recommended_action}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 7. Limitations & Confidence */}
      <section className="border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
        <h4 className="font-label text-label-lg text-text-primary">7. Limitations and Confidence</h4>
        <p className="text-body-sm text-text-primary">{limitations_and_confidence.uncertainty_statement}</p>
        <ul className="list-disc pl-5 text-caption text-text-secondary space-y-0.5">
          {limitations_and_confidence.limitations.map((lim, i) => (
            <li key={i}>{lim}</li>
          ))}
        </ul>
      </section>

      {/* 8. Final Conclusion */}
      <section className="border border-border rounded-sm p-gutter-md bg-primary-container/20 flex flex-col gap-gutter-xs">
        <div className="flex items-center gap-gutter-xs font-label text-label-lg text-text-primary">
          <ShieldAlert className="w-4 h-4 text-primary" />
          <span>8. Final Conclusion</span>
        </div>
        <p className="text-body-sm text-text-primary">{final_conclusion.conclusion}</p>
        <p className="text-caption text-text-secondary flex items-start gap-1.5 mt-1">
          <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span>{final_conclusion.experimental_disclaimer}</span>
        </p>
      </section>
    </div>
  )
}
