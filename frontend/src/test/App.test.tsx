import React from 'react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '@/context/AuthContext'
import { ThemeProvider } from '@/context/ThemeContext'
import { App } from '@/App'
import { getChartTheme } from '@/utils/chartTheme'

function renderApp(initialRoute = '/login') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialRoute]}>
        <AuthProvider>
          <ThemeProvider>
            <App />
          </ThemeProvider>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  )
}

describe('Return Shield AI Frontend Tests', () => {
  beforeEach(() => {
    localStorage.clear()
    sessionStorage.clear()
    document.documentElement.removeAttribute('data-theme')
    document.documentElement.classList.remove('dark')
    if (typeof globalThis.ResizeObserver === 'undefined') {
      globalThis.ResizeObserver = class ResizeObserver {
        observe() {}
        unobserve() {}
        disconnect() {}
      }
    }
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
    expect(screen.getByText('Welcome Back')).toBeInTheDocument()
    expect(screen.getByText(/Sign in to your account to continue/i)).toBeInTheDocument()
    expect(screen.getByText(/AI-Powered Investigation/i)).toBeInTheDocument()
    expect(screen.getByText(/Fraud Network Analysis/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Continue with Google/i })).not.toBeInTheDocument()

    const pwInput = screen.getByPlaceholderText('Password') as HTMLInputElement
    expect(pwInput.type).toBe('password')
    fireEvent.click(screen.getByRole('button', { name: /Show password/i }))
    expect(pwInput.type).toBe('text')

    const submitBtn = screen.getByTestId('login-submit-btn')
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
    fireEvent.click(screen.getByTestId('login-submit-btn'))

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
      expect(screen.getByTestId('email-delivery-status-badge')).toHaveTextContent('SMTP Accepted · Inbox Unverified')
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

    expect(await screen.findByRole('heading', { name: /Forgot Your Password\?/i })).toBeInTheDocument()

    // Step 1: Submit email
    fireEvent.change(screen.getByTestId('forgot-email-input'), {
      target: { value: 'ananya.sharma@returnshield.in' },
    })
    fireEvent.click(screen.getByTestId('forgot-send-otp-btn'))

    expect(await screen.findByRole('heading', { name: /Verify Your Identity/i })).toBeInTheDocument()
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
    expect(await screen.findByRole('heading', { name: /Create a New Password/i })).toBeInTheDocument()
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

    // Success panel shown with Return to Sign In button
    expect(await screen.findByTestId('reset-success-panel')).toHaveTextContent(
      /password has been reset successfully/i
    )
    fireEvent.click(screen.getByTestId('reset-return-login-btn'))

    // Redirected to Login with confirmation banner
    expect(await screen.findByTestId('login-reset-success-banner')).toHaveTextContent(
      /password has been reset successfully/i
    )
  })

  it('supports Excel Bulk Return Claim Import preview, error report download, confirmation, and import history on ReturnClaimsPage', async () => {
    localStorage.setItem('rs_access_token', 'fake-analyst-token')
    const fetchMock = vi.fn((url: string, opts?: RequestInit) => {
      if (url.includes('/auth/me')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            id: 'u-an',
            user_code: 'USR-ANANYA-04',
            full_name: 'Ananya Sharma',
            email: 'ananya.sharma@returnshield.in',
            role: 'Senior Fraud Analyst',
            is_active: true,
            created_at: '2026-01-01T00:00:00Z',
          }),
        })
      }
      if (url.includes('/claims/bulk-import/preview') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            preview_id: 'PRV-TEST-01',
            filename: 'claims_batch.xlsx',
            total_rows: 2,
            valid_rows: 1,
            invalid_rows: 1,
            duplicate_rows: 0,
            can_confirm: true,
            error_report_available: true,
            expires_at: '2026-12-18T12:00:00Z',
            rows: [
              {
                row_number: 2,
                status: 'valid',
                customer_name: 'Aarav Kulkarni',
                customer_email: 'aarav@example.in',
                order_id: 'ORD-8811',
                product_sku: 'WH-400BLK',
                return_reason_category: 'Empty Box',
                refund_amount_inr: 4999,
                missing_fields: [],
                errors: [],
              },
              {
                row_number: 3,
                status: 'invalid',
                customer_name: 'Invalid Row',
                customer_email: 'bad-email',
                order_id: 'ORD-8812',
                product_sku: 'WH-400BLK',
                return_reason_category: 'Empty Box',
                refund_amount_inr: null,
                missing_fields: ['refund_amount_inr'],
                errors: ["Invalid customer_email 'bad-email'."],
              },
            ],
          }),
        })
      }
      if (url.includes('/claims/bulk-import/confirm') && opts?.method === 'POST') {
        return Promise.resolve({
          ok: true,
          status: 201,
          json: async () => ({
            import_id: 'IMP-TEST-01',
            preview_id: 'PRV-TEST-01',
            filename: 'claims_batch.xlsx',
            uploaded_by_user_code: 'USR-ANANYA-04',
            uploaded_by_email: 'ananya.sharma@returnshield.in',
            total_rows: 2,
            valid_rows: 1,
            invalid_rows: 1,
            duplicate_rows: 0,
            successful_count: 1,
            failed_count: 1,
            assignments_completed: 1,
            assignments_pending: 0,
            status: 'completed_with_warnings',
            imported_claim_ids: ['CLM-8811'],
            created_claim_summaries: [
              {
                claim_id: 'CLM-8811',
                order_id: 'ORD-8811',
                customer_id: 'CUST-8811',
                product_sku: 'WH-400BLK',
                status: 'DELIVERY_AGENT_ASSIGNED',
                assignment_status: 'assigned',
                assigned_delivery_agent_id: 'USR-DLV-01',
                delivery_agent_name: 'Vikramjeet Verma',
              },
            ],
            created_at: '2026-12-18T09:00:00Z',
          }),
        })
      }
      if (url.includes('/claims/bulk-import/history')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              {
                import_id: 'IMP-TEST-01',
                preview_id: 'PRV-TEST-01',
                filename: 'claims_batch.xlsx',
                uploaded_by_user_code: 'USR-ANANYA-04',
                uploaded_by_email: 'ananya.sharma@returnshield.in',
                total_rows: 2,
                valid_rows: 1,
                invalid_rows: 1,
                duplicate_rows: 0,
                successful_count: 1,
                failed_count: 1,
                assignments_completed: 1,
                assignments_pending: 0,
                status: 'completed_with_warnings',
                imported_claim_ids: ['CLM-8811'],
                created_at: '2026-12-18T09:00:00Z',
              },
            ],
          }),
        })
      }
      if (url.includes('/claims?')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({ items: [], total: 0, page: 1, page_size: 8, total_pages: 1 }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/claims')
    fireEvent.click(await screen.findByTestId('bulk-import-open-btn'))
    expect(await screen.findByTestId('bulk-import-modal')).toBeInTheDocument()
    expect(screen.queryByTestId('bulk-tab-upload')).not.toBeInTheDocument()
    expect(screen.queryByText(/Upload & Preview/i)).not.toBeInTheDocument()

    const fileInput = screen.getByTestId('bulk-file-input') as HTMLInputElement
    const xlsxFile = new File([new Uint8Array([80, 75, 3, 4])], 'claims_batch.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    })
    fireEvent.change(fileInput, { target: { files: [xlsxFile] } })

    expect(await screen.findByTestId('bulk-preview-section')).toBeInTheDocument()
    expect(screen.getByTestId('preview-total-rows')).toHaveTextContent('2')
    expect(screen.getByTestId('preview-valid-rows')).toHaveTextContent('1')
    expect(screen.getByTestId('preview-invalid-rows')).toHaveTextContent('1')
    expect(screen.getByTestId('bulk-error-report-btn')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('bulk-confirm-import-btn'))
    expect(await screen.findByTestId('bulk-import-result-banner')).toHaveTextContent('IMP-TEST-01')
    expect(screen.getByText('CLM-8811')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('bulk-tab-history'))
    expect(await screen.findByTestId('bulk-history-section')).toBeInTheDocument()
  })

  it('hides claim creation and bulk import controls from Admin while exposing safe pagination offset', async () => {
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
              email: 'admin@returnshield.in',
              role: 'admin',
              is_active: true,
              access_status: 'allowed',
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/claims?')) {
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
                  product_name: 'Wireless Headphones',
                  return_reason_category: 'Damaged in Transit',
                  return_reason_text: 'Hinge cracked',
                  refund_amount_inr: 4999,
                  status: 'DELIVERY_AGENT_ASSIGNED',
                  risk_score: 67,
                  risk_category: 'High',
                  created_at: '2026-12-14T09:00:00Z',
                  updated_at: '2026-12-14T09:00:00Z',
                },
              ],
              total: 12,
              page: 1,
              page_size: 8,
              total_pages: 2,
            }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/claims')

    expect(await screen.findByText('CLM-2085')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Create Claim/i })).not.toBeInTheDocument()
    expect(screen.queryByTestId('bulk-import-open-btn')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /New Customer \+ Order/i })).not.toBeInTheDocument()
    expect(screen.getByTestId('claims-pagination-controls').closest('footer')).toHaveAttribute('data-chatbot-avoid', 'true')
    expect(screen.getByTestId('chatbot-launcher')).toBeInTheDocument()
  })

  it('discovers and searches dynamic qualifying clusters in Fraud Network Graph without hardcoded limits', async () => {
    localStorage.setItem('rs_access_token', 'fake-analyst-token')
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
              access_status: 'allowed',
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/graph')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              nodes: [],
              edges: [],
              node_count: 42,
              edge_count: 55,
              total_clusters: 4,
              suspicious_clusters: [
                {
                  cluster_id: 'Cluster #1',
                  cluster_label: 'CUST-1048, CUST-1402',
                  primary_customer_id: 'CUST-1048',
                  node_count: 20,
                  customer_count: 2,
                  entity_count: 18,
                  customer_ids: ['CUST-1048', 'CUST-1402'],
                  flagged_accounts: ['CUST-1402'],
                  shared_devices: ['DEV-44109'],
                  shared_ips: ['IP-103.42.88.19'],
                  qualification_reason: '1 shared device(s); 1 shared IP(s)',
                  note: 'Shared identifiers indicate linkage requiring review, not standalone proof of fraud.',
                },
                {
                  cluster_id: 'Cluster #2',
                  cluster_label: 'CUST-1530, CUST-1892',
                  primary_customer_id: 'CUST-1530',
                  node_count: 10,
                  customer_count: 2,
                  entity_count: 8,
                  customer_ids: ['CUST-1530', 'CUST-1892'],
                  flagged_accounts: [],
                  shared_devices: [],
                  shared_ips: ['IP-106.51.74.12'],
                  qualification_reason: '1 shared IP(s)',
                  note: 'Shared identifiers indicate linkage requiring review.',
                },
                {
                  cluster_id: 'Cluster #3',
                  cluster_label: 'CUST-5511, CUST-5512',
                  primary_customer_id: 'CUST-5511',
                  node_count: 6,
                  customer_count: 2,
                  entity_count: 4,
                  customer_ids: ['CUST-5511', 'CUST-5512'],
                  flagged_accounts: [],
                  shared_devices: ['DEV-NEW-55'],
                  shared_ips: [],
                  qualification_reason: '1 shared device(s)',
                  note: 'Shared identifiers indicate linkage requiring review.',
                },
                {
                  cluster_id: 'Cluster #4',
                  cluster_label: 'CUST-7701, CUST-7702',
                  primary_customer_id: 'CUST-7701',
                  node_count: 6,
                  customer_count: 2,
                  entity_count: 4,
                  customer_ids: ['CUST-7701', 'CUST-7702'],
                  flagged_accounts: [],
                  shared_devices: [],
                  shared_ips: ['IP-45.10.22.9'],
                  qualification_reason: '1 shared IP(s)',
                  note: 'Shared identifiers indicate linkage requiring review.',
                },
              ],
              guardrail_note: 'Relational indicators only.',
            }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/fraud-network')

    expect(await screen.findByTestId('total-clusters-count')).toHaveTextContent('4 total')
    const select = screen.getByLabelText('Customer cluster') as HTMLSelectElement
    expect(select.options.length).toBe(5) // All + 4 clusters
    expect(screen.getAllByText(/CUST-7701, CUST-7702/).length).toBeGreaterThanOrEqual(2)

    // Search filters qualifying clusters dynamically
    fireEvent.change(screen.getByLabelText('Filter qualifying clusters'), { target: { value: 'DEV-NEW-55' } })
    expect(select.options.length).toBe(2) // All + Cluster #3
    expect(screen.queryByText(/Accounts: CUST-7701/)).not.toBeInTheDocument()
  })

  it('previews ZIP evidence package counts, unreferenced warnings, and thumbnails inside BulkImportModal', async () => {
    localStorage.setItem('rs_access_token', 'fake-analyst-token')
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
              access_status: 'allowed',
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/claims/bulk-import/preview') && !url.includes('/image/')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              preview_id: 'PRV-ZIP-01',
              filename: 'claims_evidence.zip',
              is_zip_package: true,
              workbook_name: 'return_claims.xlsx',
              total_rows: 2,
              valid_rows: 1,
              invalid_rows: 1,
              duplicate_rows: 0,
              total_evidence_images: 4,
              matched_evidence_images: 2,
              missing_image_references: 1,
              unreferenced_image_files: ['extra_orphan.png'],
              invalid_or_corrupted_images: 1,
              invalid_image_details: [{ filename: 'bad.jpg', error: 'Corrupted JPEG bytes' }],
              can_confirm: true,
              error_report_available: true,
              rows: [
                {
                  row_number: 2,
                  status: 'valid',
                  customer_name: 'Kiran Verma',
                  customer_email: 'kiran@example.in',
                  order_id: 'ORD-7011',
                  product_sku: 'WH-400BLK',
                  return_reason_category: 'Damaged in Transit',
                  refund_amount_inr: 4999,
                  evidence_filenames: ['photo1.jpg', 'photo2.png'],
                  evidence_status: 'matched',
                  evidence_items: [
                    { filename: 'photo1.jpg', valid: true, image_key: 'IMG-AAA111', format: 'JPEG', width: 320, height: 240 },
                    { filename: 'photo2.png', valid: true, image_key: 'IMG-BBB222', format: 'PNG', width: 320, height: 240 },
                  ],
                  missing_fields: [],
                  errors: [],
                },
                {
                  row_number: 3,
                  status: 'invalid',
                  customer_name: 'Maya Sen',
                  customer_email: 'maya@example.in',
                  order_id: 'ORD-7012',
                  product_sku: 'SM-WATCH9',
                  return_reason_category: 'Empty Box',
                  refund_amount_inr: 12999,
                  evidence_filenames: ['missing.jpg'],
                  evidence_status: 'missing_or_invalid',
                  evidence_items: [{ filename: 'missing.jpg', valid: false, error: 'Missing in evidence/ folder' }],
                  missing_fields: [],
                  errors: ["Missing evidence image 'missing.jpg': not found inside ZIP evidence/ folder."],
                },
              ],
              expires_at: '2026-12-18T12:30:00Z',
            }),
          })
        }
        if (url.includes('/image/IMG-')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            blob: async () => new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' }),
          })
        }
        if (url.includes('/claims?')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({ items: [], total: 0, page: 1, page_size: 8, total_pages: 1 }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/claims')
    fireEvent.click(await screen.findByTestId('bulk-import-open-btn'))
    expect(screen.getByTestId('bulk-download-zip-template-btn')).toBeInTheDocument()

    const fileInput = screen.getByTestId('bulk-file-input') as HTMLInputElement
    const zipFile = new File([new Uint8Array([80, 75, 3, 4])], 'claims_evidence.zip', { type: 'application/zip' })
    fireEvent.change(fileInput, { target: { files: [zipFile] } })

    expect(await screen.findByTestId('zip-evidence-summary')).toBeInTheDocument()
    expect(screen.getByTestId('zip-total-images')).toHaveTextContent('Total Images: 4')
    expect(screen.getByTestId('zip-matched-images')).toHaveTextContent('Matched: 2')
    expect(screen.getByTestId('zip-missing-images')).toHaveTextContent('Missing Refs: 1')
    expect(screen.getByTestId('zip-unreferenced-images')).toHaveTextContent('Unreferenced: 1')
    expect(screen.getByTestId('zip-invalid-images')).toHaveTextContent('Invalid/Corrupted: 1')
    expect(screen.getByText(/extra_orphan\.png/)).toBeInTheDocument()
    expect(screen.getByText('photo1.jpg')).toBeInTheDocument()
    expect(screen.getByText('photo2.png')).toBeInTheDocument()
  })

  it('displays Customer-Submitted Evidence separately from Delivery Agent Inspection photos in Supervisor Review Center', async () => {
    localStorage.setItem('rs_access_token', 'fake-supervisor-token')
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string) => {
        if (url.includes('/auth/me')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              id: 'u-sup',
              user_code: 'USR-SUP-01',
              full_name: 'Vikram Nair',
              email: 'vikram.nair@returnshield.in',
              role: 'Investigation Supervisor',
              is_active: true,
              access_status: 'allowed',
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/supervisor/reviews')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              ready_for_review: [],
              awaiting_feedback: [],
              additional_investigation_required: [],
              decided: [],
              all_claims: [
                {
                  _id: '1',
                  claim_id: 'CLM-8402',
                  customer_id: 'CUST-8402',
                  order_id: 'ORD-8402',
                  product_name: 'Smart Watch Pro',
                  return_reason_category: 'Empty Box',
                  return_reason_text: 'Empty box claim',
                  refund_amount_inr: 12999,
                  status: 'READY_FOR_SUPERVISOR_REVIEW',
                  risk_score: 72,
                  risk_category: 'High',
                  created_at: '2026-12-18T00:00:00Z',
                  updated_at: '2026-12-18T00:00:00Z',
                },
              ],
              decisions: [],
            }),
          })
        }
        if (url.includes('/supervisor/claims/CLM-8402')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              claim: {
                _id: '1',
                claim_id: 'CLM-8402',
                customer_id: 'CUST-8402',
                order_id: 'ORD-8402',
                product_name: 'Smart Watch Pro',
                return_reason_category: 'Empty Box',
                return_reason_text: 'Empty box claim',
                refund_amount_inr: 12999,
                status: 'READY_FOR_SUPERVISOR_REVIEW',
                delivery_feedback_status: 'submitted',
                investigation_notes: [],
                created_at: '2026-12-18T00:00:00Z',
                updated_at: '2026-12-18T00:00:00Z',
              },
              customer: { full_name: 'E2E Cust 2', customer_id: 'CUST-8402' },
              order: { order_id: 'ORD-8402' },
              investigation: { summary: 'Investigated.' },
              agent_executions: [],
              risk_assessment: { composite_score: 72, risk_category: 'High' },
              evidence: [
                {
                  evidence_id: 'EVD-CUST-1',
                  claim_id: 'CLM-8402',
                  filename: 'EVD_c2_a.jpg',
                  original_filename: 'c2_a.jpg',
                  content_type: 'image/jpeg',
                  evidence_category: 'customer_submitted_evidence',
                  evidence_source: 'customer_submitted_bulk_import',
                  uploaded_by_role: 'Customer (Imported by Analyst)',
                  sha256: 'abc123',
                  file_size_bytes: 1200,
                  uploaded_by: 'ananya.sharma@returnshield.in',
                  uploaded_at: '2026-12-18T00:00:00Z',
                  analysis: {},
                },
                {
                  evidence_id: 'EVD-DLV-1',
                  claim_id: 'CLM-8402',
                  filename: 'courier_doorstep.png',
                  original_filename: 'courier_doorstep.png',
                  content_type: 'image/png',
                  evidence_category: 'delivery_inspection_evidence',
                  evidence_source: 'delivery_agent_inspection',
                  uploaded_by_role: 'Delivery Agent',
                  sha256: 'def456',
                  file_size_bytes: 1400,
                  uploaded_by: 'delivery.pune01@returnshield.in',
                  uploaded_at: '2026-12-18T01:00:00Z',
                  analysis: {},
                },
              ],
              delivery_agent: { full_name: 'Vikramjeet Verma', user_code: 'USR-DLV-01' },
              delivery_feedback: [
                {
                  feedback_id: 'FDB-01',
                  inspection_status: 'Empty Package Observed',
                  product_condition: 'Missing Item',
                  packaging_condition: 'Tampered Seal',
                  tampering_or_usage_flag: 'Empty Box Evidence',
                  observations: 'Courier inspection confirms tray empty.',
                  submitted_at: '2026-12-18T01:00:00Z',
                  evidence_ids: ['EVD-DLV-1'],
                },
              ],
              latest_delivery_feedback: {
                feedback_id: 'FDB-01',
                inspection_status: 'Empty Package Observed',
                product_condition: 'Missing Item',
                packaging_condition: 'Tampered Seal',
                tampering_or_usage_flag: 'Empty Box Evidence',
                observations: 'Courier inspection confirms tray empty.',
                submitted_at: '2026-12-18T01:00:00Z',
                evidence_ids: ['EVD-DLV-1'],
              },
              supervisor_decisions: [],
              can_finalize_decision: true,
              blocking_reason: null,
            }),
          })
        }
        if (url.includes('/evidence/file/')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            blob: async () => new Blob([new Uint8Array([137, 80, 78, 71])], { type: 'image/png' }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/review-center?claim=CLM-8402')

    const custGrid = await screen.findByTestId('supervisor-customer-evidence-grid')
    expect(custGrid).toHaveTextContent('Customer Submitted')
    expect(custGrid).toHaveTextContent('c2_a.jpg')
    expect(custGrid).not.toHaveTextContent('courier_doorstep.png')
    expect(screen.getByText('Empty Package Observed')).toBeInTheDocument()
  })

  it('validates and submits redesigned Change Password modal cleanly and respects Remember Me session storage', async () => {
    localStorage.setItem('rs_access_token', 'fake-token-123')
    vi.stubGlobal(
      'fetch',
      vi.fn((url: string, opts?: RequestInit) => {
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
              access_status: 'allowed',
              created_at: '2026-01-01T00:00:00Z',
            }),
          })
        }
        if (url.includes('/claims?')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              items: [],
              total: 0,
              page: 1,
              page_size: 8,
              total_pages: 1,
            }),
          })
        }
        if (url.includes('/auth/login') && opts?.method === 'POST') {
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              access_token: 'sess-only-token',
              token_type: 'bearer',
              expires_in_minutes: 60,
              user: {
                id: 'u1',
                user_code: 'USR-ANANYA-04',
                full_name: 'Ananya Sharma',
                email: 'ananya.sharma@returnshield.in',
                role: 'Senior Fraud Analyst',
                is_active: true,
                access_status: 'allowed',
                created_at: '2026-01-01T00:00:00Z',
              },
            }),
          })
        }
        if (url.includes('/auth/change-password') && opts?.method === 'POST') {
          const body = JSON.parse(String(opts.body))
          if (body.current_password !== 'Analyst@1234') {
            return Promise.resolve({
              ok: false,
              status: 400,
              json: async () => ({ detail: 'Current password is incorrect.' }),
            })
          }
          return Promise.resolve({
            ok: true,
            status: 200,
            json: async () => ({
              changed: true,
              message: 'Password updated successfully. Please sign in again with your new password.',
            }),
          })
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
      })
    )

    renderApp('/claims')
    const userMenuBtn = await screen.findByRole('button', { name: /Ananya Sharma/i })
    fireEvent.click(userMenuBtn)
    fireEvent.click(screen.getByRole('button', { name: /Change Password/i }))

    const modal = await screen.findByTestId('change-password-modal')
    expect(modal).toBeInTheDocument()

    const submit = screen.getByTestId('change-pw-submit-btn')
    expect(submit).toBeDisabled()

    // Weak password keeps button disabled
    fireEvent.change(screen.getByTestId('change-pw-current-input'), { target: { value: 'WrongPass@1' } })
    fireEvent.change(screen.getByTestId('change-pw-new-input'), { target: { value: 'weak' } })
    expect(submit).toBeDisabled()

    // Strong mismatch shows inline mismatch
    fireEvent.change(screen.getByTestId('change-pw-new-input'), { target: { value: 'ShieldStrong@99' } })
    fireEvent.change(screen.getByTestId('change-pw-confirm-input'), { target: { value: 'Mismatch@99' } })
    expect(screen.getByText('Passwords do not match.')).toBeInTheDocument()
    expect(submit).toBeDisabled()

    // Wrong current password displays backend error
    fireEvent.change(screen.getByTestId('change-pw-confirm-input'), { target: { value: 'ShieldStrong@99' } })
    expect(submit).toBeEnabled()
    fireEvent.click(submit)
    expect(await screen.findByText('Current password is incorrect.')).toBeInTheDocument()

    // Correct current password updates & redirects to redesigned Login with banner
    fireEvent.change(screen.getByTestId('change-pw-current-input'), { target: { value: 'Analyst@1234' } })
    fireEvent.click(submit)
    expect(await screen.findByTestId('login-reset-success-banner')).toHaveTextContent(
      /Password updated successfully/i
    )

    // Unchecking Remember Me stores token in sessionStorage instead of localStorage
    const rememberBox = screen.getByTestId('login-remember-checkbox') as HTMLInputElement
    expect(rememberBox.checked).toBe(true)
    fireEvent.click(rememberBox)
    expect(rememberBox.checked).toBe(false)
    fireEvent.change(screen.getByPlaceholderText('Password'), { target: { value: 'ShieldStrong@99' } })
    fireEvent.click(screen.getByTestId('login-submit-btn'))
    await waitFor(() => {
      expect(sessionStorage.getItem('rs_access_token')).toBe('sess-only-token')
      expect(localStorage.getItem('rs_access_token')).toBeNull()
    })
  })

  it('isolates theme preferences per employee across login, refresh, toggle, and logout', async () => {
    const dbPrefs: Record<string, { theme: 'dark' | 'light'; is_default: boolean }> = {
      'ananya.sharma@returnshield.in': { theme: 'dark', is_default: false },
      'vikram.rao@returnshield.in': { theme: 'dark', is_default: false },
    }
    const tokenOwner: Record<string, string> = {
      'tok-ananya': 'ananya.sharma@returnshield.in',
      'tok-vikram': 'vikram.rao@returnshield.in',
    }
    const usersByEmail: Record<string, any> = {
      'ananya.sharma@returnshield.in': {
        id: 'u-ananya',
        user_code: 'USR-ANANYA-04',
        full_name: 'Ananya Sharma',
        email: 'ananya.sharma@returnshield.in',
        role: 'Senior Fraud Analyst',
        is_active: true,
        access_status: 'allowed',
        created_at: '2026-01-01T00:00:00Z',
      },
      'vikram.rao@returnshield.in': {
        id: 'u-vikram',
        user_code: 'USR-VIKRAM-02',
        full_name: 'Vikram Rao',
        email: 'vikram.rao@returnshield.in',
        role: 'Investigation Supervisor',
        is_active: true,
        access_status: 'allowed',
        created_at: '2026-01-01T00:00:00Z',
      },
    }

    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = (init?.method || 'GET').toUpperCase()
        const reqHeaders = new Headers(init?.headers)
        const authHdr = reqHeaders.get('Authorization') || ''
        const token = authHdr.replace(/^Bearer\s+/i, '')
        const activeEmail = tokenOwner[token]

        if (url.includes('/api/v1/auth/login') && method === 'POST') {
          const body = JSON.parse(String(init?.body || '{}'))
          const email = String(body.email || '').toLowerCase()
          const tok = email.includes('vikram') ? 'tok-vikram' : 'tok-ananya'
          return {
            ok: true,
            status: 200,
            json: async () => ({
              access_token: tok,
              token_type: 'bearer',
              expires_in_minutes: 480,
              user: { ...usersByEmail[email], preferences: dbPrefs[email] },
            }),
          }
        }
        if (url.includes('/api/v1/auth/me') && activeEmail) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ ...usersByEmail[activeEmail], preferences: dbPrefs[activeEmail] }),
          }
        }
        if (url.includes('/api/v1/auth/logout')) {
          return { ok: true, status: 200, json: async () => ({ message: 'Logged out' }) }
        }
        if (url.includes('/api/v1/users/me/preferences') && activeEmail) {
          if (method === 'PATCH') {
            const payload = JSON.parse(String(init?.body || '{}'))
            dbPrefs[activeEmail] = { theme: payload.theme, is_default: false }
            return { ok: true, status: 200, json: async () => ({ theme: payload.theme }) }
          }
          return { ok: true, status: 200, json: async () => dbPrefs[activeEmail] }
        }
        if (url.includes('/api/v1/analytics/dashboard')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              window_days: 30,
              kpis: {
                total_claims: 1,
                awaiting_investigation: 0,
                suspicious_claims: 0,
                high_risk_claims: 0,
                critical_risk_claims: 0,
                investigations_completed: 1,
              },
              risk_distribution: { Low: 1, Medium: 0, High: 0, Critical: 0 },
              claims_over_time: [],
              category_trends_inr: [],
              typology_distribution: [],
              outcomes: {},
              recent_suspicious_claims: [],
              recent_activity: [],
              is_synthetic_dataset: true,
            }),
          }
        }
        if (url.includes('/api/v1/notifications')) {
          return { ok: true, status: 200, json: async () => ({ unread_count: 0, items: [] }) }
        }
        return { ok: true, status: 200, json: async () => ({ items: [] }) }
      })
    )

    // 1. Login defaults to Dark theme
    renderApp('/login')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    // 2. Employee A (Ananya) logs in -> starts with Dark, then switches to Light
    fireEvent.click(screen.getByTestId('login-submit-btn'))
    const toggleBtn = await screen.findByTestId('global-theme-toggle')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    fireEvent.click(toggleBtn)
    await waitFor(() => {
      expect(document.documentElement.getAttribute('data-theme')).toBe('light')
      expect(dbPrefs['ananya.sharma@returnshield.in'].theme).toBe('light')
    })

    // 3. Employee A logs out -> application immediately resets back to Dark (no leak)
    fireEvent.click(screen.getByTitle('Sign Out'))
    await waitFor(() => {
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    })

    // 4. Employee B (Vikram) logs in on the SAME browser -> gets Vikram's Dark preference
    const emailInput = await screen.findByPlaceholderText('Email Address')
    fireEvent.change(emailInput, {
      target: { value: 'vikram.rao@returnshield.in' },
    })
    fireEvent.change(screen.getByPlaceholderText('Password'), {
      target: { value: 'Supervisor@1234' },
    })
    fireEvent.click(screen.getByTestId('login-submit-btn'))
    await screen.findByTestId('global-theme-toggle')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    // 5. Vikram logs out and Ananya logs back in -> Ananya's Light preference is restored!
    fireEvent.click(screen.getByTitle('Sign Out'))
    await screen.findByTestId('login-submit-btn')
    fireEvent.change(screen.getByPlaceholderText('Email Address'), {
      target: { value: 'ananya.sharma@returnshield.in' },
    })
    fireEvent.change(screen.getByPlaceholderText('Password'), {
      target: { value: 'Analyst@1234' },
    })
    fireEvent.click(screen.getByTestId('login-submit-btn'))
    await screen.findByTestId('global-theme-toggle')
    await waitFor(() => {
      expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    })

    // 6. Browser refresh simulation (re-mount with Ananya's active token) retains Light theme
    cleanup()
    renderApp('/dashboard')
    await screen.findByTestId('global-theme-toggle')
    await waitFor(() => {
      expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    })
  })

  it('prevents stale bulk upload previews across sequential ZIP/Excel uploads, race conditions, errors, removals, and modal reopens', async () => {
    localStorage.setItem('rs_access_token', 'fake-analyst-token')

    type DeferredResp = {
      resolve: (value: any) => void
      reject: (reason?: any) => void
      signal?: AbortSignal
      filename: string
    }
    const pendingPreviews: DeferredResp[] = []
    let forceImmediateFailure = false
    const historyItems = [
      {
        import_id: 'IMP-HIST-001',
        filename: 'historical_batch.zip',
        uploaded_by_user_code: 'USR-ANANYA-04',
        uploaded_by_email: 'ananya.sharma@returnshield.in',
        total_rows: 4,
        successful_count: 4,
        failed_count: 0,
        duplicate_rows: 0,
        assignments_completed: 4,
        assignments_pending: 0,
        status: 'completed',
        imported_claim_ids: ['CLM-4001'],
        created_at: '2026-12-10T10:00:00Z',
      },
    ]

    const makePreviewPayload = (
      id: string,
      filename: string,
      isZip: boolean,
      rowsCount: number,
      imgName: string | null,
      custName: string
    ) => ({
      preview_id: id,
      filename,
      is_zip_package: isZip,
      workbook_name: isZip ? 'return_claims.xlsx' : filename,
      total_rows: rowsCount,
      valid_rows: rowsCount,
      invalid_rows: 0,
      duplicate_rows: 0,
      total_evidence_images: imgName ? 1 : 0,
      matched_evidence_images: imgName ? 1 : 0,
      missing_image_references: 0,
      unreferenced_image_files: [],
      invalid_or_corrupted_images: 0,
      invalid_image_details: [],
      can_confirm: true,
      error_report_available: false,
      rows: [
        {
          row_number: 2,
          status: 'valid',
          customer_name: custName,
          customer_email: `${custName.toLowerCase().replace(/\s+/g, '.')}@example.in`,
          order_id: `ORD-${id.slice(-4)}`,
          product_sku: 'WH-400BLK',
          product_name: 'Wireless Headphones',
          return_reason_category: 'Damaged in Transit',
          refund_amount_inr: 4999,
          evidence_filenames: imgName ? [imgName] : [],
          evidence_items: imgName
            ? [
                {
                  filename: imgName,
                  valid: true,
                  image_key: `IMG-${id}`,
                  format: 'JPEG',
                  width: 480,
                  height: 320,
                  error: null,
                },
              ]
            : [],
          missing_fields: [],
          errors: [],
        },
      ],
      expires_at: '2026-12-30T00:00:00Z',
    })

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
            access_status: 'allowed',
            created_at: '2026-01-01T00:00:00Z',
            preferences: { theme: 'dark', is_default: false },
          }),
        })
      }
      if (url.includes('/claims/bulk-import/history')) {
        return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: historyItems }) })
      }
      if (url.includes('/claims/bulk-import/preview/') && url.includes('/image/')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          blob: async () => new Blob(['fake-img'], { type: 'image/jpeg' }),
        })
      }
      if (url.includes('/claims/bulk-import/preview') && opts?.method === 'POST') {
        const fd = opts.body as FormData
        const file = fd.get('file') as File
        const fname = file?.name || 'unknown.xlsx'
        if (forceImmediateFailure) {
          forceImmediateFailure = false
          return Promise.resolve({
            ok: false,
            status: 400,
            json: async () => ({ detail: `Validation failed cleanly for ${fname}.` }),
          })
        }
        return new Promise((resolve, reject) => {
          pendingPreviews.push({
            resolve,
            reject,
            signal: opts.signal ?? undefined,
            filename: fname,
          })
        })
      }
      if (url.includes('/claims?')) {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({ items: [], total: 0, page: 1, page_size: 8, total_pages: 1 }),
        })
      }
      return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/claims')
    fireEvent.click(await screen.findByTestId('bulk-import-open-btn'))
    expect(await screen.findByTestId('bulk-import-modal')).toBeInTheDocument()
    expect(screen.queryByTestId('bulk-tab-upload')).not.toBeInTheDocument()
    expect(screen.queryByText(/Upload & Preview/i)).not.toBeInTheDocument()

    // 1. Upload ZIP A and resolve its preview
    const zipA = new File([new Uint8Array([80, 75, 3, 4])], 'zip_A_pkg.zip', { type: 'application/zip' })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [zipA] } })
    expect(screen.getByTestId('bulk-selected-filename')).toHaveTextContent('zip_A_pkg.zip')
    expect(screen.getByTestId('bulk-validating-banner')).toBeInTheDocument()
    pendingPreviews[0].resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-A111', 'zip_A_pkg.zip', true, 3, 'img_A_01.jpg', 'Customer Alpha'),
    })
    expect(await screen.findByTestId('bulk-preview-section')).toBeInTheDocument()
    expect(screen.getByTestId('preview-active-filename')).toHaveTextContent('zip_A_pkg.zip')
    expect(screen.getByTestId('preview-total-rows')).toHaveTextContent('3')
    expect(screen.getByText('Customer Alpha')).toBeInTheDocument()
    expect(screen.getByText('img_A_01.jpg')).toBeInTheDocument()

    // 2 & 3. Select ZIP B -> ZIP A's preview disappears IMMEDIATELY while B validates; then ZIP B shows only its own preview
    const zipB = new File([new Uint8Array([80, 75, 3, 4])], 'zip_B_pkg.zip', { type: 'application/zip' })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [zipB] } })
    expect(screen.getByTestId('bulk-selected-filename')).toHaveTextContent('zip_B_pkg.zip')
    expect(screen.queryByTestId('bulk-preview-section')).not.toBeInTheDocument()
    expect(screen.queryByText('Customer Alpha')).not.toBeInTheDocument()
    expect(screen.queryByText('img_A_01.jpg')).not.toBeInTheDocument()
    expect(screen.getByTestId('bulk-validating-banner')).toBeInTheDocument()

    pendingPreviews[1].resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-B222', 'zip_B_pkg.zip', true, 6, 'img_B_06.jpg', 'Customer Beta'),
    })
    expect(await screen.findByTestId('bulk-preview-section')).toBeInTheDocument()
    expect(screen.getByTestId('preview-active-filename')).toHaveTextContent('zip_B_pkg.zip')
    expect(screen.getByTestId('preview-total-rows')).toHaveTextContent('6')
    expect(screen.getByText('Customer Beta')).toBeInTheDocument()
    expect(screen.getByText('img_B_06.jpg')).toBeInTheDocument()
    expect(screen.queryByText('Customer Alpha')).not.toBeInTheDocument()

    // 4. Upload standalone Excel (.xlsx) after ZIP file -> ZIP B preview disappears and Excel preview displays
    const xlsxAfterZip = new File([new Uint8Array([80, 75, 3, 4])], 'claims_only.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [xlsxAfterZip] } })
    expect(screen.queryByTestId('bulk-preview-section')).not.toBeInTheDocument()
    pendingPreviews[2].resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-X333', 'claims_only.xlsx', false, 2, null, 'Customer Excel'),
    })
    expect(await screen.findByTestId('bulk-preview-section')).toBeInTheDocument()
    expect(screen.getByTestId('preview-active-filename')).toHaveTextContent('claims_only.xlsx')
    expect(screen.queryByTestId('zip-evidence-summary')).not.toBeInTheDocument()
    expect(screen.getByText('Customer Excel')).toBeInTheDocument()

    // 5. Upload ZIP after Excel -> Excel preview disappears and ZIP preview displays
    const zipAfterXlsx = new File([new Uint8Array([80, 75, 3, 4])], 'zip_C_pkg.zip', { type: 'application/zip' })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [zipAfterXlsx] } })
    expect(screen.queryByText('Customer Excel')).not.toBeInTheDocument()
    pendingPreviews[3].resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-C444', 'zip_C_pkg.zip', true, 5, 'img_C_05.png', 'Customer Gamma'),
    })
    expect(await screen.findByTestId('zip-evidence-summary')).toBeInTheDocument()
    expect(screen.getByText('Customer Gamma')).toBeInTheDocument()

    // 6. Click Remove File and re-select the SAME file again
    fireEvent.click(screen.getByTestId('bulk-remove-file-btn'))
    expect(screen.queryByTestId('bulk-preview-section')).not.toBeInTheDocument()
    expect(screen.queryByTestId('bulk-selected-filename')).not.toBeInTheDocument()
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [zipAfterXlsx] } })
    pendingPreviews[4].resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-C555', 'zip_C_pkg.zip', true, 5, 'img_C_05.png', 'Customer Gamma'),
    })
    expect(await screen.findByTestId('bulk-preview-section')).toBeInTheDocument()

    // 7. Async race test: Start File Slow, then immediately select File Fast while Slow is pending!
    const slowFile = new File([new Uint8Array([80, 75, 3, 4])], 'slow_old.zip', { type: 'application/zip' })
    const fastFile = new File([new Uint8Array([80, 75, 3, 4])], 'fast_latest.zip', { type: 'application/zip' })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [slowFile] } })
    const slowPending = pendingPreviews[5]
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [fastFile] } })
    expect(slowPending.signal?.aborted).toBe(true)

    const fastPending = pendingPreviews[6]
    fastPending.resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-FAST', 'fast_latest.zip', true, 4, 'fast.jpg', 'Customer Latest'),
    })
    expect(await screen.findByTestId('preview-active-filename')).toHaveTextContent('fast_latest.zip')
    expect(screen.getByText('Customer Latest')).toBeInTheDocument()

    // Now force the stale slow request to resolve late -> MUST be ignored and never overwrite fast_latest.zip!
    slowPending.resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-STALE', 'slow_old.zip', true, 9, 'stale.jpg', 'Stale Ghost Customer'),
    })
    await waitFor(() => {
      expect(screen.getByTestId('preview-active-filename')).toHaveTextContent('fast_latest.zip')
      expect(screen.queryByText('Stale Ghost Customer')).not.toBeInTheDocument()
      expect(screen.queryByText('stale.jpg')).not.toBeInTheDocument()
    })

    // 8. Next upload fails validation -> displays error cleanly and NEVER restores previous preview
    forceImmediateFailure = true
    const brokenZip = new File([new Uint8Array([80, 75, 3, 4])], 'broken_missing.zip', { type: 'application/zip' })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [brokenZip] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('Validation failed cleanly for broken_missing.zip.')
    expect(screen.queryByTestId('bulk-preview-section')).not.toBeInTheDocument()
    expect(screen.queryByText('Customer Latest')).not.toBeInTheDocument()

    // 9 & 10. Upload valid preview, close and reopen modal -> active upload/preview is cleared while Import History stays intact
    const freshZip = new File([new Uint8Array([80, 75, 3, 4])], 'fresh.zip', { type: 'application/zip' })
    fireEvent.change(screen.getByTestId('bulk-file-input'), { target: { files: [freshZip] } })
    pendingPreviews[7].resolve({
      ok: true,
      status: 200,
      json: async () => makePreviewPayload('PRV-FRESH', 'fresh.zip', true, 1, 'fresh.jpg', 'Customer Fresh'),
    })
    expect(await screen.findByText('Customer Fresh')).toBeInTheDocument()

    fireEvent.click(screen.getByTestId('bulk-modal-close-btn'))
    expect(screen.queryByTestId('bulk-import-modal')).not.toBeInTheDocument()
    fireEvent.click(screen.getByTestId('bulk-import-open-btn'))
    expect(await screen.findByTestId('bulk-import-modal')).toBeInTheDocument()
    expect(screen.queryByTestId('bulk-preview-section')).not.toBeInTheDocument()
    expect(screen.queryByText('Customer Fresh')).not.toBeInTheDocument()

    fireEvent.click(screen.getByTestId('bulk-tab-history'))
    expect(await screen.findByTestId('bulk-history-section')).toBeInTheDocument()
    expect(screen.getByText('IMP-HIST-001')).toBeInTheDocument()
    expect(screen.getByText('historical_batch.zip')).toBeInTheDocument()
  })

  it('supports Simulation Lab create, validation, execution, AI/fallback explanation, delete confirmation, cancel, and API error handling', async () => {
    const analystUser = {
      id: 'u1',
      user_code: 'USR-ANANYA-04',
      full_name: 'Ananya Sharma',
      email: 'ananya.sharma@returnshield.in',
      role: 'Senior Fraud Analyst',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
      preferences: { theme: 'dark' },
    }
    localStorage.setItem('rs_access_token', 'fake-analyst-jwt')

    let sims: any[] = [
      {
        simulation_id: 'SIM-SEED-01',
        name: 'Baseline Seed Sim',
        description: 'Existing saved simulation.',
        scenario_type: 'normal_customer',
        scenario_label: 'Normal Customer',
        configuration: {
          scenario_type: 'normal_customer',
          scenario_label: 'Normal Customer',
          reason_category: 'Size / Fit Issue',
          reason_text: 'Ordered wrong size',
          customer_name: 'Synthetic Subject',
          product_sku: 'SHOE-RUN9',
          product_name: 'Running Shoes',
          product_category: 'Footwear & Apparel',
          return_window_days: 14,
          refund_amount_inr: 3499,
          include_evidence: true,
          claims_90d: 1,
          flagged_links: 0,
        },
        created_by_id: 'USR-ANANYA-04',
        created_by_name: 'Ananya Sharma',
        created_by_email: 'ananya.sharma@returnshield.in',
        created_by_role: 'Senior Fraud Analyst',
        created_at: '2026-12-20T10:00:00Z',
        updated_at: '2026-12-20T10:00:00Z',
        execution_status: 'draft',
        execution_count: 0,
        last_executed_at: null,
        latest_execution_id: null,
        latest_execution: null,
        latest_risk_score: null,
        latest_risk_category: null,
        is_deleted: false,
        is_synthetic: true,
      },
    ]
    const execsBySim: Record<string, any[]> = {}
    let nextSource: 'gemini' | 'deterministic_fallback' = 'gemini'
    let failDelete = false

    const mockFetch = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const u = String(url)
      const method = (init?.method || 'GET').toUpperCase()
      if (u.includes('/auth/me')) {
        return { ok: true, status: 200, json: async () => analystUser }
      }
      if (u.includes('/users/me/preferences')) {
        return { ok: true, status: 200, json: async () => ({ theme: 'dark', is_default: false }) }
      }
      if (u.includes('/notifications')) {
        return { ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) }
      }
      if (u.includes('/chatbot/health')) {
        return { ok: true, status: 200, json: async () => ({ status: 'ready', enabled: true }) }
      }
      if (u.includes('/chatbot/conversations')) {
        return { ok: true, status: 200, json: async () => ({ items: [] }) }
      }
      if (u.includes('/chatbot/suggestions')) {
        return { ok: true, status: 200, json: async () => ({ suggestions: [] }) }
      }
      if (u.includes('/products')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            items: [{ sku: 'CAM-4K88', name: '4K Mirrorless Camera Body', price_inr: 64500, category: 'Consumer Electronics' }],
          }),
        }
      }
      if (u.includes('/simulation/scenarios')) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            scenarios: [
              {
                scenario_type: 'empty_box_allegation',
                label: 'Empty-Box Allegation',
                reason_category: 'Empty Box Received',
                default_amount_inr: 64500,
                default_sku: 'CAM-4K88',
                default_include_evidence: false,
                default_claims_90d: 3,
                default_flagged_links: 1,
                description: 'Outer carton arrived sealed but product box empty.',
              },
            ],
          }),
        }
      }
      if (u.match(/\/simulation\/[^/]+\/run$/) && method === 'POST') {
        const simId = u.split('/simulation/')[1].split('/run')[0]
        const sim = sims.find((s) => s.simulation_id === simId)
        const execId = nextSource === 'gemini' ? 'SIMEXE-GEM-1' : 'SIMEXE-FBK-2'
        const execDoc = {
          execution_id: execId,
          simulation_id: simId,
          status: 'completed',
          is_synthetic: true,
          isolated_context: true,
          inputs_used: sim.configuration,
          assessment: {
            assessment_id: 'RSK-SIM-1',
            claim_id: simId,
            investigation_id: execId,
            composite_score: 68.5,
            risk_category: 'High',
            confidence: 0.78,
            data_completeness: 75.0,
            critical_rule_applied: 'High risk band (60–79); analyst review required.',
            factors: [
              {
                factor_key: 'behavioral_anomalies',
                factor_name: 'Behavioral anomalies',
                weight_percent: 25,
                raw_factor_score: 66,
                weighted_contribution: 16.5,
                is_missing: false,
                is_significant: true,
                evidence_summary: 'High-value return skew flagged.',
                evidence_refs: [],
              },
              {
                factor_key: 'visual_evidence_mismatch',
                factor_name: 'Visual evidence mismatch',
                weight_percent: 25,
                raw_factor_score: 0,
                weighted_contribution: 0,
                is_missing: true,
                is_significant: false,
                evidence_summary: 'No visual evidence supplied (AG-03 not executed).',
                evidence_refs: [],
              },
            ],
            missing_evidence: ['Visual evidence excluded (scored neutrally at 0).'],
            counter_evidence: [],
            calibrated_probability_available: false,
            calculated_at: '2026-12-24T14:00:00Z',
          },
          policy_evaluation: {
            policy_version: 'POL-v4.3',
            eligible_for_auto_refund: false,
            recommended_action: 'Request Additional Evidence',
            triggered_rules: [{ rule_code: 'POL-VALUE-02', severity: 'Medium', message: 'Refund exceeds high-value trigger.' }],
            recommendations: ['Hold instant refund until physical inspection.'],
          },
          agent_breakdown: [
            {
              agent_code: 'AG-01',
              agent_name: 'Claim Analysis',
              status: 'executed',
              investigated: 'Claim metadata and weight consistency',
              inputs_used: {},
              findings: ['Courier manifest weight gap observed.'],
              risk_impact: 'increased_risk',
              weighted_contribution: 8.5,
              weight_percent: 10,
              why_it_matters: 'Physical weight delta is primary hard evidence.',
            },
            {
              agent_code: 'AG-03',
              agent_name: 'Visual Evidence',
              status: 'not_executed',
              investigated: 'Visual evidence disabled in simulation settings',
              inputs_used: {},
              findings: [],
              risk_impact: 'not_executed',
              weighted_contribution: 0,
              weight_percent: 25,
              why_it_matters: 'Not executed: scored neutrally at 0.',
            },
          ],
          explanation_justification: {
            executive_summary: {
              scenario_simulated: 'Empty-Box Allegation',
              what_happened: 'Outer carton arrived empty.',
              final_result: '68.5/100 (High) · Request Additional Evidence',
              risk_category: 'High',
              narrative: nextSource === 'gemini' ? 'Gemini verified high-risk weight narrative.' : 'Deterministic fallback narrative.',
              what_it_means: 'Falls in High tier under POL-v4.3.',
            },
            risk_score_justification: {
              composite_score: 68.5,
              risk_category: 'High',
              confidence: 0.78,
              data_completeness: 75.0,
              critical_rule_applied: 'High risk band (60–79); analyst review required.',
              narrative: 'Score equals weighted policy factor sum.',
              factors: [
                {
                  factor_key: 'behavioral_anomalies',
                  factor_name: 'Behavioral anomalies',
                  weight_percent: 25,
                  raw_factor_score: 66,
                  weighted_contribution: 16.5,
                  is_missing: false,
                  is_significant: true,
                  evidence_summary: 'High-value return skew.',
                  evidence_refs: [],
                  impact_direction: 'increased_risk',
                },
                {
                  factor_key: 'visual_evidence_mismatch',
                  factor_name: 'Visual evidence mismatch',
                  weight_percent: 25,
                  raw_factor_score: 0,
                  weighted_contribution: 0,
                  is_missing: true,
                  is_significant: false,
                  evidence_summary: 'Missing (scored neutrally at 0).',
                  evidence_refs: [],
                  impact_direction: 'insufficient_data',
                },
              ],
              increased_risk_factors: ['Behavioral anomalies (+16.5 pts)'],
              low_or_neutral_factors: [],
              insufficient_data_factors: ['Visual evidence mismatch'],
            },
            agent_by_agent: [
              {
                agent_code: 'AG-01',
                agent_name: 'Claim Analysis',
                status: 'executed',
                investigated: 'Claim metadata',
                inputs_used: {},
                findings: ['Courier weight delta observed.'],
                risk_impact: 'increased_risk',
                weighted_contribution: 8.5,
                weight_percent: 10,
                why_it_matters: 'Weight delta signal.',
              },
              {
                agent_code: 'AG-03',
                agent_name: 'Visual Evidence',
                status: 'not_executed',
                investigated: 'Disabled in simulation',
                inputs_used: {},
                findings: [],
                risk_impact: 'not_executed',
                weighted_contribution: 0,
                weight_percent: 25,
                why_it_matters: 'Scored neutrally at 0.',
              },
            ],
            evidence_and_indicators: {
              observed_facts: ['Refund amount: INR 64,500'],
              derived_signals: ['POL-VALUE-02 triggered'],
              statistical_anomalies: ['High-value return skew'],
              graph_relationships: ['Subnet proximity'],
              model_interpretations: ['High risk band'],
              missing_or_insufficient: ['AG-03 photo omitted'],
            },
            policy_justification: {
              policy_version: 'POL-v4.3',
              recommended_action: 'Request Additional Evidence',
              eligible_for_auto_refund: false,
              triggered_rules: [{ rule_code: 'POL-VALUE-02', message: 'High-value threshold triggered' }],
              recommendations: ['Hold instant refund'],
              conditions_evaluated: [
                {
                  rule_code: 'POL-VALUE-02',
                  condition: 'High-value threshold',
                  threshold_value: '>= INR 10,000',
                  observed_value: 'INR 64,500',
                  satisfied: true,
                  outcome: 'Hold instant refund',
                },
              ],
              why_recommended: 'Follows POL-v4.3 high-value and missing-photo thresholds.',
            },
            alternative_outcomes: [
              {
                counterfactual_key: 'clean_behavioral_velocity',
                scenario_question: 'If customer had clean return history',
                calculation_type: 'engine_counterfactual_run',
                resulting_score: 42.1,
                score_delta: -26.4,
                resulting_risk_category: 'Medium',
                category_changed: true,
                resulting_recommended_action: 'Mark for Further Investigation',
                action_changed: true,
              },
            ],
            limitations_and_confidence: {
              confidence: 0.78,
              data_completeness: 75.0,
              uncertainty_statement: 'Experimental heuristic signals only.',
              missing_inputs: ['Visual evidence omitted'],
              limitations: ['Synthetic simulation only.'],
              fallback_used: nextSource !== 'gemini',
            },
            final_conclusion: {
              conclusion: 'Scenario scored 68.5/100 (High) under POL-v4.3.',
              experimental_disclaimer: 'Simulation results are experimental and do not represent a real customer investigation.',
            },
            generation_metadata: {
              explanation_source: nextSource,
              llm_provider: nextSource === 'gemini' ? 'gemini' : 'deterministic',
              llm_model: nextSource === 'gemini' ? 'gemini-3.5-flash-lite' : 'deterministic_template',
              generated_at: '2026-12-24T14:00:00Z',
              authoritative_score_locked: true,
            },
          },
          generation_metadata: {
            explanation_source: nextSource,
            llm_provider: nextSource === 'gemini' ? 'gemini' : 'deterministic',
            llm_model: nextSource === 'gemini' ? 'gemini-3.5-flash-lite' : 'deterministic_template',
            generated_at: '2026-12-24T14:00:00Z',
            authoritative_score_locked: true,
          },
          summary: '[SYNTHETIC SIMULATION] Score 68.5/100 (High).',
          executed_at: '2026-12-24T14:00:00Z',
        }
        sim.execution_status = 'completed'
        sim.execution_count += 1
        sim.last_executed_at = '2026-12-24T14:00:00Z'
        sim.latest_risk_score = 68.5
        sim.latest_risk_category = 'High'
        sim.latest_execution = execDoc
        execsBySim[simId] = [execDoc, ...(execsBySim[simId] || [])]
        return { ok: true, status: 200, json: async () => execDoc }
      }
      if (u.match(/\/simulation\/SIM-[^/]+$/) && method === 'DELETE') {
        if (failDelete) {
          return { ok: false, status: 409, json: async () => ({ detail: 'Cannot delete while running.' }) }
        }
        const simId = u.split('/simulation/')[1]
        const sim = sims.find((s) => s.simulation_id === simId)
        sim.is_deleted = true
        return { ok: true, status: 200, json: async () => ({ message: 'Simulation archived safely.', simulation: sim }) }
      }
      if (u.match(/\/simulation\/SIM-[^/]+$/) && method === 'GET') {
        const simId = u.split('/simulation/')[1]
        const sim = sims.find((s) => s.simulation_id === simId)
        return { ok: true, status: 200, json: async () => ({ simulation: sim, execution_history: execsBySim[simId] || [] }) }
      }
      if (u.includes('/simulation') && method === 'POST') {
        const body = JSON.parse(String(init?.body || '{}'))
        const created = {
          simulation_id: 'SIM-NEW-99',
          name: body.name,
          description: body.description,
          scenario_type: body.scenario_type,
          scenario_label: 'Empty-Box Allegation',
          configuration: {
            scenario_type: body.scenario_type,
            scenario_label: 'Empty-Box Allegation',
            reason_category: 'Empty Box Received',
            reason_text: 'Outer carton empty.',
            customer_name: body.customer_name,
            product_sku: body.product_sku || 'CAM-4K88',
            product_category: 'Consumer Electronics',
            return_window_days: 7,
            refund_amount_inr: body.refund_amount_inr || 64500,
            include_evidence: Boolean(body.include_evidence),
            claims_90d: body.claims_90d_override ?? 3,
            flagged_links: body.flagged_links_override ?? 1,
          },
          created_by_id: 'USR-ANANYA-04',
          created_by_name: 'Ananya Sharma',
          created_by_email: 'ananya.sharma@returnshield.in',
          created_by_role: 'Senior Fraud Analyst',
          created_at: '2026-12-24T14:00:00Z',
          updated_at: '2026-12-24T14:00:00Z',
          execution_status: 'draft',
          execution_count: 0,
          last_executed_at: null,
          latest_execution_id: null,
          latest_execution: null,
          latest_risk_score: null,
          latest_risk_category: null,
          is_deleted: false,
          is_synthetic: true,
        }
        sims = [created, ...sims]
        return { ok: true, status: 201, json: async () => created }
      }
      if (u.includes('/simulation') && method === 'GET') {
        const active = sims.filter((s) => !s.is_deleted)
        return {
          ok: true,
          status: 200,
          json: async () => ({
            items: active,
            overview: {
              total_simulations: active.length,
              completed_simulations: active.filter((s) => s.execution_status === 'completed').length,
              running_simulations: 0,
              failed_simulations: 0,
              draft_simulations: active.filter((s) => s.execution_status === 'draft').length,
              archived_simulations: sims.filter((s) => s.is_deleted).length,
              recently_executed: [],
            },
          }),
        }
      }
      return { ok: true, status: 200, json: async () => ({}) }
    })
    vi.stubGlobal('fetch', mockFetch)

    renderApp('/simulation-lab')
    expect(await screen.findByText('Baseline Seed Sim')).toBeInTheDocument()

    // 1. Open Create modal and verify validation prevents invalid short name
    fireEvent.click(screen.getByTestId('open-create-simulation-btn'))
    expect(await screen.findByText('Create Saved Simulation')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Review Configuration' }))
    expect(await screen.findByText(/Simulation name must be at least 3 characters/i)).toBeInTheDocument()

    // 2. Fill valid fields, review configuration, and save without executing immediately
    fireEvent.change(screen.getByPlaceholderText(/High-Value Camera Empty-Box Stress Test/i), {
      target: { value: 'Empty Box Stress Check' },
    })
    fireEvent.change(screen.getByPlaceholderText(/State what fraud hypothesis/i), {
      target: { value: 'Verify policy POL-v4.3 and AG-03 omitted notice.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Review Configuration' }))
    expect(await screen.findByText('Configuration Review')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('confirm-save-simulation-btn'))

    expect(await screen.findByText(/created as Draft/i)).toBeInTheDocument()
    expect(screen.getAllByText('Empty Box Stress Check').length).toBeGreaterThanOrEqual(1)

    // 3. Execute saved simulation -> displays Gemini explanation, POL-v4.3 justification, counterfactuals & AG-03 Not executed
    fireEvent.click(screen.getByTestId('run-sim-btn-SIM-NEW-99'))
    expect(await screen.findByTestId('simulation-explanation-justification')).toBeInTheDocument()
    expect(screen.getByTestId('explanation-source-badge')).toHaveTextContent('Gemini AI')
    expect(screen.getAllByText(/POL-v4.3/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/Not executed/i).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/If customer had clean return history/)).toBeInTheDocument()

    // 4. Re-run with fallback -> displays Deterministic Fallback Template indicator cleanly
    nextSource = 'deterministic_fallback'
    fireEvent.click(screen.getByTestId('detail-run-simulation-btn'))
    await waitFor(() => {
      expect(screen.getByTestId('explanation-source-badge')).toHaveTextContent('Deterministic Fallback Template')
    })

    // 5. Delete confirmation: Cancel keeps simulation, API error shows message, Confirm removes active simulation
    fireEvent.click(screen.getByTestId('delete-sim-btn-SIM-NEW-99'))
    expect(await screen.findByText(/archive simulation/i)).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('cancel-delete-sim-btn'))
    expect(screen.queryByTestId('confirm-delete-sim-btn')).not.toBeInTheDocument()

    failDelete = true
    fireEvent.click(screen.getByTestId('delete-sim-btn-SIM-NEW-99'))
    fireEvent.click(screen.getByTestId('confirm-delete-sim-btn'))
    expect(await screen.findByText(/Cannot delete while running/i)).toBeInTheDocument()

    failDelete = false
    fireEvent.click(screen.getByTestId('confirm-delete-sim-btn'))
    expect(await screen.findByText(/archived safely/i)).toBeInTheDocument()
  })

  it('keeps TopBar avatar visible, truncates long employee names cleanly, and preserves full-name access via tooltip/menu', async () => {
    const longName = 'Dr. Balasubramanian Venkateshwaranathan'
    const longUser = {
      id: 'u-long',
      user_code: 'USR-LONG-01',
      full_name: longName,
      email: 'balasubramanian@returnshield.in',
      role: 'admin',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
      preferences: { theme: 'light' },
    }
    localStorage.setItem('rs_access_token', 'fake-admin-long-jwt')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        const u = String(url)
        if (u.includes('/auth/me')) return { ok: true, status: 200, json: async () => longUser }
        if (u.includes('/users/me/preferences')) return { ok: true, status: 200, json: async () => ({ theme: 'light', is_default: false }) }
        if (u.includes('/notifications')) return { ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) }
        if (u.includes('/analytics/dashboard')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              kpis: {
                total_claims: 51,
                pending_review: 2,
                awaiting_investigation: 0,
                suspicious_claims: 0,
                high_risk_claims: 12,
                critical_risk_claims: 0,
                investigations_completed: 31,
              },
              risk_distribution: { Low: 10, Medium: 10, High: 12, Critical: 0 },
              claims_over_time: [],
              category_trends_inr: [],
              typology_distribution: [],
              outcomes: {},
              recent_suspicious_claims: [],
              recent_activity: [],
              is_synthetic_dataset: true,
            }),
          }
        }
        if (u.includes('/chatbot')) return { ok: true, status: 200, json: async () => ({ items: [], suggestions: [], status: 'ready' }) }
        return { ok: true, status: 200, json: async () => ({}) }
      })
    )

    renderApp('/dashboard')
    const userBtn = await screen.findByTestId('topbar-user-menu-btn')
    const avatar = screen.getByTestId('topbar-user-avatar')
    const nameEl = screen.getByTestId('topbar-user-name')

    expect(avatar).toBeVisible()
    expect(avatar).toHaveTextContent('DV')
    expect(nameEl).toHaveClass('truncate', 'min-w-0')
    expect(userBtn).toHaveAttribute('title', `${longName} (Admin)`)
    expect(userBtn).toHaveAttribute('aria-label', `${longName} account menu`)
    expect(screen.getByTestId('global-theme-toggle')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Notifications' })).toBeVisible()

    fireEvent.click(userBtn)
    const dropdown = await screen.findByTestId('topbar-user-dropdown')
    expect(dropdown).toBeInTheDocument()
    expect(screen.getByTestId('dropdown-full-name')).toHaveTextContent(longName)
    expect(screen.getByRole('button', { name: 'Sign Out' })).toBeVisible()
  })

  it('provides high-contrast Dark/Light chart theme tokens and renders Simulation Lab Execution Results without undefined CSS variables', async () => {
    const darkTokens = getChartTheme(true)
    const lightTokens = getChartTheme(false)

    expect(darkTokens.seriesPrimary).not.toBe('#000000')
    expect(darkTokens.tickFill).toBe('#CBD5E1')
    expect(darkTokens.tooltipContentStyle.backgroundColor).toBe('#0F172A')
    expect(darkTokens.tooltipItemStyle.color).toBe('#F1F5F9')

    expect(lightTokens.seriesPrimary).not.toBe('#000000')
    expect(lightTokens.tickFill).toBe('#334155')
    expect(lightTokens.tooltipContentStyle.backgroundColor).toBe('#FFFFFF')
    expect(lightTokens.tooltipItemStyle.color).toBe('#1E293B')

    const adminUser = {
      id: 'u-adm',
      user_code: 'USR-ADM-01',
      full_name: 'Admin User',
      email: 'admin@returnshield.in',
      role: 'admin',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
      preferences: { theme: 'dark' },
    }
    const archivedSim = {
      simulation_id: 'SIM-ARCH-01',
      name: 'Archived Empty Box Regression',
      description: 'Archived test scenario',
      scenario_type: 'empty_box',
      scenario_label: 'Empty-Box Allegation',
      configuration: {
        scenario_type: 'empty_box',
        scenario_label: 'Empty-Box Allegation',
        reason_category: 'Empty Box Received',
        reason_text: 'Sealed outer carton arrived empty.',
        customer_name: 'Synthetic Tester',
        product_sku: 'SKU-CAM-01',
        product_category: 'Electronics',
        refund_amount_inr: 64500,
        include_evidence: false,
        claims_90d: 4,
        flagged_links: 2,
      },
      created_by_id: 'USR-ADM-01',
      created_by_name: 'Admin User',
      created_at: '2026-12-20T10:00:00Z',
      updated_at: '2026-12-20T10:00:00Z',
      execution_status: 'completed',
      execution_count: 1,
      last_executed_at: '2026-12-20T10:05:00Z',
      latest_risk_score: 72.4,
      latest_risk_category: 'High',
      is_deleted: true,
      latest_execution: {
        execution_id: 'SIM-EXEC-ARCH-01',
        simulation_id: 'SIM-ARCH-01',
        policy_version: 'POL-v4.3',
        status: 'completed',
        is_synthetic_simulation: true,
        experimental_label: 'EXPERIMENTAL',
        simulation_customer_id: 'SIM-CUST-01',
        simulation_order_id: 'SIM-ORD-01',
        simulation_claim_id: 'SIM-CLM-01',
        assessment: {
          composite_score: 72.4,
          risk_category: 'High',
          confidence: 'High',
          data_completeness: 80,
          recommended_action: 'Hold Refund & Escalate',
          critical_rule_applied: 'POL-VALUE-02',
          factors: [
            {
              factor_key: 'claim_text',
              factor_name: 'Claim Narrative',
              weight_percent: 25,
              raw_factor_score: 80,
              weighted_contribution: 20,
              evidence_refs: ['AG-01'],
              evidence_summary: 'Mismatch detected',
              is_missing: false,
            },
            {
              factor_key: 'graph_links',
              factor_name: 'Fraud Graph',
              weight_percent: 20,
              raw_factor_score: 60,
              weighted_contribution: 12,
              evidence_refs: ['AG-02'],
              evidence_summary: 'Shared device',
              is_missing: false,
            },
          ],
        },
        agent_outputs: {},
        agent_breakdown: [],
        detailed_explanation: null,
        summary: '[SYNTHETIC SIMULATION] Score 72.4/100 (High).',
        executed_at: '2026-12-20T10:05:00Z',
      },
    }

    localStorage.setItem('rs_access_token', 'fake-admin-chart-jwt')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        const u = String(url)
        if (u.includes('/auth/me')) return { ok: true, status: 200, json: async () => adminUser }
        if (u.includes('/users/me/preferences')) return { ok: true, status: 200, json: async () => ({ theme: 'dark', is_default: false }) }
        if (u.includes('/notifications')) return { ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) }
        if (u.includes('/chatbot')) return { ok: true, status: 200, json: async () => ({ items: [], suggestions: [], status: 'ready' }) }
        if (u.includes('/simulation/scenarios')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ items: [{ scenario_type: 'empty_box', label: 'Empty-Box Allegation' }] }),
          }
        }
        if (u.includes('/simulation/SIM-ARCH-01')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({ simulation: archivedSim, execution_history: [archivedSim.latest_execution] }),
          }
        }
        if (u.includes('/simulation')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              items: [archivedSim],
              overview: {
                total_saved: 1,
                active_count: 0,
                archived_count: 1,
                executed_count: 1,
                draft_count: 0,
                total_executions: 1,
              },
            }),
          }
        }
        return { ok: true, status: 200, json: async () => ({}) }
      })
    )

    renderApp('/simulation-lab')
    expect(await screen.findByText('Archived Empty Box Regression')).toBeInTheDocument()
    fireEvent.click(screen.getByText('Archived Empty Box Regression'))
    const resultsTab = await screen.findByRole('button', { name: '3. Execution Results' })
    fireEvent.click(resultsTab)

    const chartBox = await screen.findByTestId('simulation-results-chart')
    expect(chartBox).toBeInTheDocument()
    expect(screen.getByText('Risk Factor Contribution Breakdown')).toBeInTheDocument()
    expect(document.body.innerHTML).not.toContain('var(--color-')

    // Toggle Light Mode while chart is visible and confirm theme switches cleanly without broken vars
    const toggleBtn = screen.getByTestId('global-theme-toggle')
    fireEvent.click(toggleBtn)
    await waitFor(() => {
      expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    })
    expect(screen.getByTestId('simulation-results-chart')).toBeInTheDocument()
    expect(document.body.innerHTML).not.toContain('var(--color-')
  })

  it('stacks open mobile sidebar drawer and backdrop above floating AI Assistant launcher so footer and logout stay unobstructed', async () => {
    const analyst = {
      id: 'u-mob',
      user_code: 'USR-ANANYA-04',
      full_name: 'Ananya Sharma',
      email: 'ananya.sharma@returnshield.in',
      role: 'Senior Fraud Analyst',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
      preferences: { theme: 'dark' },
    }
    localStorage.setItem('rs_access_token', 'fake-mobile-jwt')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        const u = String(url)
        if (u.includes('/auth/me')) return { ok: true, status: 200, json: async () => analyst }
        if (u.includes('/users/me/preferences')) return { ok: true, status: 200, json: async () => ({ theme: 'dark', is_default: false }) }
        if (u.includes('/notifications')) return { ok: true, status: 200, json: async () => ({ items: [], unread_count: 0 }) }
        if (u.includes('/chatbot')) return { ok: true, status: 200, json: async () => ({ items: [], suggestions: [], status: 'ready' }) }
        if (u.includes('/analytics/dashboard')) {
          return {
            ok: true,
            status: 200,
            json: async () => ({
              kpis: { total_claims: 1, awaiting_investigation: 0, suspicious_claims: 0, high_risk_claims: 0, critical_risk_claims: 0, investigations_completed: 1 },
              risk_distribution: { Low: 1, Medium: 0, High: 0, Critical: 0 },
              claims_over_time: [],
              category_trends_inr: [],
              typology_distribution: [],
              outcomes: {},
              recent_suspicious_claims: [],
              recent_activity: [],
              is_synthetic_dataset: true,
            }),
          }
        }
        return { ok: true, status: 200, json: async () => ({}) }
      })
    )

    renderApp('/dashboard')
    const sidebar = await screen.findByTestId('app-sidebar')
    const launcher = screen.getByTestId('chatbot-launcher')

    expect(sidebar).toHaveClass('z-50', 'md:z-30', '-translate-x-full')
    expect(launcher).toHaveClass('z-30')

    fireEvent.click(screen.getByRole('button', { name: 'Open navigation menu' }))
    const backdrop = await screen.findByTestId('mobile-sidebar-backdrop')
    expect(backdrop).toHaveClass('z-40')
    expect(sidebar).toHaveClass('translate-x-0')
    expect(screen.getByTestId('sidebar-profile-footer')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Sidebar Sign Out' })).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'Close sidebar' }))
    expect(screen.queryByTestId('mobile-sidebar-backdrop')).not.toBeInTheDocument()
    expect(sidebar).toHaveClass('-translate-x-full')
  })
})
