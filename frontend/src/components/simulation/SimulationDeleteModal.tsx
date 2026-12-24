import { AlertTriangle, X } from 'lucide-react'
import { ErrorBanner } from '@/components/RiskBadge'
import type { SavedSimulation } from '@/types/api'

interface SimulationDeleteModalProps {
  simulation: SavedSimulation | null
  isDeleting: boolean
  error: string | null
  onCancel: () => void
  onConfirm: () => void
}

export function SimulationDeleteModal({
  simulation,
  isDeleting,
  error,
  onCancel,
  onConfirm,
}: SimulationDeleteModalProps) {
  if (!simulation) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-gutter-md"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sim-delete-title"
    >
      <div className="w-full max-w-md bg-surface border border-border rounded shadow-xl p-gutter-lg flex flex-col gap-gutter-md">
        <header className="flex items-start justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <div className="p-gutter-xs rounded-sm bg-risk-critical-bg text-risk-critical-text">
              <AlertTriangle className="w-5 h-5" />
            </div>
            <div>
              <h2 id="sim-delete-title" className="font-title text-title-md text-text-primary">
                Delete Simulation
              </h2>
              <p className="text-caption font-mono text-text-secondary">{simulation.simulation_id}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            aria-label="Cancel delete simulation"
            className="p-gutter-xs rounded-sm text-text-secondary hover:text-text-primary hover:bg-surface-secondary"
          >
            <X className="w-4 h-4" />
          </button>
        </header>

        <div className="text-body-sm text-text-primary flex flex-col gap-gutter-xs">
          <p>
            You are about to archive simulation <strong>{simulation.name}</strong> ({simulation.scenario_label}).
          </p>
          <ul className="list-disc pl-5 text-text-secondary space-y-1">
            <li>The simulation will be removed from the active Simulation Lab list and can no longer be executed while archived.</li>
            <li>All stored execution history ({simulation.execution_count} run{simulation.execution_count === 1 ? '' : 's'}) and synthetic audit records remain safely preserved.</li>
            <li>Real production claims, customers, orders, evidence, and operational audit logs are never modified or deleted.</li>
          </ul>
        </div>

        {error && <ErrorBanner message={error} />}

        <footer className="flex justify-end gap-gutter-sm border-t border-border pt-gutter-md">
          <button
            type="button"
            disabled={isDeleting}
            onClick={onCancel}
            data-testid="cancel-delete-sim-btn"
            className="px-gutter-md py-gutter-xs rounded-sm border border-border text-text-primary hover:bg-surface-secondary text-label-md font-label"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={isDeleting}
            onClick={onConfirm}
            data-testid="confirm-delete-sim-btn"
            className="px-gutter-md py-gutter-xs rounded-sm bg-risk-critical-text text-white hover:opacity-90 text-label-md font-label disabled:opacity-60"
          >
            {isDeleting ? 'Deleting...' : 'Confirm Delete'}
          </button>
        </footer>
      </div>
    </div>
  )
}
