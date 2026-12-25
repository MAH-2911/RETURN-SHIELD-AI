import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Archive,
  Clock,
  Edit3,
  Eye,
  FlaskConical,
  History,
  Play,
  Plus,
  RotateCcw,
  Trash2,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel, RiskBadge } from '@/components/RiskBadge'
import { SimulationDeleteModal } from '@/components/simulation/SimulationDeleteModal'
import { SimulationExplanationTab } from '@/components/simulation/SimulationExplanationTab'
import { SimulationFormModal } from '@/components/simulation/SimulationFormModal'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { getChartTheme } from '@/utils/chartTheme'
import { formatDateTimeIST, formatINR } from '@/utils/format'
import type {
  SavedSimulation,
  SimulationExecution,
  SimulationOverview,
  SimulationScenarioItem,
} from '@/types/api'

type DetailTab =
  | 'overview'
  | 'configuration'
  | 'results'
  | 'agents'
  | 'risk'
  | 'explanation'
  | 'history'

const DETAIL_TABS: Array<{ id: DetailTab; label: string }> = [
  { id: 'overview', label: '1. Overview' },
  { id: 'configuration', label: '2. Scenario Configuration' },
  { id: 'results', label: '3. Execution Results' },
  { id: 'agents', label: '4. Agent Findings' },
  { id: 'risk', label: '5. Risk Breakdown' },
  { id: 'explanation', label: '6. Explanation & Justification' },
  { id: 'history', label: '7. Execution History' },
]

function StatusPill({ status, archived }: { status: string; archived?: boolean }) {
  if (archived) {
    return (
      <span className="px-2 py-0.5 rounded-sm text-caption font-label bg-surface-secondary border border-border text-text-secondary">
        Archived
      </span>
    )
  }
  const map: Record<string, string> = {
    completed: 'bg-risk-low-bg text-risk-low-text border-border',
    running: 'bg-primary-container/40 text-primary border-primary/40',
    failed: 'bg-risk-critical-bg text-risk-critical-text border-border',
    draft: 'bg-surface-secondary text-text-secondary border-border',
  }
  return (
    <span className={`px-2 py-0.5 rounded-sm text-caption font-label border capitalize ${map[status] || map.draft}`}>
      {status}
    </span>
  )
}

