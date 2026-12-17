import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { formatDateDDMMMYYYY, formatDateTimeIST } from '@/utils/format'

interface SystemSettingsResponse {
  application: {
    name: string
    version: string
    environment: string
    api_prefix: string
    python_version: string
    platform: string
  }
  database: {
    engine: string
    connected: boolean
    latency_ms: number
    database_name: string
    error?: string | null
    collection_counts: Record<string, number>
  }
  agents_and_models: {
    llm_provider: string
    llm_model?: string
    llm_configured: boolean
    gemini_api_key_configured?: boolean
    smtp_configured?: boolean
    smtp_host?: string
    smtp_port?: number
    smtp_use_tls?: boolean
    deterministic_fallback: boolean
    tesseract_ocr_available: boolean
    tesseract_version?: string | null
    enable_ocr?: boolean
    enable_isolation_forest?: boolean
    rate_limit_rpm?: number
    active_thresholds: Record<string, number>
    active_weights: Record<string, number>
  }
  models: Array<{
    version: string
    model_type: string
    dataset_version: string
    evaluated_at: string
    is_active: boolean
    synthetic_benchmark?: { f1_pct: number }
  }>
  recent_failed_jobs: Array<{
    execution_id: string
    claim_id: string
    agent_name: string
    error_message?: string
    executed_at: string
  }>
}

