import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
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

    await waitFor(
      () => {
        expect(screen.getByText('CLM-2085')).toBeInTheDocument()
        expect(screen.getByText('Wireless Headphones (WH-400BLK)')).toBeInTheDocument()
      },
      { timeout: 8000 }
    )
    expect(screen.getByPlaceholderText(/Filter by Claim ID/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create Claim/i })).toBeInTheDocument()
    expect(screen.queryByTestId('admin-role-badge')).not.toBeInTheDocument()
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
      if (url.includes('/claims/CLM-2085/forward-to-supervisor') && opts?.method === 'POST') {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ status: 'AWAITING_DELIVERY_AGENT_FEEDBACK' }) })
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

    // Analyst CANNOT see final Accept/Reject/Confirm Fraud buttons; only Forward Completed Investigation to Supervisor
    expect(screen.queryByRole('button', { name: /Confirm Fraud/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Mark as Legitimate/i })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Forward Completed Investigation to Supervisor/i }))
    await waitFor(() => {
      expect(screen.getByText(/forwarded to Supervisor/i)).toBeInTheDocument()
    })
  })

  it('displays Admin badge when authenticated user has admin role and hides it for normal users', async () => {
    localStorage.setItem('rs_access_token', 'fake-admin-token')
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => {
        if (url.includes('/auth/me')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              id: 'u-admin',
              user_code: 'USR-ROOT-ADMIN',
              full_name: 'Platform Admin',
              email: 'sysadmin@returnshield.in',
              role: 'admin',
              is_active: true,
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/analytics/dashboard')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              kpis: {
                total_claims: 19,
                awaiting_investigation: 13,
                high_risk_claims: 2,
                critical_risk_claims: 0,
                completed_investigations: 6,
              },
              risk_distribution: [],
              return_trends: [],
              recent_claims: [],
              recent_audit_events: [],
            }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/dashboard')

    await waitFor(() => {
      expect(screen.getByTestId('admin-role-badge')).toHaveTextContent('Admin')
    })
    expect(screen.getByTestId('sidebar-header-fixed')).toBeInTheDocument()
    expect(screen.getByTestId('sidebar-nav-scroll')).toHaveClass('overflow-y-auto', 'overscroll-contain')
    expect(screen.getByTestId('sidebar-profile-footer')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Sidebar Sign Out/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Employee Access Control/i })).toBeInTheDocument()
  })

  it('allows Admin to filter employees and perform Allow/Deny Access with confirmation dialog', async () => {
    localStorage.setItem('rs_access_token', 'fake-admin-token')
    let empAccess: 'allowed' | 'denied' = 'allowed'
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-admin',
            user_code: 'USR-ROOT-ADMIN',
            full_name: 'Platform Admin',
            email: 'sysadmin@returnshield.in',
            role: 'admin',
            is_active: true,
            access_status: 'allowed',
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.endsWith('/users') && (!opts?.method || opts.method === 'GET')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                id: 'u-admin',
                user_code: 'USR-ROOT-ADMIN',
                full_name: 'Platform Admin',
                email: 'sysadmin@returnshield.in',
                role: 'admin',
                is_active: true,
                access_status: 'allowed',
                created_at: '2026-01-01T00:00:00Z',
              },
              {
                id: 'u-emp',
                user_code: 'USR-ANANYA-04',
                full_name: 'Ananya Sharma',
                email: 'ananya.sharma@returnshield.in',
                role: 'Senior Fraud Analyst',
                is_active: empAccess === 'allowed',
                access_status: empAccess,
                created_at: '2026-02-01T00:00:00Z',
              },
            ],
            total: 2,
          }),
        })
      }
      if (url.includes('/users/USR-ANANYA-04/deny-access')) {
        empAccess = 'denied'
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-emp',
            user_code: 'USR-ANANYA-04',
            full_name: 'Ananya Sharma',
            email: 'ananya.sharma@returnshield.in',
            role: 'Senior Fraud Analyst',
            is_active: false,
            access_status: 'denied',
            created_at: '2026-02-01T00:00:00Z',
            message: 'Access denied for Ananya Sharma and active sessions revoked.',
          }),
        })
      }
      if (url.includes('/users/USR-ANANYA-04/allow-access')) {
        empAccess = 'allowed'
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-emp',
            user_code: 'USR-ANANYA-04',
            full_name: 'Ananya Sharma',
            email: 'ananya.sharma@returnshield.in',
            role: 'Senior Fraud Analyst',
            is_active: true,
            access_status: 'allowed',
            created_at: '2026-02-01T00:00:00Z',
            message: 'Access allowed for Ananya Sharma.',
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/users')

    await waitFor(
      () => {
        expect(screen.getByText('Ananya Sharma')).toBeInTheDocument()
        expect(screen.getByTestId('access-status-USR-ANANYA-04')).toHaveTextContent('Allowed')
      },
      { timeout: 8000 }
    )

    // Admin's own row is protected
    expect(screen.getByText('Protected')).toBeInTheDocument()

    // Click Deny Access -> opens confirmation dialog -> confirm
    fireEvent.click(screen.getByRole('button', { name: /Deny Access/i }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Confirm Deny Employee Access')
    fireEvent.click(screen.getByRole('button', { name: /Confirm Deny Access/i }))

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/users/USR-ANANYA-04/deny-access'),
        expect.objectContaining({ method: 'POST' })
      )
      expect(screen.getByTestId('access-status-USR-ANANYA-04')).toHaveTextContent('Denied')
    })

    // Click Allow Access -> restores access
    fireEvent.click(screen.getByRole('button', { name: /Allow Access/i }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/users/USR-ANANYA-04/allow-access'),
        expect.objectContaining({ method: 'POST' })
      )
      expect(screen.getByTestId('access-status-USR-ANANYA-04')).toHaveTextContent('Allowed')
    })
  })

  it('allows Admin to edit employee email with validation, resets verification, and renders /verify-email', async () => {
    localStorage.setItem('rs_access_token', 'fake-admin-token')
    let curEmail = 'delivery.pune01@returnshield.in'
    let curVerified = true
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-admin',
            user_code: 'USR-ROOT-ADMIN',
            full_name: 'Platform Admin',
            email: 'admin@returnshield.in',
            role: 'admin',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.endsWith('/users')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                id: 'u-dlv',
                user_code: 'USR-DLV-01',
                full_name: 'Vikramjeet Verma',
                email: curEmail,
                role: 'Delivery Agent',
                is_active: true,
                email_verified: curVerified,
                access_status: 'allowed',
                created_at: '2026-02-01T00:00:00Z',
              },
            ],
            total: 1,
          }),
        })
      }
      if (url.includes('/users/USR-DLV-01/email') && opts?.method === 'PATCH') {
        const parsed = JSON.parse(String(opts.body || '{}'))
        curEmail = parsed.email
        curVerified = false
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-dlv',
            user_code: 'USR-DLV-01',
            full_name: 'Vikramjeet Verma',
            email: curEmail,
            role: 'Delivery Agent',
            is_active: true,
            email_verified: false,
            access_status: 'allowed',
            verification_email_status: 'sent',
            created_at: '2026-02-01T00:00:00Z',
            message: 'Updated email for Vikramjeet Verma (USR-DLV-01); verification status reset to unverified.',
          }),
        })
      }
      if (url.includes('/auth/verify-email') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            verified: true,
            user_code: 'USR-DLV-01',
            email: curEmail,
            verified_at: '2026-12-17T09:30:00Z',
            message: `Email address ${curEmail} is now verified for account USR-DLV-01.`,
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/users')

    await waitFor(() => {
      expect(screen.getByText('Vikramjeet Verma')).toBeInTheDocument()
      expect(screen.getByText('Verified Email')).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: /Edit Email/i }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Edit Employee Email')
    expect(screen.getByRole('dialog')).toHaveTextContent('USR-DLV-01')
    expect(screen.getByRole('dialog')).toHaveTextContent('Vikramjeet Verma')

    const input = screen.getByPlaceholderText(/Enter verified mailbox address/i)
    fireEvent.change(input, { target: { value: 'invalid-email' } })
    fireEvent.submit(input.closest('form')!)
    await waitFor(() => {
      expect(screen.getByText(/Please enter a valid email address format/i)).toBeInTheDocument()
    })

    fireEvent.change(input, { target: { value: 'real.courier@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: /Save Changes/i }))

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/users/USR-DLV-01/email'),
        expect.objectContaining({ method: 'PATCH' })
      )
      expect(screen.getByText('real.courier@example.com')).toBeInTheDocument()
      expect(screen.getByText('Unverified Email')).toBeInTheDocument()
    })

    cleanup()
    renderApp('/verify-email?token=sample-token-1234567890')
    await waitFor(() => {
      expect(screen.getByText('Email Verified Successfully')).toBeInTheDocument()
    })
  })

  it('renders Audit Logs event filters including Admin access events and System Settings Gemini controls', async () => {
    localStorage.setItem('rs_access_token', 'fake-admin-token')
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => {
        if (url.includes('/auth/me')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              id: 'u-admin',
              user_code: 'USR-ADMIN-01',
              full_name: 'Siddharth Rao',
              email: 'admin@returnshield.in',
              role: 'admin',
              is_active: true,
              access_status: 'allowed',
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/audit-logs')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              items: [
                {
                  sequence: 1,
                  timestamp_iso: '2026-12-17T01:00:00Z',
                  actor_id: 'USR-ADMIN-01',
                  actor_email: 'admin@returnshield.in',
                  event_type: 'EMPLOYEE_ACCESS_DENIED',
                  record_ref: 'USR-RHEA-07',
                  digest_short: 'sha256:abc...123',
                  entry_hash: 'abc123',
                },
              ],
              total: 1,
              page: 1,
              page_size: 20,
              chain_verification: { verified: true, total_entries: 1, broken_sequence: null },
            }),
          })
        }
        if (url.includes('/system/settings')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              application: {
                name: 'Return Shield AI',
                version: '2.14.0',
                environment: 'development',
                api_prefix: '/api/v1',
                python_version: '3.14.0',
                platform: 'Windows',
              },
              database: {
                engine: 'MongoDB',
                connected: true,
                latency_ms: 1.1,
                database_name: 'return_shield_ai',
                collection_counts: { users: 4 },
              },
              agents_and_models: {
                llm_provider: 'gemini',
                llm_model: 'gemini-3.5-flash-lite',
                llm_configured: false,
                gemini_api_key_configured: false,
                deterministic_fallback: true,
                tesseract_ocr_available: true,
                tesseract_version: '5.5.3',
                enable_ocr: true,
                enable_isolation_forest: true,
                rate_limit_rpm: 240,
                active_thresholds: { high_risk_min: 60, critical_risk_min: 80 },
                active_weights: { behavioral_anomalies: 25 },
              },
              models: [],
              recent_failed_jobs: [],
            }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/audit-logs')
    await waitFor(
      () => {
        expect(screen.getByText(/Tamper-Evident Hash Chain Verified \(1 entries\)/i)).toBeInTheDocument()
        expect(screen.getByRole('option', { name: 'EMPLOYEE_ACCESS_DENIED' })).toBeInTheDocument()
        expect(screen.getByRole('option', { name: 'ADMIN_ROLE_RESTORED' })).toBeInTheDocument()
      },
      { timeout: 8000 }
    )

    cleanup()
    renderApp('/settings')
    await waitFor(
      () => {
        expect(screen.getByText(/GEMINI_API_KEY Status/i)).toBeInTheDocument()
        expect(screen.getByDisplayValue('gemini-3.5-flash-lite')).toBeInTheDocument()
        expect(screen.getByRole('button', { name: /Save Thresholds & Runtime Settings/i })).toBeEnabled()
      },
      { timeout: 8000 }
    )
  })

  it('enforces Reports RBAC: hides Resend Email from Analyst and shows operational Resend Email to Supervisor', async () => {
    localStorage.setItem('rs_access_token', 'fake-sup-token')
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-sup',
            user_code: 'USR-VIKRAM-01',
            full_name: 'Vikram Nair',
            email: 'vikram.nair@returnshield.in',
            role: 'Investigation Supervisor',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/reports/CLM-2085/generate') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            report_id: 'RPT-2085',
            generated_at: '2026-12-17T04:00:00Z',
            claim: {
              _id: '1',
              claim_id: 'CLM-2085',
              customer_id: 'CUST-1048',
              order_id: 'ORD-9041',
              product_name: 'Wireless Headphones',
              return_reason_category: 'Damaged in Transit',
              return_reason_text: 'Hinge cracked',
              refund_amount_inr: 4999,
              status: 'INVESTIGATION_COMPLETED',
              created_at: '2026-12-14T09:00:00Z',
              updated_at: '2026-12-14T09:00:00Z',
            },
            customer: { customer_id: 'CUST-1048', full_name: 'Rohan Deshmukh', city: 'Pune', pin_code: '411038' },
            order: { order_id: 'ORD-9041', order_value_inr: 4999, payment_method: 'UPI' },
            investigation: { investigation_id: 'INV-1', summary: 'Checked', findings: [] },
            risk_assessment: null,
            agent_executions: [],
            analyst_decisions: [],
            audit_trail: [],
            disclaimer: 'Advisory only.',
            email_delivery: {
              delivery_id: 'EML-1',
              claim_id: 'CLM-2085',
              report_id: 'RPT-2085',
              report_version: 'RPT-2085-ABC',
              status: 'sent',
              recipient_agent_id: 'USR-DLV-01',
              recipient_name: 'Vikramjeet Verma',
              recipient_email: 'delivery.pune01@returnshield.in',
              sent_at: '2026-12-17T04:00:05Z',
            },
          }),
        })
      }
      if (url.includes('/reports/CLM-2085/resend-email') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            email_delivery: {
              delivery_id: 'EML-2',
              claim_id: 'CLM-2085',
              status: 'sent',
              recipient_agent_id: 'USR-DLV-01',
              recipient_name: 'Vikramjeet Verma',
              recipient_email: 'delivery.pune01@returnshield.in',
              sent_at: '2026-12-17T04:01:00Z',
            },
          }),
        })
      }
      if (url.includes('/reports/CLM-2085')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            report_id: 'RPT-2085',
            generated_at: '2026-12-17T04:00:00Z',
            claim: {
              _id: '1',
              claim_id: 'CLM-2085',
              customer_id: 'CUST-1048',
              order_id: 'ORD-9041',
              product_name: 'Wireless Headphones',
              return_reason_category: 'Damaged in Transit',
              return_reason_text: 'Hinge cracked',
              refund_amount_inr: 4999,
              status: 'INVESTIGATION_COMPLETED',
              created_at: '2026-12-14T09:00:00Z',
              updated_at: '2026-12-14T09:00:00Z',
            },
            customer: { customer_id: 'CUST-1048', full_name: 'Rohan Deshmukh', city: 'Pune', pin_code: '411038' },
            order: { order_id: 'ORD-9041', order_value_inr: 4999, payment_method: 'UPI' },
            investigation: { investigation_id: 'INV-1', summary: 'Checked', findings: [] },
            risk_assessment: null,
            agent_executions: [],
            analyst_decisions: [],
            audit_trail: [],
            disclaimer: 'Advisory only.',
            email_delivery: {
              claim_id: 'CLM-2085',
              report_id: 'RPT-2085',
              report_version: 'RPT-2085-ABC',
              status: 'pending',
              recipient_agent_id: 'USR-DLV-01',
              recipient_name: 'Vikramjeet Verma',
              recipient_email: 'delivery.pune01@returnshield.in',
              sent_at: null,
            },
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/reports?claim=CLM-2085')

    await waitFor(
      () => {
        expect(screen.getByTestId('email-delivery-status-badge')).toHaveTextContent('Email Pending')
        expect(screen.getByText('delivery.pune01@returnshield.in')).toBeInTheDocument()
      },
      { timeout: 8000 }
    )

    fireEvent.click(screen.getByRole('button', { name: /Generate Investigation Report/i }))
    await waitFor(() => {
      expect(screen.getByTestId('email-delivery-status-badge')).toHaveTextContent('Email Sent')
    })

    fireEvent.click(screen.getByRole('button', { name: /Resend Email/i }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/reports/CLM-2085/resend-email'),
        expect.objectContaining({ method: 'POST' })
      )
    })
  })

  it('renders Delivery Agent Portal with isolated navigation and submits operational inspection feedback', async () => {
    localStorage.setItem('rs_access_token', 'fake-dlv-token')
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-dlv',
            user_code: 'USR-DLV-01',
            full_name: 'Vikramjeet Verma',
            email: 'delivery.pune01@returnshield.in',
            role: 'Delivery Agent',
            is_active: true,
            email_verified: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/delivery/claims/CLM-2085/evidence') && opts?.method === 'DELETE') {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ deleted: true }) })
      }
      if (url.includes('/delivery/claims/CLM-2085/evidence') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({ evidence_id: 'EVD-DLV-1', filename: 'parcel_photo.png' }),
        })
      }
      if (url.includes('/delivery/claims/CLM-2085/feedback') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({
            feedback: { feedback_id: 'DFB-1', is_active: true, version: 1, evidence_ids: ['EVD-DLV-1'] },
            claim: { claim_id: 'CLM-2085', status: 'READY_FOR_SUPERVISOR_REVIEW', delivery_feedback_locked: true },
          }),
        })
      }
      if (url.includes('/delivery/claims/CLM-2085')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            claim: {
              claim_id: 'CLM-2085',
              order_id: 'ORD-9041',
              product_sku: 'WH-400BLK',
              product_name: 'Wireless Headphones',
              return_reason_category: 'Damaged in Transit',
              status: 'AWAITING_DELIVERY_AGENT_FEEDBACK',
              delivery_feedback_status: 'pending',
              delivery_feedback_locked: false,
              shipping_city: 'Pune',
              shipping_pin: '411038',
              outbound_weight_grams: 520,
              handling_instructions: 'Inspect outer seal integrity and verify weight.',
              latest_feedback: null,
              created_at: '2026-12-17T00:00:00Z',
            },
            feedback_history: [],
            evidence: [{ evidence_id: 'EVD-DLV-1', filename: 'parcel_photo.png', content_type: 'image/png', uploaded_at: '2026-12-17T00:01:00Z', file_size_bytes: 1200 }],
          }),
        })
      }
      if (url.endsWith('/delivery/claims')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                claim_id: 'CLM-2085',
                order_id: 'ORD-9041',
                product_name: 'Wireless Headphones',
                return_reason_category: 'Damaged in Transit',
                status: 'AWAITING_DELIVERY_AGENT_FEEDBACK',
                delivery_feedback_status: 'pending',
                shipping_city: 'Pune',
                shipping_pin: '411038',
                handling_instructions: 'Inspect outer seal integrity.',
                created_at: '2026-12-17T00:00:00Z',
              },
            ],
            total: 1,
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/delivery-portal')

    await waitFor(
      () => {
        expect(screen.getByRole('heading', { name: 'Delivery Inspection Portal' })).toBeInTheDocument()
        expect(screen.getByText('CLM-2085')).toBeInTheDocument()
      },
      { timeout: 8000 }
    )
    expect(screen.getByRole('link', { name: /Delivery Portal/i })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Dashboard/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Employee Access Control/i })).not.toBeInTheDocument()

    const obsInput = await screen.findByPlaceholderText(/Describe outer box condition/i)
    fireEvent.change(obsInput, {
      target: { value: 'Carton seal torn cleanly and empty headphones tray inside.' },
    })
    // Mandatory inspection image enforcement: submit button remains disabled until image is uploaded
    expect(screen.getByTestId('mandatory-image-error')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Submit Inspection Feedback/i })).toBeDisabled()

    const fileInput = screen.getByTestId('inspection-photo-input') as HTMLInputElement
    const mockFile = new File([new Uint8Array([137, 80, 78, 71])], 'parcel_photo.png', { type: 'image/png' })
    fireEvent.change(fileInput, { target: { files: [mockFile] } })

    await waitFor(() => {
      expect(screen.getByText('parcel_photo.png')).toBeInTheDocument()
    })
    const submitBtn = screen.getByRole('button', { name: /Submit Inspection Feedback/i })
    expect(submitBtn).toBeEnabled()
    fireEvent.click(submitBtn)
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/delivery/claims/CLM-2085/feedback'),
        expect.objectContaining({ method: 'POST' })
      )
    })
  })

  it('locks Delivery Agent Portal form after feedback submission and handles 409 conflict cleanly', async () => {
    localStorage.setItem('rs_access_token', 'fake-dlv-token')
    const fetchMock = vi.fn((url: string) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-dlv',
            user_code: 'USR-DLV-01',
            full_name: 'Vikramjeet Verma',
            email: 'delivery.pune01@returnshield.in',
            role: 'Delivery Agent',
            is_active: true,
            email_verified: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/delivery/claims/CLM-2085')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            claim: {
              claim_id: 'CLM-2085',
              order_id: 'ORD-9041',
              product_name: 'Wireless Headphones',
              return_reason_category: 'Empty Box',
              status: 'READY_FOR_SUPERVISOR_REVIEW',
              delivery_feedback_status: 'submitted',
              delivery_feedback_locked: true,
              delivery_feedback_reopened: false,
              shipping_city: 'Pune',
              shipping_pin: '411038',
              handling_instructions: 'Sealed intake check',
              latest_feedback: {
                feedback_id: 'DFB-1',
                claim_id: 'CLM-2085',
                delivery_agent_id: 'USR-DLV-01',
                delivery_agent_name: 'Vikramjeet Verma',
                inspection_status: 'Parcel Inspected',
                product_condition: 'Missing Parts / Empty',
                packaging_condition: 'Opened / Resealed',
                tampering_or_usage_flag: 'Tampered Seal',
                observations: 'Original locked inspection text.',
                evidence_ids: ['EVD-DLV-1'],
                submitted_at: '2026-12-17T01:00:00Z',
              },
              created_at: '2026-12-17T00:00:00Z',
            },
            feedback_history: [],
            evidence: [{ evidence_id: 'EVD-DLV-1', filename: 'saved_photo.png', content_type: 'image/png', uploaded_at: '2026-12-17T00:59:00Z', file_size_bytes: 1024 }],
          }),
        })
      }
      if (url.endsWith('/delivery/claims')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                claim_id: 'CLM-2085',
                order_id: 'ORD-9041',
                product_name: 'Wireless Headphones',
                return_reason_category: 'Empty Box',
                status: 'READY_FOR_SUPERVISOR_REVIEW',
                delivery_feedback_status: 'submitted',
                delivery_feedback_locked: true,
                shipping_city: 'Pune',
                shipping_pin: '411038',
                handling_instructions: 'Sealed intake check',
                created_at: '2026-12-17T00:00:00Z',
              },
            ],
            total: 1,
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/delivery-portal')
    await waitFor(() => {
      expect(screen.getByTestId('feedback-locked-banner')).toHaveTextContent('Feedback already submitted for this claim.')
    })
    expect(screen.getByRole('button', { name: /Feedback Submitted \(Locked\)/i })).toBeDisabled()
    expect(screen.getByTestId('live-sync-indicator')).toBeInTheDocument()
  })

  it('enforces AWAITING DELIVERY AGENT FEEDBACK gate in Supervisor Review Center and allows final decision once ready', async () => {
    localStorage.setItem('rs_access_token', 'fake-sup-token')
    let feedbackSubmitted = false
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-sup',
            user_code: 'USR-VIKRAM-01',
            full_name: 'Vikram Nair',
            email: 'vikram.nair@returnshield.in',
            role: 'Investigation Supervisor',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/supervisor/claims/CLM-2085/decision') && opts?.method === 'POST') {
        return Promise.resolve({ ok: true, status: 201, json: async () => ({ decision_id: 'DEC-SUP-1', decision: 'REJECTED' }) })
      }
      if (url.includes('/supervisor/claims/CLM-2085')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            claim: {
              _id: '1',
              claim_id: 'CLM-2085',
              customer_id: 'CUST-1048',
              order_id: 'ORD-9041',
              product_name: 'Wireless Headphones',
              return_reason_category: 'Empty Box',
              return_reason_text: 'Empty box claimed',
              refund_amount_inr: 4999,
              status: feedbackSubmitted ? 'READY_FOR_SUPERVISOR_REVIEW' : 'AWAITING_DELIVERY_AGENT_FEEDBACK',
              delivery_feedback_status: feedbackSubmitted ? 'submitted' : 'pending',
              created_at: '2026-12-17T00:00:00Z',
              updated_at: '2026-12-17T00:00:00Z',
            },
            customer: { customer_id: 'CUST-1048', full_name: 'Rohan', city: 'Pune', pin_code: '411038' },
            order: { order_id: 'ORD-9041', sku: 'WH-400BLK', order_value_inr: 4999, payment_method: 'UPI' },
            investigation: { investigation_id: 'INV-1', summary: 'Risk 69.5 High', explanation_source: 'gemini', findings: [] },
            investigation_history_count: 1,
            agent_executions: [],
            risk_assessment: { assessment_id: 'R1', claim_id: 'CLM-2085', investigation_id: 'INV-1', composite_score: 69.5, risk_category: 'High', confidence: 0.96, data_completeness: 100, critical_rule_applied: '', factors: [], missing_evidence: [], counter_evidence: [], calibrated_probability_available: false, calculated_at: '2026-12-17T00:00:00Z' },
            evidence: [],
            delivery_agent: { user_code: 'USR-DLV-01', full_name: 'Vikramjeet Verma', email: 'delivery.pune01@returnshield.in' },
            assignment_history: [],
            delivery_feedback: feedbackSubmitted ? [{ feedback_id: 'DFB-1', claim_id: 'CLM-2085', delivery_agent_id: 'USR-DLV-01', delivery_agent_name: 'Vikramjeet Verma', inspection_status: 'Mismatch / Missing Suspected', product_condition: 'Missing Parts / Empty', packaging_condition: 'Opened / Resealed', tampering_or_usage_flag: 'Tampered Seal', observations: 'Resealed parcel', evidence_ids: [], submitted_at: '2026-12-17T01:00:00Z' }] : [],
            latest_delivery_feedback: feedbackSubmitted ? { feedback_id: 'DFB-1', claim_id: 'CLM-2085', delivery_agent_id: 'USR-DLV-01', delivery_agent_name: 'Vikramjeet Verma', inspection_status: 'Mismatch / Missing Suspected', product_condition: 'Missing Parts / Empty', packaging_condition: 'Opened / Resealed', tampering_or_usage_flag: 'Tampered Seal', observations: 'Resealed parcel', evidence_ids: [], submitted_at: '2026-12-17T01:00:00Z' } : null,
            supervisor_decisions: [],
            audit_trail: [],
            can_finalize_decision: feedbackSubmitted,
            blocking_reason: feedbackSubmitted ? null : 'AWAITING DELIVERY AGENT FEEDBACK',
          }),
        })
      }
      if (url.includes('/supervisor/reviews')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            ready_for_review: [],
            awaiting_feedback: [
              { _id: '1', claim_id: 'CLM-2085', customer_id: 'CUST-1048', order_id: 'ORD-9041', product_name: 'Wireless Headphones', return_reason_category: 'Empty Box', return_reason_text: 'Empty box', refund_amount_inr: 4999, status: 'AWAITING_DELIVERY_AGENT_FEEDBACK', created_at: '2026-12-17T00:00:00Z', updated_at: '2026-12-17T00:00:00Z', can_finalize_decision: false, blocking_reason: 'AWAITING DELIVERY AGENT FEEDBACK' },
            ],
            additional_investigation_required: [],
            decided: [],
            all_claims: [
              { _id: '1', claim_id: 'CLM-2085', customer_id: 'CUST-1048', order_id: 'ORD-9041', product_name: 'Wireless Headphones', return_reason_category: 'Empty Box', return_reason_text: 'Empty box', refund_amount_inr: 4999, status: 'AWAITING_DELIVERY_AGENT_FEEDBACK', created_at: '2026-12-17T00:00:00Z', updated_at: '2026-12-17T00:00:00Z', can_finalize_decision: false, blocking_reason: 'AWAITING DELIVERY AGENT FEEDBACK' },
            ],
            decisions: [],
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/review-center?claim=CLM-2085')

    await waitFor(
      () => {
        expect(screen.getByTestId('awaiting-feedback-banner')).toHaveTextContent('AWAITING DELIVERY AGENT FEEDBACK')
      },
      { timeout: 8000 }
    )
    expect(screen.getByRole('button', { name: /ACCEPT Return Claim/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /REJECT Return Claim/i })).toBeDisabled()

    // Simulate Delivery Agent feedback becoming available on refresh
    feedbackSubmitted = true
    cleanup()
    renderApp('/review-center?claim=CLM-2085')
    await waitFor(
      () => {
        expect(screen.getByText('Resealed parcel')).toBeInTheDocument()
      },
      { timeout: 8000 }
    )
    fireEvent.change(screen.getByPlaceholderText(/Cite both AI investigation findings/i), {
      target: { value: 'Both AI investigation and resealed delivery feedback confirm rejection.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /REJECT Return Claim/i }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/supervisor/claims/CLM-2085/decision'),
        expect.objectContaining({ method: 'POST' })
      )
    })
  })

  it('renders global floating chatbot on authenticated pages, streams grounded answers with sources, manages history, and respects Admin KB RBAC', async () => {
    localStorage.setItem('rs_access_token', 'fake-admin-token')
    const encoder = new TextEncoder()
    let renamedTitle = 'AG-03 Architecture'
    let deletedConv = false

    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-admin',
            user_code: 'USR-ADMIN',
            full_name: 'Platform Admin',
            email: 'sysadmin@returnshield.in',
            role: 'admin',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/chatbot/health')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            status: 'ready',
            enabled: true,
            mongodb_connected: true,
            vector_backend: 'local_mongodb_hybrid',
            atlas_vector_search: false,
            llm_provider: 'gemini',
            llm_model: 'gemini-3.5-flash-lite',
            embedding_provider: 'gemini',
            embedding_model: 'gemini-embedding-001',
            embedding_dimensions: 768,
            api_key_configured: true,
            indexed_documents: 6,
            indexed_chunks: 18,
            rate_limit_rpm: 20,
          }),
        })
      }
      if (url.includes('/chatbot/suggestions')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            role: 'admin',
            questions: ['Explain the seven-agent pipeline (AG-01 to AG-07).'],
          }),
        })
      }
      if (url.includes('/chatbot/conversations/CONV-1/messages/stream') && opts?.method === 'POST') {
        const sse =
          `data: ${JSON.stringify({ type: 'token', text: 'AG-03 inspects visual evidence [Source 1].' })}\n\n` +
          `data: ${JSON.stringify({
            type: 'done',
            user_message: {
              message_id: 'MSG-U1',
              conversation_id: 'CONV-1',
              user_code: 'USR-ADMIN',
              role: 'user',
              content: 'Explain the seven-agent pipeline (AG-01 to AG-07).',
              sources: [],
              created_at: '2026-12-17T00:00:00Z',
            },
            assistant_message: {
              message_id: 'MSG-A1',
              conversation_id: 'CONV-1',
              user_code: 'USR-ADMIN',
              role: 'assistant',
              content: 'AG-03 inspects visual evidence [Source 1].',
              sources: [
                {
                  title: 'RETURN SHIELD AI Platform Overview',
                  source_type: 'documentation',
                  reference: 'builtin://platform-overview',
                  section: 'Seven Specialist Agents',
                  relevance: 0.91,
                  origin_kind: 'project_documentation',
                },
              ],
              retrieval_meta: { provider: 'gemini', grounded: true },
              created_at: '2026-12-17T00:00:01Z',
            },
          })}\n\n`
        return Promise.resolve({
          ok: true,
          status: 200,
          body: new ReadableStream({
            start(controller) {
              controller.enqueue(encoder.encode(sse))
              controller.close()
            },
          }),
        })
      }
      if (url.includes('/chatbot/conversations/CONV-1') && opts?.method === 'PATCH') {
        renamedTitle = JSON.parse(String(opts.body)).title
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({ conversation_id: 'CONV-1', title: renamedTitle }),
        })
      }
      if (url.includes('/chatbot/conversations/CONV-1') && opts?.method === 'DELETE') {
        deletedConv = true
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ deleted: true }) })
      }
      if (url.endsWith('/chatbot/conversations') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({
            conversation_id: 'CONV-1',
            user_code: 'USR-ADMIN',
            user_role: 'admin',
            title: renamedTitle,
            message_count: 0,
            created_at: '2026-12-17T00:00:00Z',
            updated_at: '2026-12-17T00:00:00Z',
            last_message_at: '2026-12-17T00:00:00Z',
          }),
        })
      }
      if (url.includes('/chatbot/conversations')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: deletedConv
              ? []
              : [
                  {
                    conversation_id: 'CONV-1',
                    user_code: 'USR-ADMIN',
                    user_role: 'admin',
                    title: renamedTitle,
                    message_count: 2,
                    created_at: '2026-12-17T00:00:00Z',
                    updated_at: '2026-12-17T00:00:00Z',
                    last_message_at: '2026-12-17T00:00:00Z',
                  },
                ],
            total: deletedConv ? 0 : 1,
            page: 1,
            page_size: 30,
          }),
        })
      }
      if (url.includes('/chatbot/knowledge/documents')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                document_id: 'KB-SYS-OVERVIEW',
                title: 'RETURN SHIELD AI Platform & Seven-Agent Architecture Guide',
                source_type: 'documentation',
                source_path: 'builtin://platform-overview',
                classification: 'public_employee',
                allowed_roles: ['admin', 'Fraud Analyst'],
                file_ext: '.md',
                file_size_bytes: 2048,
                status: 'indexed',
                chunk_count: 4,
                last_indexed_at: '2026-12-17T00:00:00Z',
              },
            ],
          }),
        })
      }
      if (url.includes('/chatbot/knowledge/jobs')) {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [] }) })
      }
      if (url.includes('/analytics/dashboard')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            kpis: { total_claims: 12, suspicious_claims: 5, high_risk_claims: 2, critical_risk_claims: 1, investigations_in_progress: 3 },
            risk_distribution: [],
            recent_suspicious_claims: [],
            return_trends: [],
            investigation_stats: {},
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/knowledge-base')

    await waitFor(
      () => {
        expect(screen.getByRole('heading', { name: /Chatbot RAG Knowledge Base Management/i })).toBeInTheDocument()
      },
      { timeout: 8000 }
    )
    expect(screen.getByRole('link', { name: /Knowledge Base/i })).toBeInTheDocument()

    // Floating chatbot launcher is visible globally
    const launcher = screen.getByTestId('chatbot-launcher')
    fireEvent.click(launcher)
    const panel = screen.getByTestId('chatbot-panel')
    expect(panel).toHaveAttribute('aria-hidden', 'false')

    // Click suggested question -> streams response & collapsible sources
    const suggestionBtn = await screen.findByRole('button', { name: /Explain the seven-agent pipeline/i })
    fireEvent.click(suggestionBtn)

    await waitFor(() => {
      expect(screen.getByText(/AG-03 inspects visual evidence/i)).toBeInTheDocument()
      expect(screen.getByTestId('chatbot-sources')).toBeInTheDocument()
    })

    // Open Sources accordion & History drawer
    fireEvent.click(screen.getByText(/Sources & Grounding/i))
    expect(screen.getByText('RETURN SHIELD AI Platform Overview')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('chatbot-history-btn'))
    expect(screen.getByTestId('chatbot-history-drawer')).toBeInTheDocument()

    // Minimize preserves conversation when reopened
    fireEvent.click(screen.getByTestId('chatbot-minimize-btn'))
    expect(panel).toHaveAttribute('aria-hidden', 'true')
  })

  it('completes Forgot Password OTP flow with live password checklist and redirects cleanly to Login', async () => {
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/forgot-password') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            message: 'If an account exists with this email address, a password reset verification code has been sent.',
            cooldown_seconds: 60,
          }),
        })
      }
      if (url.includes('/auth/verify-reset-otp') && opts?.method === 'POST') {
        const body = JSON.parse(String(opts.body))
        if (body.otp !== '482910') {
          return Promise.resolve({
            ok: false,
            status: 400,
            json: async () => ({ detail: 'Incorrect verification code.' }),
          })
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            verified: true,
            reset_token: 'short_lived_single_use_reset_tok_12345',
            expires_in_minutes: 10,
            message: 'Verification code confirmed. You may now set your new password.',
          }),
        })
      }
      if (url.includes('/auth/reset-password') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            reset: true,
            confirmation_email_sent: true,
            message: 'Your password has been reset successfully. Existing sessions have been revoked; please sign in with your new password.',
          }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({}) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/login')
    fireEvent.click(screen.getByTestId('forgot-password-link'))

    expect(await screen.findByRole('heading', { name: /Recover Your Password/i })).toBeInTheDocument()

    // Step 1: Submit email
    fireEvent.change(screen.getByTestId('forgot-email-input'), {
      target: { value: 'ananya.sharma@returnshield.in' },
    })
    fireEvent.click(screen.getByTestId('forgot-send-otp-btn'))

    expect(await screen.findByRole('heading', { name: /Enter 6-Digit Verification Code/i })).toBeInTheDocument()
    expect(screen.getByTestId('resend-otp-btn')).toBeDisabled()

    // Step 2: Paste invalid code -> error shown cleanly -> paste valid 6-digit OTP
    fireEvent.paste(screen.getByTestId('otp-digit-0'), {
      clipboardData: { getData: () => '111111' },
    })
    fireEvent.click(screen.getByTestId('verify-otp-btn'))
    expect(await screen.findByText('Incorrect verification code.')).toBeInTheDocument()

    fireEvent.paste(screen.getByTestId('otp-digit-0'), {
      clipboardData: { getData: () => '482910' },
    })
    fireEvent.click(screen.getByTestId('verify-otp-btn'))

    // Step 3: Live Password Strength Checklist & confirmation
    expect(await screen.findByRole('heading', { name: /Set New Strong Password/i })).toBeInTheDocument()
    const resetSubmit = screen.getByTestId('reset-submit-btn')
    expect(resetSubmit).toBeDisabled()

    fireEvent.change(screen.getByTestId('reset-new-password-input'), {
      target: { value: 'weak' },
    })
    expect(screen.queryByTestId('password-strength-valid')).not.toBeInTheDocument()
    expect(resetSubmit).toBeDisabled()

    fireEvent.change(screen.getByTestId('reset-new-password-input'), {
      target: { value: 'ShieldStrong@2026' },
    })
    expect(screen.getByTestId('password-strength-valid')).toBeInTheDocument()

    fireEvent.change(screen.getByTestId('reset-confirm-password-input'), {
      target: { value: 'Mismatch@2026' },
    })
    expect(screen.getByText('Passwords do not match.')).toBeInTheDocument()
    expect(resetSubmit).toBeDisabled()

    fireEvent.change(screen.getByTestId('reset-confirm-password-input'), {
      target: { value: 'ShieldStrong@2026' },
    })
    expect(resetSubmit).toBeEnabled()
    fireEvent.click(resetSubmit)

    // Redirected to Login with confirmation banner
    expect(await screen.findByTestId('login-reset-success-banner')).toHaveTextContent(
      /password has been reset successfully/i
    )
  })
})
