import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import cytoscape from 'cytoscape'
import { Maximize2, ZoomIn, ZoomOut } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { useTheme } from '@/context/ThemeContext'

interface GraphNodeData {
  id: string
  label: string
  node_type: string
  title: string
  detail: string
  risk_tag: string
  degree: number
  cluster_id: string
}

interface GraphResponse {
  nodes: Array<{ data: GraphNodeData }>
  edges: Array<{ data: { id: string; source: string; target: string; relation_type: string } }>
  node_count: number
  edge_count: number
  total_clusters?: number
  total_customers?: number
  suspicious_clusters: Array<{
    cluster_id: string
    cluster_label?: string
    primary_customer_id?: string
    node_count: number
    customer_count?: number
    entity_count?: number
    edge_count?: number
    customer_ids: string[]
    flagged_accounts: string[]
    shared_devices: string[]
    shared_ips: string[]
    shared_addresses?: string[]
    qualification_reason?: string
    note: string
  }>
  guardrail_note: string
}

const LIGHT_NODE_COLORS: Record<string, string> = {
  customer: '#6366F1',
  flagged_customer: '#DC2626',
  device: '#EA580C',
  claim: '#D97706',
  order: '#16A34A',
  ip: '#0D9488',
  address: '#64748B',
}

const DARK_NODE_COLORS: Record<string, string> = {
  customer: '#8B7CF6',
  flagged_customer: '#EF4444',
  device: '#F97316',
  claim: '#F59E0B',
  order: '#22C55E',
  ip: '#14B8A6',
  address: '#94A3B8',
}