export function SystemSettingsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isAdmin = user?.role === 'admin' || user?.role === 'System Administrator'
  const [highMin, setHighMin] = useState(60)
  const [critMin, setCritMin] = useState(80)
  const [llmProvider, setLlmProvider] = useState('none')
  const [llmModel, setLlmModel] = useState('gemini-3.5-flash-lite')
  const [rateLimitRpm, setRateLimitRpm] = useState(240)
  const [enableOcr, setEnableOcr] = useState(true)
  const [enableIsolationForest, setEnableIsolationForest] = useState(true)
  const [saveMsg, setSaveMsg] = useState<string | null>(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['system-settings'],
    queryFn: () => apiFetch<SystemSettingsResponse>('/system/settings'),
  })

  useEffect(() => {
    if (data?.agents_and_models?.active_thresholds) {
      setHighMin(data.agents_and_models.active_thresholds.high_risk_min ?? 60)
      setCritMin(data.agents_and_models.active_thresholds.critical_risk_min ?? 80)
    }
    if (data?.agents_and_models) {
      setLlmProvider(data.agents_and_models.llm_provider || 'none')
      setLlmModel(data.agents_and_models.llm_model || 'gemini-3.5-flash-lite')
      setRateLimitRpm(data.agents_and_models.rate_limit_rpm ?? 240)
      setEnableOcr(data.agents_and_models.enable_ocr ?? true)
      setEnableIsolationForest(data.agents_and_models.enable_isolation_forest ?? true)
    }
  }, [data])

  const saveSettingsMutation = useMutation({
    mutationFn: () =>
      apiFetch('/system/settings', {
        method: 'PATCH',
        body: JSON.stringify({
          high_risk_min: Number(highMin),
          critical_risk_min: Number(critMin),
          llm_provider: llmProvider,
          llm_model: llmModel,
          rate_limit_rpm: Number(rateLimitRpm),
          enable_ocr: enableOcr,
          enable_isolation_forest: enableIsolationForest,
        }),
      }),
    onSuccess: () => {
      setSaveMsg('System thresholds & runtime settings updated in MongoDB & logged to Audit Trail.')
      queryClient.invalidateQueries({ queryKey: ['system-settings'] })
      queryClient.invalidateQueries({ queryKey: ['policies'] })
    },
    onError: (err) => setSaveMsg(err instanceof Error ? err.message : 'Update failed'),
  })

  if (isLoading) return <LoadingPanel label="Inspecting MongoDB connection and system health..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load system settings'} />
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">System Settings</h1>
          <p className="font-body text-body-md text-text-secondary">
            Application runtime configuration, MongoDB primary connection status, agent capabilities, and model registry.
          </p>
        </div>
        <span
          className={`px-gutter-sm py-gutter-xs rounded-xs text-label-sm font-label ${
            data.database.connected ? 'bg-risk-low-bg text-risk-low-text' : 'bg-risk-critical-bg text-risk-critical-text'
          }`}
        >
          {data.database.connected ? 'MongoDB Connected & Healthy' : 'MongoDB Connection Issue'}
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
        <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">Application &amp; Runtime</h2>
          <dl className="flex flex-col gap-gutter-sm text-body-sm">
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">Application</dt>
              <dd className="font-mono">{data.application.name} v{data.application.version}</dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">Environment</dt>
              <dd className="font-mono">{data.application.environment}</dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">Python Runtime</dt>
              <dd className="font-mono">{data.application.python_version}</dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">AG-07 LLM Adapter</dt>
              <dd className="font-mono">
                {data.agents_and_models.llm_configured
                  ? `${data.agents_and_models.llm_provider} (${data.agents_and_models.llm_model || 'gemini-3.5-flash-lite'})`
                  : `${data.agents_and_models.llm_provider} · Deterministic Template Fallback`}
              </dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">GEMINI_API_KEY Status</dt>
              <dd className="font-mono">
                {data.agents_and_models.gemini_api_key_configured
                  ? 'Configured in local .env (hidden)'
                  : 'Not Configured (fallback active)'}
              </dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">SMTP Report Delivery</dt>
              <dd className="font-mono">
                {data.agents_and_models.smtp_configured
                  ? `Configured (${data.agents_and_models.smtp_host}:${data.agents_and_models.smtp_port})`
                  : 'Not Configured in .env'}
              </dd>
            </div>
            <div className="flex justify-between py-gutter-xs">
              <dt className="text-text-secondary">Tesseract OCR Binary</dt>
              <dd className="font-mono">
                {data.agents_and_models.tesseract_ocr_available
                  ? `Available (${data.agents_and_models.tesseract_version || 'Tesseract'})`
                  : 'Fallback Mode (Not Installed on Host)'}
              </dd>
            </div>
          </dl>
        </section>

        <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-title text-title-md text-text-primary">MongoDB Primary Database</h2>
          <dl className="flex flex-col gap-gutter-sm text-body-sm">
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">Database Engine</dt>
              <dd className="font-medium text-risk-low-text">{data.database.engine}</dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">Active Database</dt>
              <dd className="font-mono">{data.database.database_name}</dd>
            </div>
            <div className="flex justify-between py-gutter-xs border-b border-border">
              <dt className="text-text-secondary">Ping Latency</dt>
              <dd className="font-mono tabular-nums">{data.database.latency_ms} ms</dd>
            </div>
            <div className="pt-gutter-xs">
              <dt className="text-text-secondary mb-gutter-xs">Collection Document Counts</dt>
              <dd className="grid grid-cols-3 gap-gutter-xs font-mono text-mono-sm">
                {Object.entries(data.database.collection_counts).map(([col, cnt]) => (
                  <div key={col} className="p-gutter-xs rounded-xs bg-surface-secondary border border-border flex justify-between">
                    <span className="truncate">{col}</span>
                    <span>{cnt}</span>
                  </div>
                ))}
              </dd>
            </div>
          </dl>
        </section>
      </div>

      <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
        <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
          <div>
            <h2 className="font-title text-title-md text-text-primary">Model Management &amp; Registry</h2>
            <p className="font-body text-body-sm text-text-secondary">
              Scoring engine configuration and synthetic benchmark evaluation history (no fabricated production accuracy).
            </p>
          </div>
        </header>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-body-sm">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Model Version</th>
                <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Type</th>
                <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Dataset</th>
                <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Evaluated</th>
                <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">F1 (Synthetic)</th>
                <th className="px-gutter-md py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.models.map((m) => (
                <tr key={m.version}>
                  <td className="px-gutter-md py-gutter-sm font-mono">{m.version}</td>
                  <td className="px-gutter-md py-gutter-sm">{m.model_type}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono text-text-secondary">{m.dataset_version}</td>
                  <td className="px-gutter-md py-gutter-sm tabular-nums">{formatDateDDMMMYYYY(m.evaluated_at)}</td>
                  <td className="px-gutter-md py-gutter-sm font-mono tabular-nums">
                    {m.synthetic_benchmark ? `${m.synthetic_benchmark.f1_pct}% (Synth)` : '—'}
                  </td>
                  <td className="px-gutter-md py-gutter-sm">
                    {m.is_active ? (
                      <span className="px-gutter-xs py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text text-label-sm font-label">
                        Active
                      </span>
                    ) : (
                      <span className="text-text-secondary">Archived</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
        <header className="flex flex-wrap items-center justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
          <div>
            <h2 className="font-title text-title-md text-text-primary">Risk Threshold Controls</h2>
            <p className="font-body text-body-sm text-text-secondary">
              Administrator-only threshold controls persisted to the active policy in MongoDB.
            </p>
          </div>
          {!isAdmin && (
            <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-secondary border border-border text-label-sm font-label text-text-secondary">
              Read-Only ({user?.role})
            </span>
          )}
        </header>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-md items-end">
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">High-Risk Minimum Score</span>
            <input
              type="number"
              min={40}
              max={79}
              disabled={!isAdmin}
              value={highMin}
              onChange={(e) => setHighMin(Number(e.target.value))}
              className="rounded-sm border-border text-body-md tabular-nums disabled:bg-surface-secondary"
            />
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Critical-Risk Minimum Score</span>
            <input
              type="number"
              min={70}
              max={95}
              disabled={!isAdmin}
              value={critMin}
              onChange={(e) => setCritMin(Number(e.target.value))}
              className="rounded-sm border-border text-body-md tabular-nums disabled:bg-surface-secondary"
            />
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">API Rate Limit (RPM)</span>
            <input
              type="number"
              min={30}
              max={2000}
              disabled={!isAdmin}
              value={rateLimitRpm}
              onChange={(e) => setRateLimitRpm(Number(e.target.value))}
              className="rounded-sm border-border text-body-md tabular-nums disabled:bg-surface-secondary"
            />
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">AG-07 LLM Provider</span>
            <select
              disabled={!isAdmin}
              value={llmProvider}
              onChange={(e) => setLlmProvider(e.target.value)}
              className="rounded-sm border-border text-body-md disabled:bg-surface-secondary"
            >
              <option value="none">none (Deterministic Fallback)</option>
              <option value="gemini">gemini (Google Gemini API)</option>
              <option value="openai">openai (OpenAI-Compatible)</option>
              <option value="openrouter">openrouter (OpenRouter)</option>
            </select>
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="text-label-md font-label text-text-primary">Configured LLM Model</span>
            <input
              type="text"
              disabled={!isAdmin}
              value={llmModel}
              onChange={(e) => setLlmModel(e.target.value)}
              placeholder="gemini-3.5-flash-lite"
              className="rounded-sm border-border text-body-md font-mono disabled:bg-surface-secondary"
            />
          </label>
          <div className="flex flex-col gap-gutter-xs">
            <label className="inline-flex items-center gap-gutter-xs text-body-sm text-text-primary">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={enableOcr}
                onChange={(e) => setEnableOcr(e.target.checked)}
                className="rounded-xs border-border"
              />
              <span>Enable Tesseract OCR</span>
            </label>
            <label className="inline-flex items-center gap-gutter-xs text-body-sm text-text-primary">
              <input
                type="checkbox"
                disabled={!isAdmin}
                checked={enableIsolationForest}
                onChange={(e) => setEnableIsolationForest(e.target.checked)}
                className="rounded-xs border-border"
              />
              <span>Enable Isolation Forest ML</span>
            </label>
          </div>
          <div className="sm:col-span-3 flex justify-end">
            <button
              type="button"
              disabled={!isAdmin || saveSettingsMutation.isPending}
              onClick={() => {
                setSaveMsg(null)
                saveSettingsMutation.mutate()
              }}
              className="px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-50"
            >
              {saveSettingsMutation.isPending ? 'Saving...' : 'Save Thresholds & Runtime Settings'}
            </button>
          </div>
        </div>
        {saveMsg && (
          <p className="text-body-sm text-risk-low-text">{saveMsg}</p>
        )}
      </section>

      <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
        <h2 className="font-title text-title-md text-text-primary">Recent Failed Agent Executions</h2>
        {data.recent_failed_jobs.length === 0 ? (
          <p className="text-body-sm text-text-secondary">No failed agent execution errors recorded.</p>
        ) : (
          <div className="space-y-2">
            {data.recent_failed_jobs.map((job) => (
              <div key={job.execution_id} className="p-gutter-md rounded-sm bg-risk-high-bg border border-border flex justify-between text-body-sm">
                <span>
                  <strong className="font-mono">{job.execution_id}</strong> · {job.agent_name} ({job.claim_id}): {job.error_message}
                </span>
                <span className="font-mono text-mono-sm text-text-secondary">{formatDateTimeIST(job.executed_at)}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  )
}