export function SimulationLabPage() {
  const { user } = useAuth()
  const { isDark } = useTheme()
  const chartTheme = getChartTheme(isDark)
  const qc = useQueryClient()

  const [includeArchived, setIncludeArchived] = useState(false)
  const [statusFilter, setStatusFilter] = useState('all')
  const [scenarioFilter, setScenarioFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [selectedSimId, setSelectedSimId] = useState<string | null>(null)
  const [selectedExecId, setSelectedExecId] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<DetailTab>('overview')

  const [formModalOpen, setFormModalOpen] = useState(false)
  const [formMode, setFormMode] = useState<'create' | 'edit'>('create')
  const [editingSim, setEditingSim] = useState<SavedSimulation | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<SavedSimulation | null>(null)
  const [actionFeedback, setActionFeedback] = useState<{ type: 'ok' | 'err'; msg: string } | null>(null)

  const { data: scenariosData, isLoading: scenariosLoading } = useQuery({
    queryKey: ['sim-scenarios'],
    queryFn: () => apiFetch<{ scenarios: SimulationScenarioItem[] }>('/simulation/scenarios'),
  })

  const { data: productsData } = useQuery({
    queryKey: ['sim-products'],
    queryFn: () => apiFetch<{ items: Array<{ sku: string; name: string; price_inr: number; category: string }> }>('/products'),
  })

  const {
    data: listData,
    isLoading: listLoading,
    error: listError,
  } = useQuery({
    queryKey: ['simulations', includeArchived, statusFilter, scenarioFilter, search],
    queryFn: () => {
      const qs = new URLSearchParams()
      if (includeArchived) qs.set('include_archived', 'true')
      if (statusFilter !== 'all') qs.set('status_filter', statusFilter)
      if (scenarioFilter !== 'all') qs.set('scenario_type', scenarioFilter)
      if (search.trim()) qs.set('search', search.trim())
      return apiFetch<{ items: SavedSimulation[]; overview: SimulationOverview }>(`/simulation?${qs.toString()}`)
    },
  })

  const items = listData?.items || []
  const overview = listData?.overview

  useEffect(() => {
    if (!selectedSimId && items.length > 0) {
      setSelectedSimId(items[0].simulation_id)
    } else if (selectedSimId && items.length > 0 && !items.some((i) => i.simulation_id === selectedSimId)) {
      setSelectedSimId(items[0].simulation_id)
      setSelectedExecId(null)
    } else if (items.length === 0) {
      setSelectedSimId(null)
      setSelectedExecId(null)
    }
  }, [items, selectedSimId])

  const {
    data: detailData,
    isLoading: detailLoading,
    error: detailError,
  } = useQuery({
    queryKey: ['simulation-detail', selectedSimId],
    enabled: Boolean(selectedSimId),
    queryFn: () => apiFetch<{ simulation: SavedSimulation; execution_history: SimulationExecution[] }>(`/simulation/${selectedSimId}`),
  })

  const selectedSim = detailData?.simulation || null
  const execHistory = detailData?.execution_history || []
  const activeExecution: SimulationExecution | null =
    (selectedExecId ? execHistory.find((e) => e.execution_id === selectedExecId) : null) ||
    execHistory[0] ||
    selectedSim?.latest_execution ||
    null

  const canModify = (sim: SavedSimulation | null) =>
    Boolean(
      sim &&
        user &&
        (sim.created_by_id === user.user_code || user.role === 'admin' || user.role === 'System Administrator')
    )

  const createMutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      apiFetch<SavedSimulation>('/simulation', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: (created) => {
      setFormModalOpen(false)
      setSelectedSimId(created.simulation_id)
      setSelectedExecId(null)
      setActiveTab('overview')
      setActionFeedback({ type: 'ok', msg: `Simulation "${created.name}" (${created.simulation_id}) created as Draft.` })
      qc.invalidateQueries({ queryKey: ['simulations'] })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ simId, payload }: { simId: string; payload: Record<string, unknown> }) =>
      apiFetch<SavedSimulation>(`/simulation/${simId}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),
    onSuccess: (updated) => {
      setFormModalOpen(false)
      setEditingSim(null)
      setActionFeedback({ type: 'ok', msg: `Updated simulation configuration for "${updated.name}".` })
      qc.invalidateQueries({ queryKey: ['simulations'] })
      qc.invalidateQueries({ queryKey: ['simulation-detail', updated.simulation_id] })
    },
  })

  const runMutation = useMutation({
    mutationFn: (simId: string) =>
      apiFetch<SimulationExecution>(`/simulation/${simId}/run`, {
        method: 'POST',
      }),
    onSuccess: (execDoc) => {
      setSelectedSimId(execDoc.simulation_id)
      setSelectedExecId(execDoc.execution_id)
      setActiveTab('explanation')
      setActionFeedback({
        type: 'ok',
        msg: `Execution ${execDoc.execution_id} completed (${execDoc.assessment?.composite_score}/100 · ${execDoc.assessment?.risk_category}).`,
      })
      qc.invalidateQueries({ queryKey: ['simulations'] })
      qc.invalidateQueries({ queryKey: ['simulation-detail', execDoc.simulation_id] })
    },
    onError: (err: unknown) => {
      setActionFeedback({
        type: 'err',
        msg: err instanceof Error ? err.message : 'Simulation execution failed.',
      })
      qc.invalidateQueries({ queryKey: ['simulations'] })
      if (selectedSimId) {
        qc.invalidateQueries({ queryKey: ['simulation-detail', selectedSimId] })
      }
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (simId: string) =>
      apiFetch<{ message: string; simulation: SavedSimulation }>(`/simulation/${simId}`, {
        method: 'DELETE',
      }),
    onSuccess: (res) => {
      const removedId = res.simulation.simulation_id
      setDeleteTarget(null)
      if (selectedSimId === removedId && !includeArchived) {
        setSelectedSimId(null)
        setSelectedExecId(null)
      }
      setActionFeedback({ type: 'ok', msg: `Simulation "${res.simulation.name}" archived safely.` })
      qc.invalidateQueries({ queryKey: ['simulations'] })
      qc.invalidateQueries({ queryKey: ['simulation-detail', removedId] })
    },
  })

  const restoreMutation = useMutation({
    mutationFn: (simId: string) =>
      apiFetch<SavedSimulation>(`/simulation/${simId}/restore`, {
        method: 'POST',
      }),
    onSuccess: (restored) => {
      setActionFeedback({ type: 'ok', msg: `Simulation "${restored.name}" restored to active workspace.` })
      qc.invalidateQueries({ queryKey: ['simulations'] })
      qc.invalidateQueries({ queryKey: ['simulation-detail', restored.simulation_id] })
    },
    onError: (err: unknown) => {
      setActionFeedback({
        type: 'err',
        msg: err instanceof Error ? err.message : 'Unable to restore simulation.',
      })
    },
  })

  if (scenariosLoading) {
    return <LoadingPanel label="Loading Simulation Lab scenarios..." />
  }

  const scenarios = scenariosData?.scenarios || []
  const products = productsData?.items || []

  return (
    <div className="flex flex-col gap-gutter-lg">
      {/* Page Header */}
      <header className="flex flex-wrap items-start justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Fraud Simulation Lab</h1>
          <p className="font-body text-body-md text-text-secondary">
            Create, manage, execute, and audit isolated return-fraud scenario simulations with full risk justification (<span className="font-mono">is_synthetic=true</span>).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-gutter-sm">
          <button
            type="button"
            onClick={() => setIncludeArchived((v) => !v)}
            className={`inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm border text-label-md font-label ${
              includeArchived
                ? 'border-primary bg-primary-container/30 text-primary'
                : 'border-border bg-surface text-text-secondary hover:text-text-primary'
            }`}
          >
            <Archive className="w-4 h-4" />
            <span>{includeArchived ? 'Showing Archived' : `Show Archived (${overview?.archived_simulations ?? 0})`}</span>
          </button>
          <button
            type="button"
            data-testid="open-create-simulation-btn"
            onClick={() => {
              createMutation.reset()
              setFormMode('create')
              setEditingSim(null)
              setFormModalOpen(true)
            }}
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover text-label-md font-label"
          >
            <Plus className="w-4 h-4" />
            <span>Create Simulation</span>
          </button>
        </div>
      </header>

      {actionFeedback && (
        <div
          className={`p-gutter-sm rounded-sm border text-body-sm flex items-center justify-between gap-gutter-sm ${
            actionFeedback.type === 'ok'
              ? 'bg-risk-low-bg border-border text-risk-low-text'
              : 'bg-risk-critical-bg border-border text-risk-critical-text'
          }`}
        >
          <span>{actionFeedback.msg}</span>
          <button
            type="button"
            onClick={() => setActionFeedback(null)}
            className="text-caption underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Simulation Overview */}
      <section aria-label="Simulation Overview" className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-gutter-sm">
        <div className="bg-surface border border-border rounded p-gutter-md">
          <div className="text-caption text-text-secondary">Total Active</div>
          <div className="text-headline-sm font-headline text-text-primary">{overview?.total_simulations ?? 0}</div>
        </div>
        <div className="bg-surface border border-border rounded p-gutter-md">
          <div className="text-caption text-text-secondary">Completed</div>
          <div className="text-headline-sm font-headline text-risk-low-text">{overview?.completed_simulations ?? 0}</div>
        </div>
        <div className="bg-surface border border-border rounded p-gutter-md">
          <div className="text-caption text-text-secondary">Running</div>
          <div className="text-headline-sm font-headline text-primary">{overview?.running_simulations ?? 0}</div>
        </div>
        <div className="bg-surface border border-border rounded p-gutter-md">
          <div className="text-caption text-text-secondary">Failed</div>
          <div className="text-headline-sm font-headline text-risk-critical-text">{overview?.failed_simulations ?? 0}</div>
        </div>
        <div className="col-span-2 sm:col-span-4 lg:col-span-1 bg-surface border border-border rounded p-gutter-md">
          <div className="text-caption text-text-secondary">Recently Executed</div>
          <div className="text-body-sm font-medium text-text-primary truncate">
            {overview?.recently_executed?.[0]
              ? `${overview.recently_executed[0].name} (${overview.recently_executed[0].latest_risk_category || 'Done'})`
              : 'None yet'}
          </div>
        </div>
      </section>

      {/* Main Master-Detail Workspace */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-gutter-lg items-start">
        {/* Simulation List */}
        <section className="xl:col-span-5 bg-surface border border-border rounded p-gutter-md flex flex-col gap-gutter-md">
          <div className="flex flex-col gap-gutter-sm">
            <h2 className="font-title text-title-md text-text-primary">Saved Simulations</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-xs">
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name or ID..."
                className="sm:col-span-3 rounded-sm border border-border bg-surface text-text-primary px-gutter-sm py-gutter-xs text-body-sm"
              />
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter simulations by status"
                className="rounded-sm border border-border bg-surface text-text-primary px-gutter-xs py-gutter-xs text-caption"
              >
                <option value="all">All Statuses</option>
                <option value="draft">Draft</option>
                <option value="completed">Completed</option>
                <option value="running">Running</option>
                <option value="failed">Failed</option>
                {includeArchived && <option value="archived">Archived</option>}
              </select>
              <select
                value={scenarioFilter}
                onChange={(e) => setScenarioFilter(e.target.value)}
                aria-label="Filter simulations by scenario type"
                className="sm:col-span-2 rounded-sm border border-border bg-surface text-text-primary px-gutter-xs py-gutter-xs text-caption"
              >
                <option value="all">All Scenario Types</option>
                {scenarios.map((s) => (
                  <option key={s.scenario_type} value={s.scenario_type}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {listError && (
            <ErrorBanner message={listError instanceof Error ? listError.message : 'Failed loading simulations.'} />
          )}

          {listLoading ? (
            <LoadingPanel label="Loading saved simulations..." />
          ) : items.length === 0 ? (
            <div
              data-testid="simulations-empty-state"
              className="py-8 px-gutter-md text-center border border-dashed border-border rounded-sm flex flex-col items-center gap-gutter-sm text-text-secondary"
            >
              <FlaskConical className="w-7 h-7" />
              <p className="text-body-sm">
                No simulations match the current filters. Create a saved simulation to begin.
              </p>
              <button
                type="button"
                onClick={() => {
                  createMutation.reset()
                  setFormMode('create')
                  setEditingSim(null)
                  setFormModalOpen(true)
                }}
                className="inline-flex items-center gap-1 px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-caption font-label"
              >
                <Plus className="w-3.5 h-3.5" /> Create Simulation
              </button>
            </div>
          ) : (
            <div className="flex flex-col divide-y divide-border border border-border rounded-sm">
              {items.map((sim) => {
                const isSelected = sim.simulation_id === selectedSimId
                const ownerOrAdmin = canModify(sim)
                const isRunning = sim.execution_status === 'running' || (runMutation.isPending && runMutation.variables === sim.simulation_id)
                return (
                  <div
                    key={sim.simulation_id}
                    onClick={() => {
                      setSelectedSimId(sim.simulation_id)
                      setSelectedExecId(null)
                    }}
                    className={`p-gutter-sm cursor-pointer transition-colors flex flex-col gap-gutter-xs ${
                      isSelected ? 'bg-primary-container/20' : 'hover:bg-surface-secondary'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-gutter-xs">
                      <div className="min-w-0">
                        <div className="font-medium text-text-primary text-body-sm truncate">{sim.name}</div>
                        <div className="text-caption text-text-secondary flex flex-wrap gap-x-2">
                          <span className="font-mono">{sim.simulation_id}</span>
                          <span>· {sim.scenario_label}</span>
                        </div>
                      </div>
                      <StatusPill status={sim.execution_status} archived={sim.is_deleted} />
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-gutter-xs text-caption text-text-secondary">
                      <div className="flex flex-col">
                        <span>Created: {formatDateTimeIST(sim.created_at)}</span>
                        <span>Last Run: {sim.last_executed_at ? formatDateTimeIST(sim.last_executed_at) : 'Never executed'}</span>
                      </div>
                      {sim.latest_risk_category && sim.latest_risk_score !== null && sim.latest_risk_score !== undefined && (
                        <RiskBadge category={sim.latest_risk_category} score={sim.latest_risk_score} />
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-gutter-xs pt-1">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          setSelectedSimId(sim.simulation_id)
                          setSelectedExecId(null)
                        }}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded-sm border border-border bg-surface text-text-primary hover:bg-surface-secondary text-caption font-label"
                      >
                        <Eye className="w-3.5 h-3.5" /> View
                      </button>

                      {!sim.is_deleted ? (
                        <>
                          <button
                            type="button"
                            disabled={isRunning}
                            onClick={(e) => {
                              e.stopPropagation()
                              runMutation.mutate(sim.simulation_id)
                            }}
                            data-testid={`run-sim-btn-${sim.simulation_id}`}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-sm bg-primary text-on-primary hover:bg-primary-hover text-caption font-label disabled:opacity-60"
                          >
                            <Play className="w-3.5 h-3.5" /> {isRunning ? 'Running...' : 'Run'}
                          </button>

                          {ownerOrAdmin && (
                            <button
                              type="button"
                              disabled={isRunning}
                              aria-label={`Delete ${sim.name}`}
                              data-testid={`delete-sim-btn-${sim.simulation_id}`}
                              onClick={(e) => {
                                e.stopPropagation()
                                deleteMutation.reset()
                                setDeleteTarget(sim)
                              }}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-sm border border-border text-risk-critical-text hover:bg-risk-critical-bg text-caption font-label disabled:opacity-50"
                            >
                              <Trash2 className="w-3.5 h-3.5" /> Delete
                            </button>
                          )}
                        </>
                      ) : (
                        ownerOrAdmin && (
                          <button
                            type="button"
                            disabled={restoreMutation.isPending}
                            onClick={(e) => {
                              e.stopPropagation()
                              restoreMutation.mutate(sim.simulation_id)
                            }}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-sm border border-border text-primary hover:bg-primary-container/20 text-caption font-label"
                          >
                            <RotateCcw className="w-3.5 h-3.5" /> Restore
                          </button>
                        )
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>

        {/* Simulation Details */}
        <section className="xl:col-span-7 bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md min-w-0">
          {!selectedSimId ? (
            <div className="py-16 text-center flex flex-col items-center gap-gutter-sm text-text-secondary">
              <FlaskConical className="w-8 h-8" />
              <p className="text-body-md">
                Select a simulation from the list or click <strong>Create Simulation</strong> to configure an isolated synthetic scenario.
              </p>
            </div>
          ) : detailLoading ? (
            <LoadingPanel label="Loading simulation details..." />
          ) : detailError || !selectedSim ? (
            <ErrorBanner message={detailError instanceof Error ? detailError.message : 'Unable to load simulation details.'} />
          ) : (
            <>
              {/* Detail Header */}
              <header className="flex flex-wrap items-start justify-between gap-gutter-sm border-b border-border pb-gutter-sm">
                <div>
                  <div className="flex flex-wrap items-center gap-gutter-xs">
                    <h2 className="font-title text-title-md text-text-primary">{selectedSim.name}</h2>
                    <StatusPill status={selectedSim.execution_status} archived={selectedSim.is_deleted} />
                  </div>
                  <p className="text-caption text-text-secondary font-mono mt-0.5">
                    {selectedSim.simulation_id} · {selectedSim.scenario_label} · is_synthetic=true
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-gutter-xs">
                  {!selectedSim.is_deleted && (
                    <>
                      <button
                        type="button"
                        disabled={selectedSim.execution_status === 'running' || runMutation.isPending}
                        onClick={() => runMutation.mutate(selectedSim.simulation_id)}
                        data-testid="detail-run-simulation-btn"
                        className="inline-flex items-center gap-1 px-gutter-sm py-gutter-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover text-label-md font-label disabled:opacity-60"
                      >
                        <Play className="w-4 h-4" />
                        <span>{runMutation.isPending ? 'Executing...' : 'Run Simulation'}</span>
                      </button>
                      {canModify(selectedSim) && (
                        <>
                          <button
                            type="button"
                            disabled={selectedSim.execution_status === 'running'}
                            onClick={() => {
                              updateMutation.reset()
                              setFormMode('edit')
                              setEditingSim(selectedSim)
                              setFormModalOpen(true)
                            }}
                            className="inline-flex items-center gap-1 px-gutter-sm py-gutter-xs rounded-sm border border-border bg-surface text-text-primary hover:bg-surface-secondary text-label-md font-label"
                          >
                            <Edit3 className="w-4 h-4" /> Edit
                          </button>
                          <button
                            type="button"
                            disabled={selectedSim.execution_status === 'running'}
                            onClick={() => {
                              deleteMutation.reset()
                              setDeleteTarget(selectedSim)
                            }}
                            data-testid="detail-delete-simulation-btn"
                            className="inline-flex items-center gap-1 px-gutter-sm py-gutter-xs rounded-sm border border-border text-risk-critical-text hover:bg-risk-critical-bg text-label-md font-label"
                          >
                            <Trash2 className="w-4 h-4" /> Delete
                          </button>
                        </>
                      )}
                    </>
                  )}
                </div>
              </header>

              {/* Detail Tabs */}
              <nav aria-label="Simulation detail tabs" className="flex overflow-x-auto gap-1 border-b border-border pb-1">
                {DETAIL_TABS.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setActiveTab(t.id)}
                    className={`px-gutter-sm py-1.5 rounded-sm text-caption font-label whitespace-nowrap transition-colors ${
                      activeTab === t.id
                        ? 'bg-primary text-on-primary'
                        : 'text-text-secondary hover:text-text-primary hover:bg-surface-secondary'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </nav>

              {/* Tab 1: Overview */}
              {activeTab === 'overview' && (
                <div className="flex flex-col gap-gutter-md text-body-sm">
                  <p className="p-gutter-md rounded-sm bg-surface-secondary border border-border text-text-primary">
                    {selectedSim.description}
                  </p>
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md border border-border rounded-sm p-gutter-md">
                    <div>
                      <dt className="text-text-secondary">Created By</dt>
                      <dd className="text-text-primary font-medium">{selectedSim.created_by_name} ({selectedSim.created_by_id})</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Execution Count</dt>
                      <dd className="text-text-primary font-mono">{selectedSim.execution_count}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Created Timestamp</dt>
                      <dd className="text-text-primary">{formatDateTimeIST(selectedSim.created_at)}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Last Updated</dt>
                      <dd className="text-text-primary">{formatDateTimeIST(selectedSim.updated_at)}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Last Executed</dt>
                      <dd className="text-text-primary">{selectedSim.last_executed_at ? formatDateTimeIST(selectedSim.last_executed_at) : 'Not executed yet'}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Latest Risk Outcome</dt>
                      <dd>
                        {selectedSim.latest_risk_category && selectedSim.latest_risk_score != null ? (
                          <RiskBadge category={selectedSim.latest_risk_category} score={selectedSim.latest_risk_score} />
                        ) : (
                          <span className="text-text-secondary">Pending Execution</span>
                        )}
                      </dd>
                    </div>
                  </dl>
                  <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border text-caption text-text-secondary">
                    Isolated Sandbox Safeguard: Executing this simulation does not create or alter operational claims, customer records, orders, refunds, or email notifications.
                  </div>
                </div>
              )}

              {/* Tab 2: Scenario Configuration */}
              {activeTab === 'configuration' && (
                <div className="flex flex-col gap-gutter-md text-body-sm">
                  <dl className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md border border-border rounded-sm p-gutter-md">
                    <div>
                      <dt className="text-text-secondary">Scenario Type</dt>
                      <dd className="text-text-primary font-medium">{selectedSim.configuration.scenario_label}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Reason Category</dt>
                      <dd className="text-text-primary">{selectedSim.configuration.reason_category}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Synthetic Customer</dt>
                      <dd className="text-text-primary">{selectedSim.configuration.customer_name}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Product SKU &amp; Category</dt>
                      <dd className="text-text-primary">
                        {selectedSim.configuration.product_sku || 'Default'} · {selectedSim.configuration.product_category}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Configured Refund Amount</dt>
                      <dd className="text-text-primary font-mono">{formatINR(selectedSim.configuration.refund_amount_inr)}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Visual Evidence (AG-03)</dt>
                      <dd className="text-text-primary">{selectedSim.configuration.include_evidence ? 'Enabled' : 'Disabled (Not executed)'}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">90-Day Claim Count Input</dt>
                      <dd className="text-text-primary font-mono">{selectedSim.configuration.claims_90d}</dd>
                    </div>
                    <div>
                      <dt className="text-text-secondary">Flagged Account Links Input</dt>
                      <dd className="text-text-primary font-mono">{selectedSim.configuration.flagged_links}</dd>
                    </div>
                    <div className="sm:col-span-2">
                      <dt className="text-text-secondary">Scenario Narrative</dt>
                      <dd className="text-text-primary mt-1 p-gutter-sm rounded-sm bg-surface-secondary border border-border">
                        {selectedSim.configuration.reason_text}
                      </dd>
                    </div>
                  </dl>
                </div>
              )}

              {/* Tab 3: Execution Results */}
              {activeTab === 'results' && (
                !activeExecution ? (
                  <EmptyExecutionState onRun={() => runMutation.mutate(selectedSim.simulation_id)} disabled={selectedSim.is_deleted} />
                ) : activeExecution.status === 'failed' || !activeExecution.assessment ? (
                  <ErrorBanner message={activeExecution.error_message || activeExecution.summary} />
                ) : (
                  <div className="flex flex-col gap-gutter-md">
                    <div className="flex flex-wrap items-center justify-between gap-gutter-sm p-gutter-md rounded-sm bg-surface-secondary border border-border">
                      <div>
                        <div className="text-caption font-mono text-text-secondary">
                          Execution {activeExecution.execution_id} · {formatDateTimeIST(activeExecution.executed_at)}
                        </div>
                        <div className="text-body-md font-medium text-text-primary mt-0.5">{activeExecution.summary}</div>
                      </div>
                      <RiskBadge
                        category={activeExecution.assessment.risk_category}
                        score={activeExecution.assessment.composite_score}
                      />
                    </div>

                    <div className="w-full min-w-0 border border-border rounded-sm p-gutter-md bg-surface flex flex-col gap-gutter-sm">
                      <div className="flex flex-wrap items-center justify-between gap-gutter-xs">
                        <h3 className="text-label-md font-label text-text-primary">
                          Risk Factor Contribution Breakdown
                        </h3>
                        <span className="text-caption text-text-secondary">
                          Weighted contribution vs. maximum factor weight
                        </span>
                      </div>
                      {activeExecution.assessment.factors.length === 0 ? (
                        <div className="h-56 flex items-center justify-center text-body-sm text-text-secondary border border-dashed border-border rounded-sm">
                          No risk factor breakdown data returned for this execution.
                        </div>
                      ) : (
                        <div className="h-72 w-full min-w-0" data-testid="simulation-results-chart">
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart
                              key={isDark ? 'sim-chart-dark' : 'sim-chart-light'}
                              data={activeExecution.assessment.factors.map((f) => ({
                                name: f.factor_name.split(' ')[0],
                                fullName: f.factor_name,
                                Contribution: f.weighted_contribution,
                                MaxWeight: f.weight_percent,
                              }))}
                              margin={{ top: 12, right: 16, left: 0, bottom: 8 }}
                            >
                              <CartesianGrid
                                strokeDasharray="3 3"
                                stroke={chartTheme.gridStroke}
                                vertical={false}
                              />
                              <XAxis
                                dataKey="name"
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
                                labelFormatter={(_label, payload) =>
                                  String(payload?.[0]?.payload?.fullName || _label)
                                }
                              />
                              <Legend
                                wrapperStyle={{
                                  fontSize: '12px',
                                  color: chartTheme.legendTextColor,
                                  paddingTop: '8px',
                                }}
                              />
                              <Bar
                                dataKey="Contribution"
                                name="Weighted Contribution"
                                fill={chartTheme.seriesPrimary}
                                radius={[4, 4, 0, 0]}
                              />
                              <Bar
                                dataKey="MaxWeight"
                                name="Max Factor Weight"
                                fill={chartTheme.seriesComparison}
                                radius={[4, 4, 0, 0]}
                              />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      )}
                    </div>
                  </div>
                )
              )}

              {/* Tab 4: Agent Findings */}
              {activeTab === 'agents' && (
                !activeExecution ? (
                  <EmptyExecutionState onRun={() => runMutation.mutate(selectedSim.simulation_id)} disabled={selectedSim.is_deleted} />
                ) : (
                  <div className="flex flex-col gap-gutter-sm">
                    {(activeExecution.agent_breakdown || []).map((ag) => (
                      <div key={ag.agent_code} className="p-gutter-md rounded-sm border border-border bg-surface-secondary flex flex-col gap-1 text-body-sm">
                        <div className="flex flex-wrap items-center justify-between gap-gutter-xs">
                          <div className="font-label text-text-primary">
                            <span className="font-mono text-primary mr-2">{ag.agent_code}</span>
                            {ag.agent_name}
                          </div>
                          <span className="px-2 py-0.5 rounded-sm text-caption font-label border border-border bg-surface text-text-primary">
                            {ag.status === 'not_executed' ? 'Not executed' : `Status: ${ag.status}`}
                          </span>
                        </div>
                        <div className="text-caption text-text-secondary">
                          <strong>Investigated:</strong> {ag.investigated}
                        </div>
                        {ag.status === 'not_executed' ? (
                          <div className="text-caption italic text-text-secondary">
                            Not executed — no findings generated.
                          </div>
                        ) : (
                          <ul className="list-disc pl-5 text-caption text-text-primary">
                            {ag.findings.map((f, i) => (
                              <li key={i}>{f}</li>
                            ))}
                          </ul>
                        )}
                        <div className="text-caption text-text-secondary">
                          <strong>Why it matters:</strong> {ag.why_it_matters}
                        </div>
                      </div>
                    ))}
                  </div>
                )
              )}

              {/* Tab 5: Risk Breakdown */}
              {activeTab === 'risk' && (
                !activeExecution || !activeExecution.assessment ? (
                  <EmptyExecutionState onRun={() => runMutation.mutate(selectedSim.simulation_id)} disabled={selectedSim.is_deleted} />
                ) : (
                  <div className="flex flex-col gap-gutter-md text-body-sm">
                    <div className="p-gutter-md rounded-sm bg-surface-secondary border border-border flex flex-wrap items-center justify-between gap-gutter-sm">
                      <div>
                        <div className="font-label text-text-primary">Critical / Guardrail Assessment</div>
                        <div className="text-caption text-text-secondary">{activeExecution.assessment.critical_rule_applied}</div>
                      </div>
                      <RiskBadge
                        category={activeExecution.assessment.risk_category}
                        score={activeExecution.assessment.composite_score}
                      />
                    </div>
                    {activeExecution.assessment.factors.map((f) => (
                      <div key={f.factor_key} className="p-gutter-sm border border-border rounded-sm flex justify-between gap-gutter-md">
                        <div>
                          <div className="font-medium text-text-primary">
                            {f.factor_name} ({f.weight_percent}%) · Raw {f.is_missing ? 'N/A' : `${f.raw_factor_score}/100`}
                          </div>
                          <div className="text-text-secondary">{f.evidence_summary}</div>
                        </div>
                        <span className="font-mono text-text-primary shrink-0">
                          {f.is_missing ? 'Missing (0)' : `${f.weighted_contribution} / ${f.weight_percent}`}
                        </span>
                      </div>
                    ))}
                  </div>
                )
              )}

              {/* Tab 6: Explanation & Justification */}
              {activeTab === 'explanation' && (
                !activeExecution || !activeExecution.explanation_justification ? (
                  <EmptyExecutionState onRun={() => runMutation.mutate(selectedSim.simulation_id)} disabled={selectedSim.is_deleted} />
                ) : (
                  <SimulationExplanationTab explanation={activeExecution.explanation_justification} />
                )
              )}

              {/* Tab 7: Execution History */}
              {activeTab === 'history' && (
                execHistory.length === 0 ? (
                  <EmptyExecutionState onRun={() => runMutation.mutate(selectedSim.simulation_id)} disabled={selectedSim.is_deleted} />
                ) : (
                  <div className="flex flex-col divide-y divide-border border border-border rounded-sm text-body-sm">
                    {execHistory.map((ex) => (
                      <div
                        key={ex.execution_id}
                        className={`p-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm ${
                          activeExecution?.execution_id === ex.execution_id ? 'bg-primary-container/20' : ''
                        }`}
                      >
                        <div>
                          <div className="font-mono text-text-primary flex items-center gap-gutter-xs">
                            <History className="w-3.5 h-3.5 text-primary" />
                            <span>{ex.execution_id}</span>
                            <StatusPill status={ex.status} />
                          </div>
                          <div className="text-caption text-text-secondary flex items-center gap-1 mt-0.5">
                            <Clock className="w-3 h-3" />
                            <span>{formatDateTimeIST(ex.executed_at)} · Source: {ex.generation_metadata?.explanation_source || 'deterministic'}</span>
                          </div>
                        </div>
                        <div className="flex items-center gap-gutter-sm">
                          {ex.assessment && (
                            <RiskBadge category={ex.assessment.risk_category} score={ex.assessment.composite_score} />
                          )}
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedExecId(ex.execution_id)
                              setActiveTab('explanation')
                            }}
                            className="px-2 py-1 rounded-sm border border-border bg-surface text-text-primary hover:bg-surface-secondary text-caption font-label"
                          >
                            Inspect Stored Run
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )
              )}
            </>
          )}
        </section>
      </div>

      <SimulationFormModal
        open={formModalOpen}
        mode={formMode}
        scenarios={scenarios}
        products={products}
        initialSimulation={editingSim}
        isSubmitting={createMutation.isPending || updateMutation.isPending}
        apiError={
          (createMutation.error instanceof Error ? createMutation.error.message : null) ||
          (updateMutation.error instanceof Error ? updateMutation.error.message : null)
        }
        onClose={() => {
          setFormModalOpen(false)
          setEditingSim(null)
        }}
        onSubmit={(payload) => {
          if (formMode === 'edit' && editingSim) {
            updateMutation.mutate({ simId: editingSim.simulation_id, payload })
          } else {
            createMutation.mutate(payload)
          }
        }}
      />

      <SimulationDeleteModal
        simulation={deleteTarget}
        isDeleting={deleteMutation.isPending}
        error={deleteMutation.error instanceof Error ? deleteMutation.error.message : null}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) {
            deleteMutation.mutate(deleteTarget.simulation_id)
          }
        }}
      />
    </div>
  )
}

function EmptyExecutionState({ onRun, disabled }: { onRun: () => void; disabled: boolean }) {
  return (
    <div className="py-10 text-center border border-dashed border-border rounded-sm flex flex-col items-center gap-gutter-sm text-text-secondary">
      <FlaskConical className="w-7 h-7" />
      <p className="text-body-sm">No execution results recorded yet for this simulation.</p>
      {!disabled && (
        <button
          type="button"
          onClick={onRun}
          className="inline-flex items-center gap-1 px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-caption font-label"
        >
          <Play className="w-3.5 h-3.5" /> Run Simulation Now
        </button>
      )}
    </div>
  )
}
