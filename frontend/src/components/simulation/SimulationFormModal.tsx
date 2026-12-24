import { useEffect, useState } from 'react'
import { CheckCircle2, X } from 'lucide-react'
import { ErrorBanner } from '@/components/RiskBadge'
import { formatINR } from '@/utils/format'
import type { SavedSimulation, SimulationScenarioItem } from '@/types/api'

export interface SimulationFormValues {
  name: string
  description: string
  scenario_type: string
  customer_name: string
  product_sku: string
  refund_amount_inr: string
  include_evidence: boolean
  claims_90d_override: string
  flagged_links_override: string
  custom_notes: string
}

interface SimulationFormModalProps {
  open: boolean
  mode: 'create' | 'edit'
  scenarios: SimulationScenarioItem[]
  products: Array<{ sku: string; name: string; price_inr: number; category: string }>
  initialSimulation?: SavedSimulation | null
  isSubmitting: boolean
  apiError: string | null
  onClose: () => void
  onSubmit: (payload: {
    name: string
    description: string
    scenario_type: string
    customer_name: string
    product_sku: string | null
    refund_amount_inr: number | null
    include_evidence: boolean
    claims_90d_override: number | null
    flagged_links_override: number | null
    custom_notes: string | null
  }) => void
}

export function SimulationFormModal({
  open,
  mode,
  scenarios,
  products,
  initialSimulation,
  isSubmitting,
  apiError,
  onClose,
  onSubmit,
}: SimulationFormModalProps) {
  const defaultScenario = scenarios[0]
  const [step, setStep] = useState<'form' | 'review'>('form')
  const [validationError, setValidationError] = useState<string | null>(null)
  const [values, setValues] = useState<SimulationFormValues>({
    name: '',
    description: '',
    scenario_type: defaultScenario?.scenario_type || 'product_swapping_indicators',
    customer_name: 'Synthetic Test Subject',
    product_sku: '',
    refund_amount_inr: '',
    include_evidence: true,
    claims_90d_override: '',
    flagged_links_override: '',
    custom_notes: '',
  })

  useEffect(() => {
    if (!open) return
    setStep('form')
    setValidationError(null)
    if (mode === 'edit' && initialSimulation) {
      const cfg = initialSimulation.configuration
      setValues({
        name: initialSimulation.name,
        description: initialSimulation.description,
        scenario_type: initialSimulation.scenario_type,
        customer_name: cfg.customer_name || 'Synthetic Test Subject',
        product_sku: cfg.product_sku || '',
        refund_amount_inr: cfg.refund_amount_inr ? String(cfg.refund_amount_inr) : '',
        include_evidence: Boolean(cfg.include_evidence),
        claims_90d_override: String(cfg.claims_90d ?? ''),
        flagged_links_override: String(cfg.flagged_links ?? ''),
        custom_notes: cfg.custom_notes || '',
      })
    } else {
      const first = scenarios[0]
      setValues({
        name: '',
        description: '',
        scenario_type: first?.scenario_type || 'product_swapping_indicators',
        customer_name: 'Synthetic Test Subject',
        product_sku: first?.default_sku || '',
        refund_amount_inr: first?.default_amount_inr ? String(first.default_amount_inr) : '',
        include_evidence: first?.default_include_evidence ?? true,
        claims_90d_override: first?.default_claims_90d !== undefined ? String(first.default_claims_90d) : '',
        flagged_links_override: first?.default_flagged_links !== undefined ? String(first.default_flagged_links) : '',
        custom_notes: '',
      })
    }
  }, [open, mode, initialSimulation, scenarios])

  if (!open) return null

  const activeScenario = scenarios.find((s) => s.scenario_type === values.scenario_type)

  const handleScenarioChange = (scenarioType: string) => {
    const preset = scenarios.find((s) => s.scenario_type === scenarioType)
    setValues((prev) => ({
      ...prev,
      scenario_type: scenarioType,
      product_sku: preset?.default_sku || prev.product_sku,
      refund_amount_inr: preset?.default_amount_inr ? String(preset.default_amount_inr) : prev.refund_amount_inr,
      include_evidence: preset?.default_include_evidence ?? true,
      claims_90d_override: preset?.default_claims_90d !== undefined ? String(preset.default_claims_90d) : '',
      flagged_links_override: preset?.default_flagged_links !== undefined ? String(preset.default_flagged_links) : '',
    }))
  }

  const validateAndBuild = () => {
    const cleanName = values.name.trim()
    const cleanDesc = values.description.trim()
    const cleanCust = values.customer_name.trim()
    if (cleanName.length < 3) {
      return { error: 'Simulation name must be at least 3 characters.' }
    }
    if (cleanDesc.length < 4) {
      return { error: 'Description / objective must be at least 4 characters.' }
    }
    if (cleanCust.length < 2) {
      return { error: 'Synthetic customer name must be at least 2 characters.' }
    }
    let parsedAmt: number | null = null
    if (values.refund_amount_inr.trim()) {
      parsedAmt = Number(values.refund_amount_inr)
      if (!Number.isFinite(parsedAmt) || parsedAmt <= 0 || parsedAmt > 10_000_000) {
        return { error: 'Refund amount must be between ₹1 and ₹1,00,00,000.' }
      }
    }
    let parsedClaims90d: number | null = null
    if (values.claims_90d_override.trim() !== '') {
      parsedClaims90d = Number(values.claims_90d_override)
      if (!Number.isInteger(parsedClaims90d) || parsedClaims90d < 0 || parsedClaims90d > 100) {
        return { error: '90-day claims override must be an integer between 0 and 100.' }
      }
    }
    let parsedLinks: number | null = null
    if (values.flagged_links_override.trim() !== '') {
      parsedLinks = Number(values.flagged_links_override)
      if (!Number.isInteger(parsedLinks) || parsedLinks < 0 || parsedLinks > 50) {
        return { error: 'Flagged graph links override must be an integer between 0 and 50.' }
      }
    }
    return {
      payload: {
        name: cleanName,
        description: cleanDesc,
        scenario_type: values.scenario_type,
        customer_name: cleanCust,
        product_sku: values.product_sku.trim() || null,
        refund_amount_inr: parsedAmt,
        include_evidence: values.include_evidence,
        claims_90d_override: parsedClaims90d,
        flagged_links_override: parsedLinks,
        custom_notes: values.custom_notes.trim() || null,
      },
    }
  }

  const handleReviewClick = () => {
    const res = validateAndBuild()
    if (res.error) {
      setValidationError(res.error)
      return
    }
    setValidationError(null)
    setStep('review')
  }

  const handleFinalSubmit = () => {
    const res = validateAndBuild()
    if (res.error || !res.payload) {
      setValidationError(res.error || 'Invalid configuration.')
      return
    }
    setValidationError(null)
    onSubmit(res.payload)
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-gutter-md"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sim-modal-title"
    >
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto bg-surface border border-border rounded shadow-xl p-gutter-lg flex flex-col gap-gutter-md">
        <header className="flex items-start justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
          <div>
            <h2 id="sim-modal-title" className="font-title text-title-md text-text-primary">
              {mode === 'create' ? 'Create Saved Simulation' : 'Edit Simulation Configuration'}
            </h2>
            <p className="text-body-sm text-text-secondary">
              {mode === 'create'
                ? 'Configure and save an isolated synthetic scenario without running it yet.'
                : 'Update supported scenario parameters while preserving previous execution history.'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close simulation modal"
            className="p-gutter-xs rounded-sm text-text-secondary hover:text-text-primary hover:bg-surface-secondary"
          >
            <X className="w-4 h-4" />
          </button>
        </header>

        {(validationError || apiError) && <ErrorBanner message={validationError || apiError || ''} />}

        {step === 'form' ? (
          <div className="flex flex-col gap-gutter-md">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
              <label className="flex flex-col gap-gutter-xs md:col-span-2">
                <span className="text-label-md font-label text-text-primary">Simulation Name *</span>
                <input
                  type="text"
                  value={values.name}
                  onChange={(e) => setValues({ ...values, name: e.target.value })}
                  placeholder="e.g., High-Value Camera Empty-Box Stress Test"
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                />
              </label>

              <label className="flex flex-col gap-gutter-xs md:col-span-2">
                <span className="text-label-md font-label text-text-primary">Description / Objective *</span>
                <textarea
                  rows={2}
                  value={values.description}
                  onChange={(e) => setValues({ ...values, description: e.target.value })}
                  placeholder="State what fraud hypothesis or policy threshold this simulation evaluates..."
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                />
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label text-text-primary">Scenario Type *</span>
                <select
                  value={values.scenario_type}
                  onChange={(e) => handleScenarioChange(e.target.value)}
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                >
                  {scenarios.map((sc) => (
                    <option key={sc.scenario_type} value={sc.scenario_type}>
                      {sc.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label text-text-primary">Catalog Product SKU</span>
                <select
                  value={values.product_sku}
                  onChange={(e) => setValues({ ...values, product_sku: e.target.value })}
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                >
                  <option value="">Default scenario category profile</option>
                  {products.map((p) => (
                    <option key={p.sku} value={p.sku}>
                      {p.sku} · {p.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label text-text-primary">Synthetic Customer Name *</span>
                <input
                  type="text"
                  value={values.customer_name}
                  onChange={(e) => setValues({ ...values, customer_name: e.target.value })}
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                />
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label text-text-primary">Refund Amount (INR)</span>
                <input
                  type="number"
                  min={1}
                  step="1"
                  value={values.refund_amount_inr}
                  onChange={(e) => setValues({ ...values, refund_amount_inr: e.target.value })}
                  placeholder={activeScenario ? String(activeScenario.default_amount_inr) : '4999'}
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                />
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label text-text-primary">90-Day Return Velocity Count (Policy Input)</span>
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={values.claims_90d_override}
                  onChange={(e) => setValues({ ...values, claims_90d_override: e.target.value })}
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                />
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label text-text-primary">Flagged Account Graph Links (Policy Input)</span>
                <input
                  type="number"
                  min={0}
                  max={50}
                  value={values.flagged_links_override}
                  onChange={(e) => setValues({ ...values, flagged_links_override: e.target.value })}
                  className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
                />
              </label>
            </div>

            <label className="inline-flex items-center gap-gutter-sm text-body-sm text-text-primary cursor-pointer p-gutter-sm rounded-sm bg-surface-secondary border border-border">
              <input
                type="checkbox"
                checked={values.include_evidence}
                onChange={(e) => setValues({ ...values, include_evidence: e.target.checked })}
                className="rounded-xs border-border text-primary focus:ring-primary"
              />
              <span>
                Include synthetic visual evidence pass (uncheck to simulate missing photo evidence scored neutrally at 0)
              </span>
            </label>

            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">Custom Return Narrative / Notes (Optional)</span>
              <textarea
                rows={2}
                value={values.custom_notes}
                onChange={(e) => setValues({ ...values, custom_notes: e.target.value })}
                placeholder={activeScenario?.description || 'Optional return reason narrative override...'}
                className="rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-md"
              />
            </label>

            <footer className="flex flex-wrap justify-end gap-gutter-sm border-t border-border pt-gutter-md">
              <button
                type="button"
                onClick={onClose}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border text-text-primary hover:bg-surface-secondary text-label-md font-label"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleReviewClick}
                className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover text-label-md font-label"
              >
                Review Configuration
              </button>
            </footer>
          </div>
        ) : (
          <div className="flex flex-col gap-gutter-md">
            <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border flex flex-col gap-gutter-sm text-body-sm">
              <div className="flex items-center gap-gutter-xs text-text-primary font-label">
                <CheckCircle2 className="w-4 h-4 text-primary" />
                <span>Configuration Review</span>
              </div>
              <dl className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
                <div>
                  <dt className="text-text-secondary">Simulation Name</dt>
                  <dd className="text-text-primary font-medium">{values.name.trim()}</dd>
                </div>
                <div>
                  <dt className="text-text-secondary">Scenario Type</dt>
                  <dd className="text-text-primary font-medium">{activeScenario?.label || values.scenario_type}</dd>
                </div>
                <div>
                  <dt className="text-text-secondary">Synthetic Customer</dt>
                  <dd className="text-text-primary">{values.customer_name.trim()}</dd>
                </div>
                <div>
                  <dt className="text-text-secondary">Refund Amount</dt>
                  <dd className="text-text-primary font-mono">
                    {values.refund_amount_inr ? formatINR(Number(values.refund_amount_inr)) : formatINR(activeScenario?.default_amount_inr || 0)}
                  </dd>
                </div>
                <div>
                  <dt className="text-text-secondary">Visual Evidence (AG-03)</dt>
                  <dd className="text-text-primary">{values.include_evidence ? 'Included' : 'Omitted (Not Executed)'}</dd>
                </div>
                <div>
                  <dt className="text-text-secondary">Policy Inputs</dt>
                  <dd className="text-text-primary font-mono">
                    90d claims: {values.claims_90d_override || activeScenario?.default_claims_90d || 0} · Links: {values.flagged_links_override || activeScenario?.default_flagged_links || 0}
                  </dd>
                </div>
              </dl>
              <p className="text-text-secondary text-caption">
                Runs strictly inside isolated simulation collections (<span className="font-mono">is_synthetic=true</span>). Real production claims, customers, orders, refunds, and emails remain completely untouched.
              </p>
            </div>

            <footer className="flex flex-wrap justify-end gap-gutter-sm border-t border-border pt-gutter-md">
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => setStep('form')}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border text-text-primary hover:bg-surface-secondary text-label-md font-label"
              >
                Back to Edit
              </button>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={handleFinalSubmit}
                data-testid="confirm-save-simulation-btn"
                className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover text-label-md font-label disabled:opacity-60"
              >
                {isSubmitting ? 'Saving...' : mode === 'create' ? 'Save Simulation' : 'Save Changes'}
              </button>
            </footer>
          </div>
        )}
      </div>
    </div>
  )
}
