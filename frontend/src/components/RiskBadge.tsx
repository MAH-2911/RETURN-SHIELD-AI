import React from 'react'
import { riskBadgeClasses } from '@/utils/format'

export function RiskBadge({
  category,
  score,
}: {
  category?: string | null
  score?: number | null
}) {
  const label = category || 'Unscored'
  return (
    <span
      className={`inline-flex items-center gap-1 px-gutter-sm py-0.5 rounded-xs text-label-sm font-label tabular-nums ${riskBadgeClasses(category)}`}
    >
      {score !== null && score !== undefined ? `${score} · ${label}` : label}
    </span>
  )
}

export function StatusBadge({ status }: { status?: string | null }) {
  const s = status || 'Unknown'
  let cls = 'bg-surface-secondary text-text-primary border border-border'
  if (s === 'Approved Legitimate' || s === 'ACCEPTED') {
    cls = 'bg-risk-low-bg text-risk-low-text border border-border'
  } else if (
    s === 'Confirmed Fraud' ||
    s === 'REJECTED' ||
    s === 'Escalated to Supervisor' ||
    s === 'ADDITIONAL_INVESTIGATION_REQUIRED'
  ) {
    cls = 'bg-risk-critical-bg text-risk-critical-text border border-border'
  } else if (
    s === 'Awaiting Evidence' ||
    s === 'AWAITING_DELIVERY_AGENT_FEEDBACK' ||
    s === 'NEW'
  ) {
    cls = 'bg-risk-medium-bg text-risk-medium-text border border-border'
  } else if (
    s === 'In Investigation' ||
    s === 'INVESTIGATION_IN_PROGRESS' ||
    s === 'INVESTIGATION_COMPLETED' ||
    s === 'READY_FOR_SUPERVISOR_REVIEW' ||
    s === 'DELIVERY_AGENT_ASSIGNED'
  ) {
    cls = 'bg-primary-container text-on-primary-container border border-border'
  }
  return (
    <span className={`inline-flex items-center px-gutter-sm py-0.5 rounded-xs text-label-sm font-label ${cls}`}>
      {s}
    </span>
  )
}

export function LoadingPanel({ label = 'Loading data from MongoDB...' }: { label?: string }) {
  return (
    <div className="bg-surface border border-border rounded p-gutter-xl flex items-center gap-gutter-md text-body-md text-text-secondary">
      <div className="w-4 h-4 rounded-full border-2 border-primary border-t-transparent animate-spin" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="p-gutter-md rounded-sm bg-risk-critical-bg border border-border text-risk-critical-text text-body-sm"
    >
      {message}
    </div>
  )
}
