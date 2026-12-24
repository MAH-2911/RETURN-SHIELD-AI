import React, { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpDown, Download, FileSpreadsheet, Plus, Search, UserPlus, X } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { BulkImportModal } from '@/components/BulkImportModal'
import { ErrorBanner, LoadingPanel, RiskBadge, StatusBadge } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { invalidateAllWorkflowQueries } from '@/hooks/useRealtimeSync'
import { formatDateDDMMMYYYY, formatINR } from '@/utils/format'
import type { ReturnClaim } from '@/types/api'

interface ClaimsListResponse {
  items: ReturnClaim[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export function ReturnClaimsPage() {
  const { user } = useAuth()
  const [searchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const isAdmin = user?.role === 'admin' || user?.role === 'System Administrator'
  const isAnalyst = user?.role === 'Fraud Analyst' || user?.role === 'Senior Fraud Analyst'

  const [search, setSearch] = useState(searchParams.get('search') || '')
  const [riskFilter, setRiskFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [sortBy, setSortBy] = useState('created_at')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [page, setPage] = useState(1)
  const [showCreateClaim, setShowCreateClaim] = useState(false)
  const [showCreateCustomerOrder, setShowCreateCustomerOrder] = useState(false)
  const [showBulkImport, setShowBulkImport] = useState(false)

  // New Claim form state
  const [customerId, setCustomerId] = useState('CUST-1048')
  const [orderId, setOrderId] = useState('ORD-9041')
  const [reasonCategory, setReasonCategory] = useState('Damaged in Transit')
  const [reasonText, setReasonText] = useState('')
  const [refundAmount, setRefundAmount] = useState('4999')
  const [inboundWeight, setInboundWeight] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [assignWarning, setAssignWarning] = useState<string | null>(null)

  // Quick Customer + Order state
  const [newCustName, setNewCustName] = useState('')
  const [newCustEmail, setNewCustEmail] = useState('')
  const [newCustCity, setNewCustCity] = useState('Pune')
  const [newCustPin, setNewCustPin] = useState('411038')
  const [newOrderSku, setNewOrderSku] = useState('WH-400BLK')
  const [custOrderStatus, setCustOrderStatus] = useState<string | null>(null)

  useEffect(() => {
    const q = searchParams.get('search')
    if (q !== null) setSearch(q)
  }, [searchParams])

  const { data, isLoading, error } = useQuery({
    queryKey: ['claims', search, riskFilter, statusFilter, sortBy, sortDir, page],
    queryFn: () => {
      const qs = new URLSearchParams({
        page: String(page),
        page_size: '8',
        sort_by: sortBy,
        sort_dir: sortDir,
      })
      if (search.trim()) qs.set('search', search.trim())
      if (riskFilter !== 'all') qs.set('risk_category', riskFilter)
      if (statusFilter !== 'all') qs.set('status', statusFilter)
      return apiFetch<ClaimsListResponse>(`/claims?${qs.toString()}`)
    },
    refetchInterval: 15000,
  })

  const { data: customersData } = useQuery({
    queryKey: ['customers-lookup'],
    queryFn: () => apiFetch<{ items: Array<{ customer_id: string; full_name: string }> }>('/customers?limit=100'),
  })

  const { data: ordersData } = useQuery({
    queryKey: ['orders-lookup'],
    queryFn: () => apiFetch<{ items: Array<{ order_id: string; customer_id: string; sku: string; order_value_inr: number }> }>('/orders?limit=100'),
  })

  const { data: productsData } = useQuery({
    queryKey: ['products-lookup'],
    queryFn: () => apiFetch<{ items: Array<{ sku: string; name: string; price_inr: number }> }>('/products'),
  })

  const createClaimMutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      apiFetch<ReturnClaim & { assignment_warning?: string; delivery_agent_name?: string }>('/claims', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: (created) => {
      invalidateAllWorkflowQueries(queryClient, created.claim_id)
      setShowCreateClaim(false)
      setReasonText('')
      setFormError(null)
      setAssignWarning(
        created.assignment_warning ||
          (created.assigned_delivery_agent_id
            ? `Claim ${created.claim_id} created and automatically assigned to Delivery Agent ${created.delivery_agent_name || created.assigned_delivery_agent_id}.`
            : null)
      )
    },
    onError: (err) => setFormError(err instanceof Error ? err.message : 'Failed to create claim'),
  })

  const adminAssignMutation = useMutation({
    mutationFn: (claimId: string) =>
      apiFetch(`/claims/${claimId}/assign-delivery-agent`, {
        method: 'POST',
        body: JSON.stringify({ reason: 'Admin assignment recovery for pending/ineligible claim.' }),
      }),
    onSuccess: () => {
      invalidateAllWorkflowQueries(queryClient)
      setAssignWarning('Eligible Delivery Agent assigned safely.')
    },
    onError: (err) => setAssignWarning(err instanceof Error ? err.message : 'Auto-assignment failed'),
  })

  const handleCreateClaim = (e: React.FormEvent) => {
    e.preventDefault()
    setFormError(null)
    createClaimMutation.mutate({
      customer_id: customerId.trim(),
      order_id: orderId.trim(),
      return_reason_category: reasonCategory,
      return_reason_text: reasonText.trim(),
      refund_amount_inr: Number(refundAmount),
      courier_inbound_weight_grams: inboundWeight ? Number(inboundWeight) : null,
      is_synthetic: true,
    })
  }

  const handleQuickCustomerAndOrder = async (e: React.FormEvent) => {
    e.preventDefault()
    setCustOrderStatus(null)
    try {
      const cust = await apiFetch<{ customer_id: string }>('/customers', {
        method: 'POST',
        body: JSON.stringify({
          full_name: newCustName,
          email: newCustEmail,
          city: newCustCity,
          pin_code: newCustPin,
          address_line: `${newCustCity} Main Road`,
          device_ids: ['DEV-NEW-01'],
          ip_addresses: ['103.55.12.10'],
          is_synthetic: true,
        }),
      })
      const prod = productsData?.items.find((p) => p.sku === newOrderSku)
      const ord = await apiFetch<{ order_id: string; order_value_inr: number }>('/orders', {
        method: 'POST',
        body: JSON.stringify({
          customer_id: cust.customer_id,
          sku: newOrderSku,
          order_value_inr: prod?.price_inr || 4999,
          payment_method: 'UPI',
          shipping_city: newCustCity,
          shipping_pin: newCustPin,
          is_synthetic: true,
        }),
      })
      queryClient.invalidateQueries({ queryKey: ['customers-lookup'] })
      queryClient.invalidateQueries({ queryKey: ['orders-lookup'] })
      setCustomerId(cust.customer_id)
      setOrderId(ord.order_id)
      setRefundAmount(String(ord.order_value_inr))
      setCustOrderStatus(`Created ${cust.customer_id} & Order ${ord.order_id}`)
      setShowCreateCustomerOrder(false)
      setShowCreateClaim(true)
    } catch (err) {
      setCustOrderStatus(err instanceof Error ? err.message : 'Failed to create customer/order')
    }
  }

  const exportCsv = () => {
    if (!data?.items?.length) return
    const header = 'Claim ID,Customer ID,Order ID,Product,Reason,Date,Refund INR,Score,Risk,Status\n'
    const rows = data.items
      .map((c) =>
        [
          c.claim_id,
          c.customer_id,
          c.order_id,
          `"${c.product_name.replace(/"/g, '""')}"`,
          `"${c.return_reason_category}"`,
          formatDateDDMMMYYYY(c.created_at),
          c.refund_amount_inr,
          c.risk_score ?? '',
          c.risk_category ?? 'Unscored',
          `"${c.status}"`,
        ].join(',')
      )
      .join('\n')
    const blob = new Blob([header + rows], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'return-claims-export.csv'
    a.click()
    URL.revokeObjectURL(url)
  }

  const toggleSort = (field: string) => {
    if (sortBy === field) {
      setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))
    } else {
      setSortBy(field)
      setSortDir('desc')
    }
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">Return Claims</h1>
          <p className="font-body text-body-md text-text-secondary">
            Search, filter, create, and open return claims in the AI Investigation Workstation.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-gutter-sm">
          <button
            type="button"
            onClick={exportCsv}
            className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-sm bg-surface border border-border text-text-primary hover:bg-surface-secondary font-label text-label-lg"
          >
            <Download className="w-4 h-4 text-text-secondary" />
            <span>Export CSV</span>
          </button>
          {isAnalyst && (
            <>
              <button
                type="button"
                onClick={() => setShowCreateCustomerOrder(true)}
                className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-sm bg-surface border border-border text-text-primary hover:bg-surface-secondary font-label text-label-lg"
              >
                <UserPlus className="w-4 h-4 text-primary" />
                <span>New Customer + Order</span>
              </button>
              <button
                type="button"
                data-testid="bulk-import-open-btn"
                onClick={() => setShowBulkImport(true)}
                className="inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded-sm bg-surface border border-border text-text-primary hover:bg-surface-secondary font-label text-label-lg"
              >
                <FileSpreadsheet className="w-4 h-4 text-primary" />
                <span>Bulk Import Excel</span>
              </button>
              <button
                type="button"
                data-testid="create-claim-open-btn"
                onClick={() => setShowCreateClaim(true)}
                className="inline-flex items-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg"
              >
                <Plus className="w-4 h-4" />
                <span>Create Claim</span>
              </button>
            </>
          )}
        </div>
      </div>

      {custOrderStatus && (
        <div className="p-gutter-sm rounded-sm bg-risk-low-bg border border-border text-risk-low-text text-body-sm">
          {custOrderStatus}
        </div>
      )}
      {assignWarning && (
        <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border text-text-primary text-body-sm">
          {assignWarning}
        </div>
      )}

      {/* Filter Bar */}
      <section className="bg-surface border border-border rounded p-gutter-md flex flex-wrap items-center gap-gutter-md">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-text-secondary absolute left-gutter-md top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(1)
            }}
            placeholder="Filter by Claim ID, Customer ID, Order ID, or Product..."
            className="w-full pl-9 pr-gutter-md py-gutter-xs rounded-sm border-border bg-surface text-body-md text-text-primary focus:border-primary focus:ring-1 focus:ring-primary"
          />
        </div>
        <select
          aria-label="Risk category filter"
          value={riskFilter}
          onChange={(e) => {
            setRiskFilter(e.target.value)
            setPage(1)
          }}
          className="rounded-sm border-border bg-surface text-body-md text-text-primary py-gutter-xs px-gutter-md focus:border-primary focus:ring-1 focus:ring-primary"
        >
          <option value="all">All Risk Categories</option>
          <option value="Critical">Critical (80–100)</option>
          <option value="High">High (60–79)</option>
          <option value="Medium">Medium (30–59)</option>
          <option value="Low">Low (0–29)</option>
        </select>
        <select
          aria-label="Investigation status filter"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value)
            setPage(1)
          }}
          className="rounded-sm border-border bg-surface text-body-md text-text-primary py-gutter-xs px-gutter-md focus:border-primary focus:ring-1 focus:ring-primary"
        >
          <option value="all">All Statuses</option>
          <option value="NEW">NEW</option>
          <option value="DELIVERY_AGENT_ASSIGNED">DELIVERY_AGENT_ASSIGNED</option>
          <option value="INVESTIGATION_IN_PROGRESS">INVESTIGATION_IN_PROGRESS</option>
          <option value="INVESTIGATION_COMPLETED">INVESTIGATION_COMPLETED</option>
          <option value="AWAITING_DELIVERY_AGENT_FEEDBACK">AWAITING_DELIVERY_AGENT_FEEDBACK</option>
          <option value="READY_FOR_SUPERVISOR_REVIEW">READY_FOR_SUPERVISOR_REVIEW</option>
          <option value="ADDITIONAL_INVESTIGATION_REQUIRED">ADDITIONAL_INVESTIGATION_REQUIRED</option>
          <option value="ACCEPTED">ACCEPTED</option>
          <option value="REJECTED">REJECTED</option>
        </select>
      </section>

      {isLoading ? (
        <LoadingPanel label="Loading return claims..." />
      ) : error ? (
        <ErrorBanner message={error instanceof Error ? error.message : 'Error loading claims'} />
      ) : (
        <section className="bg-surface border border-border rounded overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-secondary border-b border-border">
                <tr>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">
                    <button type="button" onClick={() => toggleSort('claim_id')} className="inline-flex items-center gap-1 hover:text-text-primary">
                      Claim ID <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">Customer</th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">Order</th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">Product</th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">Reason</th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">
                    <button type="button" onClick={() => toggleSort('created_at')} className="inline-flex items-center gap-1 hover:text-text-primary">
                      Claim Date <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase text-right">
                    <button type="button" onClick={() => toggleSort('refund_amount_inr')} className="inline-flex items-center gap-1 hover:text-text-primary">
                      Refund <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">
                    <button type="button" onClick={() => toggleSort('risk_score')} className="inline-flex items-center gap-1 hover:text-text-primary">
                      Risk <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">Delivery Agent</th>
                  <th className="px-gutter-md py-gutter-md text-label-sm font-label text-text-secondary uppercase">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(data?.items || []).map((clm) => (
                  <tr key={clm.claim_id} className="hover:bg-surface-secondary transition-colors duration-state-change">
                    <td className="px-gutter-md py-gutter-md font-mono text-mono-md text-primary">
                      <Link to={`/workstation/${clm.claim_id}`} className="hover:underline">
                        {clm.claim_id}
                      </Link>
                    </td>
                    <td className="px-gutter-md py-gutter-md font-mono text-mono-sm text-text-primary">{clm.customer_id}</td>
                    <td className="px-gutter-md py-gutter-md font-mono text-mono-sm text-text-secondary">{clm.order_id}</td>
                    <td className="px-gutter-md py-gutter-md text-body-md text-text-primary">
                      <div>{clm.product_name}</div>
                      {(clm.evidence_count || 0) > 0 && (
                        <div className="mt-0.5 text-[11px] font-mono text-primary">
                          {(clm.customer_evidence_count || 0) > 0
                            ? `${clm.customer_evidence_count} customer photo(s)`
                            : `${clm.evidence_count} evidence file(s)`}
                        </div>
                      )}
                    </td>
                    <td className="px-gutter-md py-gutter-md text-body-sm text-text-secondary max-w-[200px] truncate">{clm.return_reason_category}</td>
                    <td className="px-gutter-md py-gutter-md text-body-sm text-text-secondary tabular-nums">
                      {formatDateDDMMMYYYY(clm.created_at)}
                    </td>
                    <td className="px-gutter-md py-gutter-md text-body-md text-text-primary tabular-nums text-right">
                      {formatINR(clm.refund_amount_inr)}
                    </td>
                    <td className="px-gutter-md py-gutter-md">
                      <RiskBadge category={clm.risk_category} score={clm.risk_score} />
                    </td>
                    <td className="px-gutter-md py-gutter-md text-body-sm">
                      {clm.assigned_delivery_agent_id ? (
                        <div>
                          <div className="font-medium text-text-primary">
                            {clm.delivery_agent_name || clm.assigned_delivery_agent_id}
                          </div>
                          {!clm.delivery_agent_eligible && isAdmin && (
                            <button
                              type="button"
                              onClick={() => adminAssignMutation.mutate(clm.claim_id)}
                              className="text-label-sm font-label text-risk-critical-text hover:underline"
                            >
                              Reassign Ineligible Agent
                            </button>
                          )}
                        </div>
                      ) : (
                        <div className="flex flex-col gap-0.5">
                          <span className="text-label-sm font-label text-risk-medium-text">delivery_assignment_pending</span>
                          {isAdmin && (
                            <button
                              type="button"
                              onClick={() => adminAssignMutation.mutate(clm.claim_id)}
                              className="text-left text-label-sm font-label text-primary hover:underline"
                            >
                              Auto-Assign Agent
                            </button>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="px-gutter-md py-gutter-md">
                      <StatusBadge status={clm.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <footer data-chatbot-avoid="true" className="px-gutter-lg py-gutter-md border-t border-border bg-surface flex flex-wrap items-center justify-between gap-gutter-md">
            <span className="font-body text-body-sm text-text-secondary tabular-nums">
              Page {data?.page || 1} of {data?.total_pages || 1} · {data?.total || 0} total claims
            </span>
            <div data-testid="claims-pagination-controls" className="flex items-center gap-gutter-xs">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-text-primary text-label-md font-label disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= (data?.total_pages || 1)}
                onClick={() => setPage((p) => p + 1)}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border bg-surface text-text-primary text-label-md font-label disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </footer>
        </section>
      )}

      {/* Create Claim Modal */}
      {showCreateClaim && (
        <div className="fixed inset-0 z-50 bg-sidebar/50 flex items-center justify-center p-gutter-lg">
          <form
            onSubmit={handleCreateClaim}
            className="w-full max-w-2xl bg-surface border border-border rounded p-gutter-xl flex flex-col gap-gutter-lg"
          >
            <header className="flex items-center justify-between border-b border-border pb-gutter-md">
              <div>
                <h2 className="font-title text-title-lg text-text-primary">Create Return Claim</h2>
                <p className="font-body text-body-sm text-text-secondary">
                  Register a return claim in MongoDB and open it in the AI Workstation.
                </p>
              </div>
              <button type="button" onClick={() => setShowCreateClaim(false)} aria-label="Close modal">
                <X className="w-4 h-4 text-text-secondary" />
              </button>
            </header>

            {formError && <ErrorBanner message={formError} />}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">Customer ID *</span>
                <select
                  value={customerId}
                  onChange={(e) => {
                    const cid = e.target.value
                    setCustomerId(cid)
                    const matchingOrder = ordersData?.items.find((o) => o.customer_id === cid)
                    if (matchingOrder) {
                      setOrderId(matchingOrder.order_id)
                      setRefundAmount(String(matchingOrder.order_value_inr))
                    }
                  }}
                  className="rounded-sm border-border text-body-md"
                >
                  {(customersData?.items || []).map((c) => (
                    <option key={c.customer_id} value={c.customer_id}>
                      {c.customer_id} · {c.full_name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">Order ID *</span>
                <select
                  value={orderId}
                  onChange={(e) => {
                    setOrderId(e.target.value)
                    const ord = ordersData?.items.find((o) => o.order_id === e.target.value)
                    if (ord) setRefundAmount(String(ord.order_value_inr))
                  }}
                  className="rounded-sm border-border text-body-md"
                >
                  {(ordersData?.items || [])
                    .filter((o) => o.customer_id === customerId)
                    .map((o) => (
                      <option key={o.order_id} value={o.order_id}>
                        {o.order_id} · {o.sku} ({formatINR(o.order_value_inr)})
                      </option>
                    ))}
                </select>
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">Return Reason Category *</span>
                <select
                  value={reasonCategory}
                  onChange={(e) => setReasonCategory(e.target.value)}
                  className="rounded-sm border-border text-body-md"
                >
                  <option>Damaged in Transit</option>
                  <option>Empty Box Received</option>
                  <option>Wrong Item / Counterfeit</option>
                  <option>Defective / Not Working</option>
                  <option>Missing Accessories</option>
                  <option>Size / Fit Issue</option>
                </select>
              </label>

              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">Refund Amount (₹ INR) *</span>
                <input
                  type="number"
                  required
                  min={1}
                  value={refundAmount}
                  onChange={(e) => setRefundAmount(e.target.value)}
                  className="rounded-sm border-border text-body-md tabular-nums"
                />
              </label>

              <label className="flex flex-col gap-gutter-xs sm:col-span-2">
                <span className="font-label text-label-md text-text-primary">Inbound Courier Weight (grams, optional)</span>
                <input
                  type="number"
                  min={0}
                  value={inboundWeight}
                  onChange={(e) => setInboundWeight(e.target.value)}
                  placeholder="Leave blank if hub weight scan pending"
                  className="rounded-sm border-border text-body-md tabular-nums"
                />
              </label>

              <div className="sm:col-span-2 p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm text-text-secondary">
                Automatic Delivery Assignment: One active, email-verified Delivery Agent will be randomly and atomically assigned on submission.
              </div>

              <label className="flex flex-col gap-gutter-xs sm:col-span-2">
                <span className="font-label text-label-md text-text-primary">Detailed Claim Description *</span>
                <textarea
                  required
                  minLength={5}
                  rows={3}
                  value={reasonText}
                  onChange={(e) => setReasonText(e.target.value)}
                  placeholder="Describe customer allegation and product condition..."
                  className="rounded-sm border-border text-body-md"
                />
              </label>
            </div>

            <div className="flex justify-end gap-gutter-sm pt-gutter-sm border-t border-border">
              <button
                type="button"
                onClick={() => setShowCreateClaim(false)}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border text-label-md font-label"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={createClaimMutation.isPending}
                className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover"
              >
                {createClaimMutation.isPending ? 'Saving...' : 'Submit Claim'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Quick Customer + Order Modal */}
      {showCreateCustomerOrder && (
        <div className="fixed inset-0 z-50 bg-sidebar/50 flex items-center justify-center p-gutter-lg">
          <form
            onSubmit={handleQuickCustomerAndOrder}
            className="w-full max-w-lg bg-surface border border-border rounded p-gutter-xl flex flex-col gap-gutter-md"
          >
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-lg text-text-primary">Create Customer &amp; Order</h2>
              <button type="button" onClick={() => setShowCreateCustomerOrder(false)} aria-label="Close">
                <X className="w-4 h-4 text-text-secondary" />
              </button>
            </header>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Customer Full Name *</span>
              <input type="text" required value={newCustName} onChange={(e) => setNewCustName(e.target.value)} placeholder="e.g. Aarav Deshpande" className="rounded-sm border-border text-body-md" />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Customer Email *</span>
              <input type="email" required value={newCustEmail} onChange={(e) => setNewCustEmail(e.target.value)} placeholder="aarav.d@example.in" className="rounded-sm border-border text-body-md" />
            </label>
            <div className="grid grid-cols-2 gap-gutter-md">
              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label">City</span>
                <input type="text" required value={newCustCity} onChange={(e) => setNewCustCity(e.target.value)} className="rounded-sm border-border text-body-md" />
              </label>
              <label className="flex flex-col gap-gutter-xs">
                <span className="text-label-md font-label">PIN Code</span>
                <input type="text" required value={newCustPin} onChange={(e) => setNewCustPin(e.target.value)} className="rounded-sm border-border text-body-md" />
              </label>
            </div>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Ordered Product SKU</span>
              <select value={newOrderSku} onChange={(e) => setNewOrderSku(e.target.value)} className="rounded-sm border-border text-body-md">
                {(productsData?.items || []).map((p) => (
                  <option key={p.sku} value={p.sku}>
                    {p.sku} · {p.name} ({formatINR(p.price_inr)})
                  </option>
                ))}
              </select>
            </label>
            <div className="flex justify-end gap-gutter-sm pt-gutter-sm border-t border-border">
              <button type="button" onClick={() => setShowCreateCustomerOrder(false)} className="px-gutter-md py-gutter-xs rounded-sm border border-border text-label-md">Cancel</button>
              <button type="submit" className="px-gutter-lg py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md">Create &amp; File Claim</button>
            </div>
          </form>
        </div>
      )}

      <BulkImportModal
        open={showBulkImport}
        onClose={() => setShowBulkImport(false)}
        onImportSuccess={(rec) => {
          setAssignWarning(
            `Bulk import ${rec.import_id} finished: ${rec.successful_count} claim(s) created (${rec.assignments_completed} Delivery Agent assignments completed, ${rec.assignments_pending} pending).`
          )
        }}
      />
    </>
  )
}
