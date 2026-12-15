import React, { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge, StatusBadge } from '@/components/RiskBadge'
import { formatDateTimeIST, formatINR } from '@/utils/format'
import type { ReturnClaim } from '@/types/api'

interface DecisionsOverviewResponse {
  pending_claims: ReturnClaim[]
  decisions: Array<{
    decision_id: string
    claim_id: string
    analyst_name: string
    decision: string
    notes: string
    ground_truth_label: string
    decided_at: string
  }>
}

export function AnalystReviewPage() {
  const queryClient = useQueryClient()
  const [claimId, setClaimId] = useState('CLM-2085')
  const [decision, setDecision] = useState('Request Additional Evidence')
  const [groundTruth, setGroundTruth] = useState('Pending')
  const [notes, setNotes] = useState('')
  const [savedMsg, setSavedMsg] = useState<string | null>(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['analyst-review-center'],
    queryFn: () => apiFetch<DecisionsOverviewResponse>('/decisions'),
  })

  const submitMutation = useMutation({
    mutationFn: () =>
      apiFetch('/decisions', {
        method: 'POST',
        body: JSON.stringify({
          claim_id: claimId,
          decision,
          notes: notes.trim() || `Recorded ${decision} from Analyst Review Center`,
          ground_truth_label: groundTruth,
        }),
      }),
    onSuccess: () => {
      setSavedMsg(`Decision recorded for ${claimId} in MongoDB and Audit Logs.`)
      setNotes('')
      queryClient.invalidateQueries({ queryKey: ['analyst-review-center'] })
      queryClient.invalidateQueries({ queryKey: ['claims'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })

  if (isLoading) return <LoadingPanel label="Loading pending analyst review queue..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load review center'} />
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setSavedMsg(null)
    submitMutation.mutate()
  }

  return (
    <>
      <div>
        <h1 className="font-headline text-headline-lg text-text-primary">Analyst Review Center</h1>
        <p className="font-body text-body-md text-text-secondary">
          Adjudicate pending return investigations, escalate critical alerts, and persist human decisions to MongoDB.
        </p>
      </div>

      {/* Pending Queue */}
      <section className="bg-surface border border-border rounded overflow-hidden">
        <header className="px-gutter-lg py-gutter-md border-b border-border flex items-center justify-between">
          <h2 className="font-title text-title-md text-text-primary">
            Pending Investigations Queue ({data.pending_claims.length})
          </h2>
        </header>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Claim ID</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Customer</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Product</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Refund</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Risk</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Status</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {data.pending_claims.map((clm) => (
                <tr key={clm.claim_id} className="hover:bg-surface-secondary">
                  <td className="px-gutter-lg py-gutter-md font-mono text-primary">{clm.claim_id}</td>
                  <td className="px-gutter-lg py-gutter-md font-mono text-text-secondary">{clm.customer_id}</td>
                  <td className="px-gutter-lg py-gutter-md text-text-primary">{clm.product_name}</td>
                  <td className="px-gutter-lg py-gutter-md tabular-nums text-right">{formatINR(clm.refund_amount_inr)}</td>
                  <td className="px-gutter-lg py-gutter-md"><RiskBadge category={clm.risk_category} score={clm.risk_score} /></td>
                  <td className="px-gutter-lg py-gutter-md"><StatusBadge status={clm.status} /></td>
                  <td className="px-gutter-lg py-gutter-md text-right space-x-2">
                    <button
                      type="button"
                      onClick={() => setClaimId(clm.claim_id)}
                      className="px-gutter-sm py-1 rounded-sm border border-border bg-surface text-label-sm hover:bg-surface-hover"
                    >
                      Select
                    </button>
                    <Link
                      to={`/workstation/${clm.claim_id}`}
                      className="px-gutter-sm py-1 rounded-sm bg-primary text-on-primary text-label-sm hover:bg-primary-hover inline-block"
                    >
                      Workstation
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Decision Recording Form */}
      <form onSubmit={handleSubmit} className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
        <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
          <div>
            <h2 className="font-title text-title-md text-text-primary">Record Analyst Decision &amp; Outcome</h2>
            <p className="font-body text-body-sm text-text-secondary">
              Every determination updates the claim status in MongoDB and appends a tamper-evident audit entry.
            </p>
          </div>
          <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-secondary border border-border text-label-sm font-label text-text-secondary">
            Human-in-the-Loop Authority
          </span>
        </header>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-gutter-md">
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Claim ID</span>
            <input
              type="text"
              required
              value={claimId}
              onChange={(e) => setClaimId(e.target.value)}
              className="rounded-sm border-border text-body-md font-mono"
            />
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Analyst Decision</span>
            <select
              value={decision}
              onChange={(e) => setDecision(e.target.value)}
              className="rounded-sm border-border text-body-md"
            >
              <option>Request Additional Evidence</option>
              <option>Mark for Further Investigation</option>
              <option>Escalate to Supervisor</option>
              <option>Mark as Legitimate Return</option>
              <option>Mark Inconclusive</option>
              <option>Confirm Fraud After Review</option>
            </select>
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Ground-Truth Label</span>
            <select
              value={groundTruth}
              onChange={(e) => setGroundTruth(e.target.value)}
              className="rounded-sm border-border text-body-md"
            >
              <option>Pending</option>
              <option>Confirmed Fraud</option>
              <option>Legitimate Return</option>
              <option>Inconclusive</option>
              <option>False Positive (Over-scored)</option>
            </select>
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Rationale Notes *</span>
            <div className="flex gap-gutter-sm">
              <input
                type="text"
                required
                minLength={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Verified serial / weight..."
                className="flex-1 rounded-sm border-border text-body-md"
              />
              <button
                type="submit"
                disabled={submitMutation.isPending}
                className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover shrink-0"
              >
                Save
              </button>
            </div>
          </label>
        </div>

        {savedMsg && (
          <div className="p-gutter-sm rounded-sm bg-risk-low-bg border border-border text-risk-low-text text-body-sm">
            {savedMsg}
          </div>
        )}
        {submitMutation.error && (
          <ErrorBanner message={submitMutation.error instanceof Error ? submitMutation.error.message : 'Save failed'} />
        )}
      </form>

      {/* Historical Decisions */}
      <section className="bg-surface border border-border rounded overflow-hidden">
        <header className="px-gutter-lg py-gutter-md border-b border-border">
          <h2 className="font-title text-title-md text-text-primary">Recent Recorded Decisions</h2>
        </header>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-body-sm">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Decision ID</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Claim</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Decision</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Analyst</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Notes</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.decisions.map((d) => (
                <tr key={d.decision_id}>
                  <td className="px-gutter-lg py-gutter-sm font-mono">{d.decision_id}</td>
                  <td className="px-gutter-lg py-gutter-sm font-mono text-primary">{d.claim_id}</td>
                  <td className="px-gutter-lg py-gutter-sm font-medium text-text-primary">{d.decision}</td>
                  <td className="px-gutter-lg py-gutter-sm text-text-secondary">{d.analyst_name}</td>
                  <td className="px-gutter-lg py-gutter-sm text-text-secondary">{d.notes}</td>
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
