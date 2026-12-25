import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { useTheme } from '@/context/ThemeContext'
import { getChartTheme } from '@/utils/chartTheme'
import { formatINR } from '@/utils/format'

interface BehavioralCohortResponse {
  total_customers_analyzed: number
  anomalies_detected: number
  insufficient_history_count: number
  cohort_avg_return_rate_pct: number
  customers: Array<{
    customer_id: string
    customer_name: string
    total_orders: number
    total_claims: number
    claims_90d: number
    return_to_order_ratio: number
    lifetime_refund_inr: number
    avg_latency_days: number | null
    high_value_skew: number
    insufficient_history: boolean
    is_anomaly: boolean
    anomaly_score: number | null
  }>
}

export function BehavioralAnalyticsPage() {
  const { isDark } = useTheme()
  const chartTheme = getChartTheme(isDark)
  const { data, isLoading, error } = useQuery({
    queryKey: ['behavioral-analytics'],
    queryFn: () => apiFetch<BehavioralCohortResponse>('/analytics/behavioral'),
    refetchInterval: 15000,
  })

  if (isLoading) return <LoadingPanel label="Running Scikit-learn Isolation Forest cohort analysis..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load behavioral analytics'} />
  }

  const chartData = data.customers.map((c) => ({
    customer: c.customer_id,
    returnRatePct: Math.round(c.return_to_order_ratio * 1000) / 10,
    anomalyScore: c.anomaly_score ?? 0,
  }))

  return (
    <>
      <div>
        <h1 className="font-headline text-headline-lg text-text-primary">Behavioral Analytics</h1>
        <p className="font-body text-body-md text-text-secondary">
          Customer return frequency, refund velocity, and Scikit-learn Isolation Forest anomaly profiling. Customers with fewer than 3 orders are flagged as Insufficient History.
        </p>
      </div>

      <section className="grid grid-cols-1 sm:grid-cols-4 gap-gutter-lg">
        <article className="bg-surface border border-border rounded p-gutter-lg">
          <div className="text-label-md font-label text-text-secondary">Customers Profiled</div>
          <div className="font-headline text-headline-lg text-text-primary tabular-nums mt-1">{data.total_customers_analyzed}</div>
        </article>
        <article className="bg-surface border border-border rounded p-gutter-lg">
          <div className="text-label-md font-label text-text-secondary">Isolation Forest Outliers</div>
          <div className="font-headline text-headline-lg text-risk-high-text tabular-nums mt-1">{data.anomalies_detected}</div>
        </article>
        <article className="bg-surface border border-border rounded p-gutter-lg">
          <div className="text-label-md font-label text-text-secondary">Insufficient History (&lt;3 orders)</div>
          <div className="font-headline text-headline-lg text-text-primary tabular-nums mt-1">{data.insufficient_history_count}</div>
        </article>
        <article className="bg-surface border border-border rounded p-gutter-lg">
          <div className="text-label-md font-label text-text-secondary">Cohort Avg Return Rate</div>
          <div className="font-headline text-headline-lg text-text-primary tabular-nums mt-1">{data.cohort_avg_return_rate_pct}%</div>
        </article>
      </section>

      <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
        <h2 className="font-title text-title-md text-text-primary">Return-to-Order Ratio (%) vs Isolation Forest Anomaly Score</h2>
        <div className="h-64 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart key={isDark ? 'behav-dark' : 'behav-light'} data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.gridStroke} vertical={false} />
              <XAxis
                dataKey="customer"
                stroke={chartTheme.axisStroke}
                tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                tickLine={{ stroke: chartTheme.axisStroke }}
              />
              <YAxis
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
              <Bar dataKey="returnRatePct" name="Return Rate %" fill={chartTheme.seriesPrimary} radius={[3, 3, 0, 0]} />
              <Bar dataKey="anomalyScore" name="IF Anomaly Score" fill={chartTheme.seriesSecondary} radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="bg-surface border border-border rounded overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Customer</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Orders</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">90d Claims</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Return Ratio</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Lifetime Refunds</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Mean Latency</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Isolation Forest Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {data.customers.map((c) => (
                <tr key={c.customer_id} className="hover:bg-surface-secondary">
                  <td className="px-gutter-lg py-gutter-md">
                    <div className="font-medium text-text-primary">{c.customer_name}</div>
                    <div className="font-mono text-mono-sm text-text-secondary">{c.customer_id}</div>
                  </td>
                  <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">{c.total_orders}</td>
                  <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">{c.claims_90d}</td>
                  <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">
                    {(c.return_to_order_ratio * 100).toFixed(1)}%
                  </td>
                  <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">
                    {formatINR(c.lifetime_refund_inr)}
                  </td>
                  <td className="px-gutter-lg py-gutter-md font-mono tabular-nums text-right">
                    {c.avg_latency_days !== null ? `${c.avg_latency_days}d` : '—'}
                  </td>
                  <td className="px-gutter-lg py-gutter-md">
                    {c.insufficient_history ? (
                      <span className="px-gutter-xs py-0.5 rounded-xs bg-surface-secondary border border-border text-label-sm font-label text-text-secondary">
                        Insufficient History (&lt;3 orders)
                      </span>
                    ) : c.is_anomaly ? (
                      <span className="px-gutter-xs py-0.5 rounded-xs bg-risk-high-bg text-risk-high-text text-label-sm font-label">
                        Outlier · Score {c.anomaly_score}
                      </span>
                    ) : (
                      <span className="px-gutter-xs py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text text-label-sm font-label">
                        Normal · Score {c.anomaly_score}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}
