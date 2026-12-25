import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Clock, PackageX, ShieldAlert } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge, StatusBadge } from '@/components/RiskBadge'
import { useTheme } from '@/context/ThemeContext'
import { getChartTheme } from '@/utils/chartTheme'
import { formatDateTimeIST, formatINR } from '@/utils/format'
import type { ReturnClaim } from '@/types/api'

interface DashboardResponse {
  window_days: number
  kpis: {
    total_claims: number
    awaiting_investigation: number
    suspicious_claims: number
    high_risk_claims: number
    critical_risk_claims: number
    investigations_completed: number
  }
  risk_distribution: Record<'Low' | 'Medium' | 'High' | 'Critical', number>
  claims_over_time: Array<{ date: string; total: number; flagged: number }>
  category_trends_inr: Array<{ category: string; total_inr: number }>
  typology_distribution: Array<{ typology: string; count: number; pct: number }>
  outcomes: Record<string, number>
  recent_suspicious_claims: ReturnClaim[]
  recent_activity: Array<{
    sequence: number
    timestamp_iso: string
    actor_email: string
    event_type: string
    record_ref: string
  }>
  is_synthetic_dataset: boolean
}

export function DashboardPage() {
  const [windowDays, setWindowDays] = useState(30)
  const { isDark } = useTheme()
  const chartTheme = getChartTheme(isDark)

  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard', windowDays],
    queryFn: () => apiFetch<DashboardResponse>(`/analytics/dashboard?window_days=${windowDays}`),
    refetchInterval: 15000,
  })

  if (isLoading) return <LoadingPanel label="Loading dashboard metrics from MongoDB..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load dashboard metrics'} />
  }

  const total = Math.max(1, data.kpis.total_claims)

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Risk Intelligence Dashboard</h1>
          <p className="font-body text-body-md text-text-secondary">
            Operational overview of return claim volume, risk distribution, and active analyst queues
            {data.is_synthetic_dataset ? ' (Synthetic demonstration dataset).' : '.'}
          </p>
        </div>
        <div className="flex items-center gap-gutter-sm">
          <select
            aria-label="Reporting window"
            value={windowDays}
            onChange={(e) => setWindowDays(Number(e.target.value))}
            className="rounded-sm border-border bg-surface text-label-md font-label text-text-primary py-gutter-xs px-gutter-md focus:border-primary focus:ring-1 focus:ring-primary"
          >
            <option value={30}>Last 30 days</option>
            <option value={7}>Last 7 days</option>
            <option value={90}>Last 90 days</option>
          </select>
          <Link
            to="/claims"
            className="inline-flex items-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover transition-colors duration-state-change font-label text-label-lg"
          >
            Open Claims Queue
          </Link>
        </div>
      </div>

      {/* Top KPI Strip */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-lg">
        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="flex items-center justify-between">
            <span className="font-label text-label-md text-text-secondary">Total Return Claims</span>
            <PackageX className="w-4 h-4 text-text-secondary" />
          </div>
          <p className="font-headline text-headline-lg text-text-primary tabular-nums">{data.kpis.total_claims}</p>
          <span className="font-body text-body-sm text-text-secondary">Persisted in MongoDB</span>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="flex items-center justify-between">
            <span className="font-label text-label-md text-text-secondary">Awaiting Investigation</span>
            <Clock className="w-4 h-4 text-risk-medium" />
          </div>
          <p className="font-headline text-headline-lg text-text-primary tabular-nums">{data.kpis.awaiting_investigation}</p>
          <span className="font-body text-body-sm text-text-secondary">Pending analyst action</span>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="flex items-center justify-between">
            <span className="font-label text-label-md text-text-secondary">High-Risk Claims</span>
            <AlertTriangle className="w-4 h-4 text-risk-high" />
          </div>
          <p className="font-headline text-headline-lg text-risk-high-text tabular-nums">{data.kpis.high_risk_claims}</p>
          <span className="font-body text-body-sm text-text-secondary tabular-nums">
            Score 60–79 · {((data.kpis.high_risk_claims / total) * 100).toFixed(1)}%
          </span>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="flex items-center justify-between">
            <span className="font-label text-label-md text-text-secondary">Critical-Risk Claims</span>
            <ShieldAlert className="w-4 h-4 text-risk-critical" />
          </div>
          <p className="font-headline text-headline-lg text-risk-critical-text tabular-nums">{data.kpis.critical_risk_claims}</p>
          <span className="font-body text-body-sm text-text-secondary">Score 80–100 · Escalated</span>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-sm">
          <div className="flex items-center justify-between">
            <span className="font-label text-label-md text-text-secondary">Investigations Closed</span>
            <CheckCircle2 className="w-4 h-4 text-risk-low" />
          </div>
          <p className="font-headline text-headline-lg text-text-primary tabular-nums">{data.kpis.investigations_completed}</p>
          <span className="font-body text-body-sm text-text-secondary tabular-nums">
            {((data.kpis.investigations_completed / total) * 100).toFixed(1)}% adjudicated
          </span>
        </article>
      </section>

      {/* Charts Row 1 */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg">
        <article className="lg:col-span-2 bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <header className="flex items-center justify-between">
            <div>
              <h2 className="font-title text-title-md text-text-primary">Claims Received Over Time</h2>
              <p className="font-body text-body-sm text-text-secondary">
                Daily return claim intake vs flagged high/critical volume (14-day window)
              </p>
            </div>
            <div className="flex items-center gap-gutter-md text-body-sm text-text-secondary">
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-xs bg-primary" />
                Total Claims
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-xs bg-risk-high" />
                Flagged (60+)
              </span>
            </div>
          </header>
          <div className="h-56 w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart key={isDark ? 'dash-dark' : 'dash-light'} data={data.claims_over_time}>
                <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.gridStroke} vertical={false} />
                <XAxis
                  dataKey="date"
                  stroke={chartTheme.axisStroke}
                  tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                  tickLine={{ stroke: chartTheme.axisStroke }}
                />
                <YAxis
                  allowDecimals={false}
                  stroke={chartTheme.axisStroke}
                  tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                  tickLine={{ stroke: chartTheme.axisStroke }}
                />
                <Tooltip
                  contentStyle={chartTheme.tooltipContentStyle}
                  itemStyle={chartTheme.tooltipItemStyle}
                  labelStyle={chartTheme.tooltipLabelStyle}
                  cursor={{ fill: chartTheme.cursorFill }}
                />
                <Legend
                  wrapperStyle={{
                    fontSize: '12px',
                    color: chartTheme.legendTextColor,
                    paddingTop: '6px',
                  }}
                />
                <Bar dataKey="total" name="Total Claims" fill={chartTheme.seriesPrimary} radius={[3, 3, 0, 0]} />
                <Bar dataKey="flagged" name="Flagged (60+)" fill={chartTheme.seriesSecondary} radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col justify-between gap-gutter-lg">
          <header>
            <h2 className="font-title text-title-md text-text-primary">Risk Category Breakdown</h2>
            <p className="font-body text-body-sm text-text-secondary">
              Distribution across {data.kpis.total_claims} claims
            </p>
          </header>
          <div className="flex flex-col gap-gutter-md">
            {(
              [
                ['Low Risk (0–29)', data.risk_distribution.Low || 0, 'bg-risk-low'],
                ['Medium Risk (30–59)', data.risk_distribution.Medium || 0, 'bg-risk-medium'],
                ['High Risk (60–79)', data.risk_distribution.High || 0, 'bg-risk-high'],
                ['Critical Risk (80–100)', data.risk_distribution.Critical || 0, 'bg-risk-critical'],
              ] as const
            ).map(([label, count, colorCls]) => {
              const pct = ((count / total) * 100).toFixed(1)
              return (
                <div key={label} className="flex flex-col gap-gutter-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-label text-label-md text-text-primary">{label}</span>
                    <span className="font-body text-body-sm text-text-secondary tabular-nums">
                      {count} ({pct}%)
                    </span>
                  </div>
                  <div className="w-full h-2 bg-surface-secondary rounded-full overflow-hidden">
                    <div className={`h-full ${colorCls}`} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )
            })}
          </div>
          <footer className="pt-gutter-sm border-t border-border flex items-center justify-between">
            <span className="font-body text-body-sm text-text-secondary">Thresholds managed in Policy</span>
            <Link to="/policies" className="text-label-md font-label text-primary hover:underline">
              Configure
            </Link>
          </footer>
        </article>
      </section>

      {/* Charts Row 2 */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg">
        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">Claim Reason Distribution</h2>
          <div className="flex flex-col gap-gutter-sm">
            {data.typology_distribution.slice(0, 5).map((item) => (
              <div key={item.typology} className="flex items-center justify-between py-gutter-xs border-b border-border last:border-b-0">
                <span className="font-body text-body-md text-text-primary">{item.typology}</span>
                <span className="font-mono text-mono-md text-text-primary tabular-nums">{item.pct}%</span>
              </div>
            ))}
          </div>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">Investigation Outcomes</h2>
          <div className="flex flex-col gap-gutter-sm">
            {Object.entries(data.outcomes).map(([k, v]) => (
              <div key={k} className="flex items-center justify-between py-gutter-xs border-b border-border last:border-b-0">
                <span className="font-body text-body-md text-text-primary">{k}</span>
                <span className="font-mono text-mono-md text-text-primary tabular-nums">{v}</span>
              </div>
            ))}
          </div>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">Return Value by Category (INR)</h2>
          <div className="flex flex-col gap-gutter-sm">
            {data.category_trends_inr.map((cat) => (
              <div key={cat.category} className="flex items-center justify-between py-gutter-xs border-b border-border last:border-b-0">
                <span className="font-body text-body-md text-text-primary">{cat.category}</span>
                <span className="font-mono text-mono-md text-text-primary tabular-nums">
                  {formatINR(cat.total_inr)}
                </span>
              </div>
            ))}
          </div>
        </article>
      </section>

      {/* Bottom Operational Tables */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg">
        <article className="lg:col-span-2 min-w-0 bg-surface border border-border rounded overflow-hidden flex flex-col">
          <header className="px-gutter-lg py-gutter-md border-b border-border flex items-center justify-between">
            <h2 className="font-title text-title-md text-text-primary">Recent Suspicious Claims</h2>
            <Link to="/claims" className="text-label-md font-label text-primary hover:underline">
              View all claims
            </Link>
          </header>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-secondary border-b border-border">
                <tr>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Claim ID</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Product</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Amount</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Risk</th>
                  <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {data.recent_suspicious_claims.map((clm) => (
                  <tr key={clm.claim_id} className="hover:bg-surface-secondary">
                    <td className="px-gutter-lg py-gutter-md font-mono text-mono-md text-primary">
                      <Link to={`/workstation/${clm.claim_id}`} className="hover:underline">
                        {clm.claim_id}
                      </Link>
                    </td>
                    <td className="px-gutter-lg py-gutter-md text-body-md text-text-primary">{clm.product_name}</td>
                    <td className="px-gutter-lg py-gutter-md text-body-md text-text-primary tabular-nums text-right">
                      {formatINR(clm.refund_amount_inr)}
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      <RiskBadge category={clm.risk_category} score={clm.risk_score} />
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      <StatusBadge status={clm.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>

        <article className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <header className="flex items-center justify-between">
            <h2 className="font-title text-title-md text-text-primary">Recent Audit Activity</h2>
            <Link to="/audit-logs" className="text-label-sm font-label text-primary hover:underline">
              Full Log
            </Link>
          </header>
          <div className="flex flex-col gap-gutter-sm">
            {data.recent_activity.map((act) => (
              <div key={act.sequence} className="flex items-start gap-gutter-sm pb-gutter-sm border-b border-border last:border-b-0">
                <span className="w-2 h-2 rounded-full bg-primary mt-1.5 shrink-0" />
                <div>
                  <p className="font-body text-body-sm text-text-primary">
                    <strong>{act.event_type}</strong> on <span className="font-mono">{act.record_ref}</span>
                  </p>
                  <span className="font-body text-body-sm text-text-secondary">
                    {act.actor_email} · {formatDateTimeIST(act.timestamp_iso)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </article>
      </section>
    </>
  )
}
