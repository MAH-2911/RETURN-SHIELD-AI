import { useCallback, useEffect, useState } from 'react'
import { QueryClient, useQueryClient } from '@tanstack/react-query'
import { getApiBase, getStoredToken } from '@/api/client'
import { useAuth } from '@/context/AuthContext'

export type SyncConnectionState = 'live' | 'polling' | 'offline'

export function invalidateAllWorkflowQueries(queryClient: QueryClient, claimId?: string) {
  const keys: unknown[][] = [
    ['claims'],
    ['claims-selector'],
    ['claims-select'],
    ['claims-report-select'],
    ['dashboard'],
    ['behavioral-analytics'],
    ['risk-intelligence'],
    ['supervisor-reviews'],
    ['delivery-assigned-claims'],
    ['notifications'],
    ['audit-logs'],
    ['bulk-import-history'],
    ['customers-lookup'],
    ['orders-lookup'],
  ]
  if (claimId) {
    keys.push(['claim', claimId])
    keys.push(['claim-detail', claimId])
    keys.push(['supervisor-dossier', claimId])
    keys.push(['delivery-claim-detail', claimId])
    keys.push(['report', claimId])
  } else {
    keys.push(['claim'])
    keys.push(['claim-detail'])
    keys.push(['supervisor-dossier'])
    keys.push(['delivery-claim-detail'])
    keys.push(['report'])
  }
  for (const queryKey of keys) {
    queryClient.invalidateQueries({ queryKey })
  }
}

export function useRealtimeSync() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [lastSyncedAt, setLastSyncedAt] = useState<string>(() => new Date().toISOString())
  const [connectionState, setConnectionState] = useState<SyncConnectionState>(() =>
    typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'polling'
  )

  const syncNow = useCallback(
    (claimId?: string) => {
      invalidateAllWorkflowQueries(queryClient, claimId)
      setLastSyncedAt(new Date().toISOString())
    },
    [queryClient]
  )

  useEffect(() => {
    const handleOnline = () => {
      setConnectionState('live')
      syncNow()
    }
    const handleOffline = () => {
      setConnectionState('offline')
    }
    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        syncNow()
      }
    }

    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    window.addEventListener('focus', handleVisibility)
    document.addEventListener('visibilitychange', handleVisibility)

    return () => {
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
      window.removeEventListener('focus', handleVisibility)
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [syncNow])

  useEffect(() => {
    const token = getStoredToken()
    if (!user || !token || typeof EventSource === 'undefined') {
      return
    }
    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      setConnectionState('offline')
      return
    }

    const url = `${getApiBase()}/events/stream?token=${encodeURIComponent(token)}`
    let es: EventSource | null = null
    try {
      es = new EventSource(url)
      es.addEventListener('connected', () => {
        setConnectionState('live')
        setLastSyncedAt(new Date().toISOString())
      })
      es.addEventListener('workflow_update', (ev: MessageEvent) => {
        setConnectionState('live')
        let claimId: string | undefined
        try {
          const parsed = JSON.parse(String(ev.data || '{}'))
          if (parsed?.claim_id) claimId = String(parsed.claim_id)
        } catch {
          // ignore malformed payload
        }
        syncNow(claimId)
      })
      es.onerror = () => {
        setConnectionState(typeof navigator !== 'undefined' && !navigator.onLine ? 'offline' : 'polling')
      }
    } catch {
      setConnectionState('polling')
    }

    return () => {
      if (es) es.close()
    }
  }, [user, syncNow])

  return { lastSyncedAt, connectionState, syncNow }
}