export function FraudNetworkPage() {
  const { isDark } = useTheme()
  const NODE_COLORS = isDark ? DARK_NODE_COLORS : LIGHT_NODE_COLORS
  const [searchParams] = useSearchParams()
  const [customerFocus, setCustomerFocus] = useState(searchParams.get('customer') || '')
  const [relationFilter, setRelationFilter] = useState('ALL')
  const [searchNode, setSearchNode] = useState('')
  const [clusterQuery, setClusterQuery] = useState('')
  const [selectedNode, setSelectedNode] = useState<GraphNodeData | null>(null)
  const [selectedEdge, setSelectedEdge] = useState<{ source: string; target: string; relation_type: string } | null>(null)

  const containerRef = useRef<HTMLDivElement | null>(null)
  const cyRef = useRef<cytoscape.Core | null>(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['fraud-graph', customerFocus, relationFilter, searchNode],
    queryFn: () => {
      const qs = new URLSearchParams()
      if (customerFocus && !searchNode.trim()) qs.set('customer_id', customerFocus)
      if (relationFilter !== 'ALL') qs.set('relation_type', relationFilter)
      if (searchNode.trim()) qs.set('search', searchNode.trim())
      return apiFetch<GraphResponse>(`/graph?${qs.toString()}`)
    },
  })

  useEffect(() => {
    if (!containerRef.current || !data) return
    let cy: cytoscape.Core | null = null
    try {
      cy = cytoscape({
        container: containerRef.current,
        elements: [...data.nodes, ...data.edges],
        style: [
          {
            selector: 'node',
            style: {
              label: 'data(label)',
              'background-color': (ele) => NODE_COLORS[ele.data('node_type')] || (isDark ? '#8B7CF6' : '#6366F1'),
              color: isDark ? '#F1F5F9' : '#172033',
              'font-size': '10px',
              'font-family': 'Spline Sans Mono, monospace',
              'text-valign': 'bottom',
              'text-margin-y': 5,
              'border-width': 2,
              'border-color': isDark ? '#0B1420' : '#FFFFFF',
              width: 32,
              height: 32,
            },
          },
          {
            selector: 'node[node_type="claim"], node[node_type="order"]',
            style: { shape: 'round-rectangle' },
          },
          {
            selector: 'edge',
            style: {
              width: 2,
              'line-color': isDark ? '#384B66' : '#CBD5E1',
              'target-arrow-color': isDark ? '#384B66' : '#CBD5E1',
              'curve-style': 'bezier',
              label: 'data(relation_type)',
              'font-size': '9px',
              color: isDark ? '#94A3B8' : '#64748B',
              'text-rotation': 'autorotate',
            },
          },
          {
            selector: 'edge[relation_type="SHARED_DEVICE"]',
            style: { 'line-color': isDark ? '#F97316' : '#EA580C', width: 2.5 },
          },
          {
            selector: ':selected',
            style: { 'border-width': 3, 'border-color': isDark ? '#F1F5F9' : '#172033' },
          },
        ],
        layout: { name: 'cose', animate: false, padding: 30 },
      })
    } catch {
      return
    }

    cy.on('tap', 'node', (evt) => {
      setSelectedEdge(null)
      setSelectedNode(evt.target.data() as GraphNodeData)
    })
    cy.on('tap', 'edge', (evt) => {
      setSelectedNode(null)
      setSelectedEdge(evt.target.data())
    })

    cyRef.current = cy
    if (data.nodes.length > 0) {
      setSelectedNode(data.nodes[0].data)
    }

    return () => {
      cy?.destroy()
      cyRef.current = null
    }
  }, [data, isDark, NODE_COLORS])

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Fraud Network Graph</h1>
          <p className="font-body text-body-md text-text-secondary">
            Cytoscape.js &amp; NetworkX entity link analysis across customers, devices, IPs, orders, claims, and addresses.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-gutter-sm">
          <input
            type="search"
            value={searchNode}
            onChange={(e) => setSearchNode(e.target.value)}
            placeholder="Search node ID (e.g. DEV-44109)"
            className="w-56 rounded-sm border-border bg-surface text-body-sm py-gutter-xs px-gutter-md"
          />
          <input
            aria-label="Filter qualifying clusters"
            type="text"
            placeholder="Filter clusters (CUST, DEV, IP)..."
            value={clusterQuery}
            onChange={(e) => setClusterQuery(e.target.value)}
            className="rounded-sm border-border bg-surface text-body-sm py-gutter-xs px-gutter-sm min-w-[200px]"
          />
          <select
            aria-label="Customer cluster"
            value={customerFocus}
            onChange={(e) => {
              setSearchNode('')
              setCustomerFocus(e.target.value)
            }}
            className="rounded-sm border-border bg-surface text-body-sm py-gutter-xs px-gutter-md max-w-[360px]"
          >
            <option value="">
              All Qualifying Clusters ({data?.total_clusters ?? (data?.suspicious_clusters?.length || 0)})
            </option>
            {(data?.suspicious_clusters || [])
              .filter((cl) => {
                const q = clusterQuery.trim().toLowerCase()
                if (!q) return true
                const hay = [
                  cl.cluster_id,
                  cl.cluster_label || '',
                  cl.qualification_reason || '',
                  ...(cl.customer_ids || []),
                  ...(cl.shared_devices || []),
                  ...(cl.shared_ips || []),
                ]
                  .join(' ')
                  .toLowerCase()
                return hay.includes(q)
              })
              .map((cl) => {
                const val = cl.primary_customer_id || cl.customer_ids[0] || cl.cluster_id
                const custCnt = cl.customer_count ?? cl.customer_ids.length
                const entCnt = cl.entity_count ?? Math.max(0, cl.node_count - custCnt)
                return (
                  <option key={cl.cluster_id} value={val}>
                    {cl.cluster_id}: {cl.cluster_label || cl.customer_ids.join(', ')} ({custCnt} custs · {entCnt} entities)
                  </option>
                )
              })}
          </select>
          <select
            aria-label="Relationship filter"
            value={relationFilter}
            onChange={(e) => setRelationFilter(e.target.value)}
            className="rounded-sm border-border bg-surface text-body-sm py-gutter-xs px-gutter-md"
          >
            <option value="ALL">All Relationships</option>
            <option value="SHARED_DEVICE">Shared Device</option>
            <option value="SHARED_IP">Shared IP</option>
            <option value="SHARED_ADDRESS">Shared Address</option>
            <option value="FILED_CLAIM">Filed Claim</option>
          </select>
        </div>
      </div>

      {data?.guardrail_note && (
        <div role="note" className="p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm text-text-secondary">
          <strong className="text-text-primary">Evidentiary Safeguard:</strong> {data.guardrail_note}
        </div>
      )}

      {isLoading ? (
        <LoadingPanel label="Computing NetworkX entity clusters..." />
      ) : error ? (
        <ErrorBanner message={error instanceof Error ? error.message : 'Failed to load graph'} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
          <section className="lg:col-span-8 bg-surface border border-border rounded flex flex-col overflow-hidden">
            <header className="px-gutter-lg py-gutter-sm border-b border-border bg-surface-secondary flex items-center justify-between">
              <div className="flex items-center gap-gutter-md text-body-sm">
                <span className="font-medium text-text-primary">
                  {customerFocus ? `Focused on ${customerFocus}` : 'Full Network Graph'}
                </span>
                <span className="text-text-secondary tabular-nums">
                  {data?.node_count || 0} nodes · {data?.edge_count || 0} edges
                </span>
              </div>
              <div className="flex items-center gap-gutter-xs">
                <button
                  type="button"
                  onClick={() => cyRef.current?.zoom((cyRef.current.zoom() || 1) * 1.2)}
                  className="p-gutter-xs rounded-xs border border-border bg-surface hover:bg-surface-secondary"
                  aria-label="Zoom in"
                >
                  <ZoomIn className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => cyRef.current?.zoom((cyRef.current.zoom() || 1) * 0.8)}
                  className="p-gutter-xs rounded-xs border border-border bg-surface hover:bg-surface-secondary"
                  aria-label="Zoom out"
                >
                  <ZoomOut className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => cyRef.current?.fit(undefined, 30)}
                  className="p-gutter-xs rounded-xs border border-border bg-surface hover:bg-surface-secondary"
                  aria-label="Reset view"
                >
                  <Maximize2 className="w-4 h-4" />
                </button>
              </div>
            </header>

            <div ref={containerRef} className="w-full h-[460px] bg-background" />

            <footer className="px-gutter-lg py-gutter-sm border-t border-border bg-surface flex flex-wrap items-center gap-gutter-lg text-body-sm text-text-secondary">
              <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-primary" />Customer</span>
              <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-risk-critical" />Flagged Account</span>
              <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-risk-high" />Device</span>
              <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-xs bg-risk-medium" />Claim</span>
              <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-xs bg-risk-low" />Order</span>
              <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-text-secondary" />IP / Address</span>
            </footer>
          </section>

          <aside className="lg:col-span-4 bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-lg">
            {selectedNode ? (
              <>
                <header className="border-b border-border pb-gutter-sm flex items-center justify-between">
                  <div>
                    <h2 className="font-title text-title-md text-text-primary font-mono">{selectedNode.label}</h2>
                    <p className="font-body text-body-sm text-text-secondary capitalize">
                      {selectedNode.node_type.replace('_', ' ')} · {selectedNode.cluster_id}
                    </p>
                  </div>
                  <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-secondary border border-border text-label-sm font-label">
                    Degree {selectedNode.degree}
                  </span>
                </header>
                <p className="font-body text-body-md text-text-primary">{selectedNode.detail || selectedNode.title}</p>
                <div className="text-body-sm text-text-secondary">
                  <strong className="text-text-primary">Tag:</strong> {selectedNode.risk_tag}
                </div>
              </>
            ) : selectedEdge ? (
              <>
                <header className="border-b border-border pb-gutter-sm">
                  <h2 className="font-title text-title-md text-text-primary font-mono">{selectedEdge.relation_type}</h2>
                  <p className="font-body text-body-sm text-text-secondary">
                    {selectedEdge.source} ↔ {selectedEdge.target}
                  </p>
                </header>
                <p className="font-body text-body-sm text-text-secondary">
                  Relational link computed from MongoDB entity records. Shared identifiers require corroborating behavioral or physical evidence.
                </p>
              </>
            ) : (
              <p className="text-body-sm text-text-secondary">Click any node or edge to inspect details.</p>
            )}

            <div className="flex flex-col gap-gutter-sm border-t border-border pt-gutter-md">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-label text-label-md text-text-primary">
                  Qualifying Customer Clusters
                </h3>
                <span className="font-mono text-mono-sm text-text-secondary" data-testid="total-clusters-count">
                  {data?.total_clusters ?? (data?.suspicious_clusters?.length || 0)} total
                </span>
              </div>
              {(() => {
                const q = clusterQuery.trim().toLowerCase()
                const filtered = (data?.suspicious_clusters || []).filter((cl) => {
                  if (!q) return true
                  return [
                    cl.cluster_id,
                    cl.cluster_label || '',
                    cl.qualification_reason || '',
                    ...(cl.customer_ids || []),
                    ...(cl.shared_devices || []),
                    ...(cl.shared_ips || []),
                  ]
                    .join(' ')
                    .toLowerCase()
                    .includes(q)
                })
                if (filtered.length === 0) {
                  return (
                    <p className="text-body-sm text-text-secondary">
                      {q
                        ? 'No qualifying clusters match the current search filter.'
                        : 'No multi-account or high-risk clusters currently qualify in this dataset.'}
                    </p>
                  )
                }
                return filtered.map((cl) => {
                  const targetFocus = cl.primary_customer_id || cl.customer_ids[0] || cl.cluster_id
                  const custCnt = cl.customer_count ?? cl.customer_ids.length
                  const entCnt = cl.entity_count ?? Math.max(0, cl.node_count - custCnt)
                  const isActive = customerFocus === targetFocus || cl.customer_ids.includes(customerFocus)
                  return (
                    <button
                      key={cl.cluster_id}
                      type="button"
                      onClick={() => {
                        setSearchNode('')
                        setCustomerFocus(targetFocus)
                      }}
                      className={`p-gutter-sm rounded-sm border text-left text-body-sm hover:bg-surface-hover ${
                        isActive ? 'bg-primary-container/60 border-primary' : 'bg-surface-secondary border-border'
                      }`}
                    >
                      <div className="flex justify-between font-medium text-text-primary">
                        <span>{cl.cluster_id}</span>
                        <span className="font-mono text-mono-sm">
                          {custCnt} custs · {entCnt} entities
                        </span>
                      </div>
                      <div className="text-text-secondary mt-0.5">
                        Accounts: {cl.customer_ids.join(', ')}
                      </div>
                      {cl.qualification_reason ? (
                        <div className="text-[11px] text-text-secondary mt-0.5">
                          {cl.qualification_reason}
                        </div>
                      ) : null}
                    </button>
                  )
                })
              })()}
            </div>

            <Link
              to="/workstation/CLM-2085"
              className="mt-auto w-full text-center px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-lg font-label hover:bg-primary-hover"
            >
              Return to Investigation Workstation
            </Link>
          </aside>
        </div>
      )}
    </>
  )
}
