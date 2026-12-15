import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '@/context/AuthContext'
import { App } from '@/App'

function renderApp(initialRoute = '/login') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialRoute]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  )
}

describe('Return Shield AI Frontend Tests', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
  })

  it('renders Login screen and authenticates user', async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        access_token: 'fake.jwt.token',
        token_type: 'bearer',
        expires_in_minutes: 480,
        user: {
          id: 'u1',
          user_code: 'USR-ANANYA-04',
          full_name: 'Ananya Sharma',
          email: 'ananya.sharma@returnshield.in',
          role: 'Senior Fraud Analyst',
          is_active: true,
          created_at: '2026-01-01T00:00:00Z',
        },
      }),
    })
    vi.stubGlobal('fetch', mockFetch)

    renderApp('/login')
    expect(screen.getByText('Sign in to Investigation Portal')).toBeInTheDocument()

    const submitBtn = screen.getByRole('button', { name: /Sign In to Workspace/i })
    fireEvent.click(submitBtn)

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        expect.stringContaining('/auth/login'),
        expect.objectContaining({ method: 'POST' })
      )
    })
  })

  it('displays error banner when login fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: async () => ({ detail: 'Invalid email or password.' }),
      })
    )

    renderApp('/login')
    fireEvent.click(screen.getByRole('button', { name: /Sign In to Workspace/i }))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid email or password.')
    })
  })

  it('renders Return Claims screen with search, filter, and claims table when authenticated', async () => {
    localStorage.setItem('rs_access_token', 'fake-token')
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => {
        if (url.includes('/auth/me')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              id: 'u1',
              user_code: 'USR-ANANYA-04',
              full_name: 'Ananya Sharma',
              email: 'ananya.sharma@returnshield.in',
              role: 'Senior Fraud Analyst',
              is_active: true,
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/claims')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              items: [
                {
                  _id: '1',
                  claim_id: 'CLM-2085',
                  customer_id: 'CUST-1048',
                  order_id: 'ORD-9041',
                  product_name: 'Wireless Headphones (WH-400BLK)',
                  return_reason_category: 'Damaged in Transit',
                  return_reason_text: 'Hinge cracked',
                  refund_amount_inr: 4999,
                  status: 'Pending Analyst Review',
                  risk_score: 67,
                  risk_category: 'High',
                  created_at: '2026-12-14T09:00:00Z',
                  updated_at: '2026-12-14T09:00:00Z',
                },
              ],
              total: 1,
              page: 1,
              page_size: 8,
              total_pages: 1,
            }),
          })
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({ items: [], unread_count: 0 }),
        })
      })
    )

    renderApp('/claims')

    await waitFor(() => {
      expect(screen.getByText('CLM-2085')).toBeInTheDocument()
      expect(screen.getByText('Wireless Headphones (WH-400BLK)')).toBeInTheDocument()
    })
    expect(screen.getByPlaceholderText(/Filter by Claim ID/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create Claim/i })).toBeInTheDocument()
  })

  it('renders Workstation with 7-agent execution details, initiate button, and analyst decision controls', async () => {
    localStorage.setItem('rs_access_token', 'fake-token')
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u1',
            user_code: 'USR-ANANYA-04',
            full_name: 'Ananya Sharma',
            email: 'ananya.sharma@returnshield.in',
            role: 'Senior Fraud Analyst',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/investigations/run/CLM-2085') && opts?.method === 'POST') {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ status: 'completed' }) })
      }
      if (url.includes('/decisions') && opts?.method === 'POST') {
        return Promise.resolve({ ok: true, status: 201, json: async () => ({ decision_id: 'DEC-1' }) })
      }
      if (url.includes('/claims/CLM-2085')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            claim: {
              _id: '1',
              claim_id: 'CLM-2085',
              customer_id: 'CUST-1048',
              order_id: 'ORD-9041',
              product_sku: 'WH-400BLK',
              product_name: 'Wireless Headphones',
              return_reason_category: 'Damaged in Transit',
              return_reason_text: 'Hinge cracked',
              refund_amount_inr: 4999,
              status: 'Pending Analyst Review',
              risk_score: 67,
              risk_category: 'High',
              confidence: 0.86,
              data_completeness: 100,
              created_at: '2026-12-14T09:00:00Z',
              updated_at: '2026-12-14T09:00:00Z',
            },
            customer: { customer_id: 'CUST-1048', full_name: 'Rohan Deshmukh', city: 'Pune', pin_code: '411038', created_at: '2025-08-18T00:00:00Z', device_ids: ['DEV-44109'] },
            customer_stats: { total_orders: 14, prior_returns: 4, return_rate_pct: 35.7, lifetime_refunds_inr: 12297 },
            prior_claims: [],
            order: { order_id: 'ORD-9041', sku: 'WH-400BLK', order_value_inr: 4999, delivered_at: '2026-12-11T00:00:00Z', payment_method: 'UPI' },
            product: { sku: 'WH-400BLK', name: 'Wireless Headphones', category: 'Smartwatches & Audio' },
            evidence: [],
            investigation: { investigation_id: 'INV-1', summary: 'Elevated risk observed.', timeline: [] },
            agent_executions: [
              { execution_id: 'E1', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-01', agent_name: 'Claim Analysis Agent', status: 'completed', execution_time_ms: 12, inputs_summary: {}, tools_used: ['order_consistency_checker'], outputs: { summary: 'Checked order' }, findings: [{ finding_id: 'F1', classification: 'OBSERVED', description: 'Test finding', source_ref: 'REF-1', confidence: 0.9 }], evidence_refs: ['REF-1'], fallback_used: false, executed_at: '2026-12-14T09:00:00Z' },
              { execution_id: 'E2', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-02', agent_name: 'Graph Investigation Agent', status: 'completed', execution_time_ms: 15, inputs_summary: {}, tools_used: ['networkx_cluster_query'], outputs: { summary: 'Graph checked' }, findings: [], evidence_refs: ['REF-2'], fallback_used: false, executed_at: '2026-12-14T09:00:00Z' },
              { execution_id: 'E3', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-03', agent_name: 'Visual Evidence Agent', status: 'completed', execution_time_ms: 20, inputs_summary: {}, tools_used: ['phash_compare'], outputs: { summary: 'Visual checked' }, findings: [], evidence_refs: ['REF-3'], fallback_used: false, executed_at: '2026-12-14T09:00:00Z' },
              { execution_id: 'E4', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-04', agent_name: 'Behavioral Analysis Agent', status: 'completed', execution_time_ms: 18, inputs_summary: {}, tools_used: ['isolation_forest_profiler'], outputs: { summary: 'Behavior checked' }, findings: [], evidence_refs: ['REF-4'], fallback_used: false, executed_at: '2026-12-14T09:00:00Z' },
              { execution_id: 'E5', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-05', agent_name: 'Risk Intelligence Agent', status: 'completed', execution_time_ms: 5, inputs_summary: {}, tools_used: ['weighted_5factor_scorer'], outputs: { summary: 'Scored 67' }, findings: [], evidence_refs: ['REF-5'], fallback_used: false, executed_at: '2026-12-14T09:00:00Z' },
              { execution_id: 'E6', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-06', agent_name: 'Policy Recommendation Agent', status: 'completed', execution_time_ms: 4, inputs_summary: {}, tools_used: ['policy_rule_engine'], outputs: { summary: 'Policy evaluated' }, findings: [], evidence_refs: ['REF-6'], fallback_used: false, executed_at: '2026-12-14T09:00:00Z' },
              { execution_id: 'E7', investigation_id: 'INV-1', claim_id: 'CLM-2085', agent_code: 'AG-07', agent_name: 'Explanation Agent', status: 'completed', execution_time_ms: 3, inputs_summary: {}, tools_used: ['deterministic_evidence_synthesizer'], outputs: { summary: 'Explained' }, findings: [], evidence_refs: ['REF-7'], fallback_used: true, executed_at: '2026-12-14T09:00:00Z' },
            ],
            risk_assessment: {
              assessment_id: 'RSK-1',
              claim_id: 'CLM-2085',
              investigation_id: 'INV-1',
              composite_score: 67,
              risk_category: 'High',
              confidence: 0.86,
              data_completeness: 100,
              critical_rule_applied: 'High risk band',
              factors: [],
              missing_evidence: [],
              counter_evidence: [],
              calibrated_probability_available: false,
              calculated_at: '2026-12-14T09:00:00Z',
            },
            decisions: [],
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/workstation/CLM-2085')

    await waitFor(() => {
      expect(screen.getByText(/AG-01: Claim Analysis Agent/i)).toBeInTheDocument()
      expect(screen.getByText(/AG-07: Explanation Agent/i)).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Re-Run 7-Agent Investigation/i }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/investigations/run/CLM-2085'),
        expect.objectContaining({ method: 'POST' })
      )
    })

    fireEvent.click(screen.getByRole('button', { name: /Request Additional Evidence/i }))
    await waitFor(() => {
      expect(screen.getByText(/saved to MongoDB and recorded in tamper-evident Audit Trail/i)).toBeInTheDocument()
    })
  })
})
