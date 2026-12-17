import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { formatDateTimeIST } from '@/utils/format'

interface AuditLogsResponse {
  items: Array<{
    sequence: number
    timestamp_iso: string
    actor_id: string
    actor_email: string
    event_type: string
    record_ref: string
    digest_short: string
    entry_hash: string
  }>
  total: number
  page: number
  page_size: number
  chain_verification: {
    verified: boolean
    total_entries: number
    broken_sequence: number | null
    reason?: string
  }
}

export function AuditLogsPage() {
  const [eventFilter, setEventFilter] = useState('all')
  const [recordRef, setRecordRef] = useState('')
  const [page, setPage] = useState(1)

  const { data, isLoading, error } = useQuery({
    queryKey: ['audit-logs', eventFilter, recordRef, page],
    queryFn: () => {
      const qs = new URLSearchParams({ page: String(page), page_size: '20' })
      if (eventFilter !== 'all') qs.set('event_type', eventFilter)
      if (recordRef.trim()) qs.set('record_ref', recordRef.trim())
      return apiFetch<AuditLogsResponse>(`/audit-logs?${qs.toString()}`)
    },
  })

  if (isLoading) return <LoadingPanel label="Verifying SHA-256 audit hash chain..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load audit logs'} />
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Audit Logs</h1>
          <p className="font-body text-body-md text-text-secondary">
            Append-only, SHA-256 hash-chained tamper-evident log of logins, investigations, risk calculations, decisions, and policy changes.
          </p>
        </div>

        <span
          className={`px-gutter-sm py-gutter-xs rounded-xs text-label-sm font-label ${
            data.chain_verification.verified
              ? 'bg-risk-low-bg text-risk-low-text'
              : 'bg-risk-critical-bg text-risk-critical-text'
          }`}
        >
          {data.chain_verification.verified
            ? `Tamper-Evident Hash Chain Verified (${data.chain_verification.total_entries} entries)`
            : `Hash Chain Broken at #${data.chain_verification.broken_sequence}`}
        </span>
      </div>

      <section className="bg-surface border border-border rounded p-gutter-md flex flex-wrap gap-gutter-md">
        <input
          type="search"
          value={recordRef}
          onChange={(e) => {
            setRecordRef(e.target.value)
            setPage(1)
          }}
          placeholder="Filter by Record Ref (e.g. CLM-2085)..."
          className="flex-1 min-w-[200px] rounded-sm border-border text-body-md"
        />
        <select
          aria-label="Event type filter"
          value={eventFilter}
          onChange={(e) => {
            setEventFilter(e.target.value)
            setPage(1)
          }}
          className="rounded-sm border-border text-body-md"
        >
          <option value="all">All Event Types</option>
          <option value="USER_LOGIN">USER_LOGIN</option>
          <option value="USER_LOGOUT">USER_LOGOUT</option>
          <option value="USER_CREATED">USER_CREATED</option>
          <option value="USER_UPDATED">USER_UPDATED</option>
          <option value="ADMIN_ROLE_RESTORED">ADMIN_ROLE_RESTORED</option>
          <option value="EMPLOYEE_ACCESS_ALLOWED">EMPLOYEE_ACCESS_ALLOWED</option>
          <option value="EMPLOYEE_ACCESS_DENIED">EMPLOYEE_ACCESS_DENIED</option>
          <option value="INVESTIGATION_EXECUTED">INVESTIGATION_EXECUTED</option>
          <option value="RISK_CALCULATED">RISK_CALCULATED</option>
          <option value="ANALYST_DECISION_RECORDED">ANALYST_DECISION_RECORDED</option>
          <option value="CLAIM_CREATED">CLAIM_CREATED</option>
          <option value="CLAIM_UPDATED">CLAIM_UPDATED</option>
          <option value="CUSTOMER_UPDATED">CUSTOMER_UPDATED</option>
          <option value="ORDER_UPDATED">ORDER_UPDATED</option>
          <option value="EVIDENCE_UPLOADED">EVIDENCE_UPLOADED</option>
          <option value="POLICY_PUBLISHED">POLICY_PUBLISHED</option>
          <option value="SIMULATION_EXECUTED">SIMULATION_EXECUTED</option>
          <option value="SYSTEM_SETTINGS_UPDATED">SYSTEM_SETTINGS_UPDATED</option>
          <option value="DELIVERY_AGENT_AUTO_ASSIGNED">DELIVERY_AGENT_AUTO_ASSIGNED</option>
          <option value="DELIVERY_AGENT_ASSIGNMENT_FAILED">DELIVERY_AGENT_ASSIGNMENT_FAILED</option>
          <option value="DELIVERY_AGENT_REASSIGNED">DELIVERY_AGENT_REASSIGNED</option>
          <option value="INVESTIGATION_STARTED">INVESTIGATION_STARTED</option>
          <option value="INVESTIGATION_COMPLETED">INVESTIGATION_COMPLETED</option>
          <option value="INVESTIGATION_NOTE_ADDED">INVESTIGATION_NOTE_ADDED</option>
          <option value="INVESTIGATION_FORWARDED_TO_SUPERVISOR">INVESTIGATION_FORWARDED_TO_SUPERVISOR</option>
          <option value="DELIVERY_AGENT_FEEDBACK_SUBMITTED">DELIVERY_AGENT_FEEDBACK_SUBMITTED</option>
          <option value="DELIVERY_AGENT_FEEDBACK_UPDATED">DELIVERY_AGENT_FEEDBACK_UPDATED</option>
          <option value="SUPERVISOR_REVIEW_OPENED">SUPERVISOR_REVIEW_OPENED</option>
          <option value="FURTHER_INVESTIGATION_REQUESTED">FURTHER_INVESTIGATION_REQUESTED</option>
          <option value="DELIVERY_INFO_REQUESTED">DELIVERY_INFO_REQUESTED</option>
          <option value="SUPERVISOR_CLAIM_ACCEPTED">SUPERVISOR_CLAIM_ACCEPTED</option>
          <option value="SUPERVISOR_CLAIM_REJECTED">SUPERVISOR_CLAIM_REJECTED</option>
          <option value="REPORT_GENERATED">REPORT_GENERATED</option>
          <option value="REPORT_VIEWED">REPORT_VIEWED</option>
          <option value="REPORT_PDF_EXPORTED">REPORT_PDF_EXPORTED</option>
          <option value="EMAIL_REPORT_SENT">EMAIL_REPORT_SENT</option>
          <option value="EMAIL_REPORT_RESENT">EMAIL_REPORT_RESENT</option>
          <option value="EMAIL_REPORT_FAILED">EMAIL_REPORT_FAILED</option>
        </select>
      </section>

      <section className="bg-surface border border-border rounded overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Seq</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Timestamp (IST)</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Actor</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Event Type</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Record Ref</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Integrity Digest</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {data.items.map((item) => (
                <tr key={item.sequence} className="hover:bg-surface-secondary">
                  <td className="px-gutter-lg py-gutter-md font-mono text-mono-sm text-text-secondary">#{item.sequence}</td>
                  <td className="px-gutter-lg py-gutter-md font-mono text-mono-sm tabular-nums">
                    {formatDateTimeIST(item.timestamp_iso)}
                  </td>
                  <td className="px-gutter-lg py-gutter-md font-mono text-mono-sm">
                    {item.actor_id} · {item.actor_email}
                  </td>
                  <td className="px-gutter-lg py-gutter-md font-medium text-text-primary">{item.event_type}</td>
                  <td className="px-gutter-lg py-gutter-md font-mono text-primary">{item.record_ref}</td>
                  <td className="px-gutter-lg py-gutter-md font-mono text-mono-sm text-text-secondary">{item.digest_short}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <footer className="px-gutter-lg py-gutter-md border-t border-border flex items-center justify-between text-body-sm text-text-secondary">
          <span>Total entries: {data.total}</span>
          <div className="flex gap-gutter-xs">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-gutter-md py-gutter-xs rounded-sm border border-border disabled:opacity-50"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page * data.page_size >= data.total}
              onClick={() => setPage((p) => p + 1)}
              className="px-gutter-md py-gutter-xs rounded-sm border border-border disabled:opacity-50"
            >
              Next
            </button>
          </div>
        </footer>
      </section>
    </>
  )
}
