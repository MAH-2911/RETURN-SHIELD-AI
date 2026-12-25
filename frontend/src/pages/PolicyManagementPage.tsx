import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { formatDateDDMMMYYYY } from '@/utils/format'
import type { PolicyDoc } from '@/types/api'

export function PolicyManagementPage() {
  const queryClient = useQueryClient()
  const [highMin, setHighMin] = useState(60)
  const [critMin, setCritMin] = useState(80)
  const [highValInr, setHighValInr] = useState(10000)
  const [count90d, setCount90d] = useState(4)
  const [returnWindow, setReturnWindow] = useState(10)
  const [description, setDescription] = useState('Updated policy thresholds and escalation triggers')
  const [savedMsg, setSavedMsg] = useState<string | null>(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['policies'],
    queryFn: () => apiFetch<{ items: PolicyDoc[] }>('/policies'),
  })

  const activePolicy = data?.items.find((p) => p.is_active) || data?.items[0]

  useEffect(() => {
    if (activePolicy) {
      setHighMin(activePolicy.thresholds.high_risk_min)
      setCritMin(activePolicy.thresholds.critical_risk_min)
      setHighValInr(activePolicy.thresholds.high_value_claim_inr)
      setCount90d(activePolicy.thresholds.return_count_90d_trigger)
      setReturnWindow(activePolicy.thresholds.default_return_window_days)
    }
  }, [activePolicy])

  const publishMutation = useMutation({
    mutationFn: () =>
      apiFetch<PolicyDoc>('/policies', {
        method: 'POST',
        body: JSON.stringify({
          description,
          weights: activePolicy?.weights || {
            behavioral_anomalies: 25,
            graph_relationship_risk: 25,
            visual_evidence_mismatch: 25,
            return_frequency_velocity: 15,
            claim_order_inconsistency: 10,
          },
          thresholds: {
            medium_risk_min: 30,
            high_risk_min: Number(highMin),
            critical_risk_min: Number(critMin),
            high_value_claim_inr: Number(highValInr),
            return_count_90d_trigger: Number(count90d),
            return_ratio_trigger: 0.3,
            default_return_window_days: Number(returnWindow),
            min_orders_for_behavioral_baseline: 3,
          },
          category_rules: activePolicy?.category_rules || [],
        }),
      }),
    onSuccess: (created) => {
      setSavedMsg(`Published ${created.version} to MongoDB and recorded audit trail entry.`)
      queryClient.invalidateQueries({ queryKey: ['policies'] })
    },
  })

  if (isLoading) return <LoadingPanel label="Loading policy configurations from MongoDB..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load policies'} />
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Policy Management</h1>
          <p className="font-body text-body-md text-text-secondary">
            Configure return windows, high-value triggers, frequency thresholds, and supervisor escalation rules (stored in MongoDB).
          </p>
        </div>
        <button
          type="button"
          disabled={publishMutation.isPending}
          onClick={() => {
            setSavedMsg(null)
            publishMutation.mutate()
          }}
          className="px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-lg font-label hover:bg-primary-hover disabled:opacity-60"
        >
          {publishMutation.isPending ? 'Publishing...' : 'Publish Policy Revision'}
        </button>
      </div>

      {savedMsg && (
        <div className="p-gutter-sm rounded-sm bg-risk-low-bg border border-border text-risk-low-text text-body-sm">
          {savedMsg}
        </div>
      )}
      {publishMutation.error && (
        <ErrorBanner
          message={
            publishMutation.error instanceof Error
              ? publishMutation.error.message
              : 'Requires Supervisor or Administrator role to publish policies'
          }
        />
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
        <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">
            Risk Thresholds &amp; Triggers ({activePolicy?.version})
          </h2>
          <div className="grid grid-cols-2 gap-gutter-md">
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">High-Risk Threshold</span>
              <input
                type="number"
                value={highMin}
                onChange={(e) => setHighMin(Number(e.target.value))}
                className="rounded-sm border-border text-body-md tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">Critical Escalation Threshold</span>
              <input
                type="number"
                value={critMin}
                onChange={(e) => setCritMin(Number(e.target.value))}
                className="rounded-sm border-border text-body-md tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">High-Value Return Trigger (₹)</span>
              <input
                type="number"
                value={highValInr}
                onChange={(e) => setHighValInr(Number(e.target.value))}
                className="rounded-sm border-border text-body-md tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">90-Day Return Count Trigger</span>
              <input
                type="number"
                value={count90d}
                onChange={(e) => setCount90d(Number(e.target.value))}
                className="rounded-sm border-border text-body-md tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">Default Return Window (days)</span>
              <input
                type="number"
                value={returnWindow}
                onChange={(e) => setReturnWindow(Number(e.target.value))}
                className="rounded-sm border-border text-body-md tabular-nums"
              />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label text-text-primary">Revision Notes</span>
              <input
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="rounded-sm border-border text-body-md"
              />
            </label>
          </div>
        </section>

        <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">Policy Versions &amp; Change History</h2>
          <div className="divide-y divide-border text-body-sm">
            {data.items.map((p) => (
              <div key={p.version} className="py-gutter-sm flex items-center justify-between gap-gutter-md">
                <div>
                  <span className="font-mono font-medium text-text-primary">{p.version}</span> · Effective{' '}
                  {formatDateDDMMMYYYY(p.effective_from)}
                  <div className="text-text-secondary">{p.description}</div>
                </div>
                {p.is_active ? (
                  <span className="px-gutter-sm py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text text-label-sm font-label">
                    Active
                  </span>
                ) : (
                  <span className="text-text-secondary">Archived · {p.updated_by}</span>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>

      {activePolicy?.category_rules && activePolicy.category_rules.length > 0 && (
        <section className="bg-surface border border-border rounded overflow-hidden">
          <header className="px-gutter-lg py-gutter-md border-b border-border">
            <h2 className="font-title text-title-md text-text-primary">Category-Specific Return Rules</h2>
          </header>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-body-sm">
              <thead className="bg-surface-secondary border-b border-border">
                <tr>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Category</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Window (Days)</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Photo Required &gt;=</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Serial Check &gt;=</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Baseline Return Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {activePolicy.category_rules.map((r) => (
                  <tr key={r.category}>
                    <td className="px-gutter-lg py-gutter-md font-medium text-text-primary">{r.category}</td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">{r.return_window_days}d</td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">₹{r.require_photo_above_inr.toLocaleString('en-IN')}</td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">₹{r.require_serial_check_above_inr.toLocaleString('en-IN')}</td>
                    <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">{(r.baseline_return_rate * 100).toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  )
}
