import React, { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Eye, EyeOff, Mail, Search, ShieldAlert, ShieldCheck, UserPlus, X } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { isStrongPassword, PasswordStrengthChecklist } from '@/components/PasswordStrengthChecklist'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { useAuth } from '@/context/AuthContext'
import { formatDateDDMMMYYYY, formatDateTimeIST } from '@/utils/format'
import type { AccessStatus, UserPublic, UserRole } from '@/types/api'

interface UsersListResponse {
  items: UserPublic[]
  total: number
  summary?: {
    total: number
    allowed: number
    denied: number
  }
}

export function UserManagementPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isStrictAdmin = user?.role === 'admin'

  const [showAdd, setShowAdd] = useState(false)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('Analyst@1234')
  const [showAddPassword, setShowAddPassword] = useState(false)
  const [role, setRole] = useState<UserRole>('Fraud Analyst')
  const [errMsg, setErrMsg] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  const [searchQuery, setSearchQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState<string>('ALL')
  const [accessFilter, setAccessFilter] = useState<'ALL' | AccessStatus>('ALL')
  const [denyTarget, setDenyTarget] = useState<UserPublic | null>(null)
  const [editEmailTarget, setEditEmailTarget] = useState<UserPublic | null>(null)
  const [editEmailInput, setEditEmailInput] = useState('')
  const [editEmailErr, setEditEmailErr] = useState<string | null>(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['users'],
    queryFn: () => apiFetch<UsersListResponse>('/users'),
    enabled: isStrictAdmin,
  })

  const refreshAccessData = () => {
    queryClient.invalidateQueries({ queryKey: ['users'] })
    queryClient.invalidateQueries({ queryKey: ['audit-logs'] })
  }

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch<UserPublic>('/users', {
        method: 'POST',
        body: JSON.stringify({ full_name: fullName, email, password, role, is_active: true }),
      }),
    onSuccess: () => {
      setShowAdd(false)
      setFullName('')
      setEmail('')
      setErrMsg(null)
      setFeedback({ type: 'success', text: 'Employee account created with Allowed access.' })
      refreshAccessData()
    },
    onError: (err) => setErrMsg(err instanceof Error ? err.message : 'Failed to create employee'),
  })

  const allowAccessMutation = useMutation({
    mutationFn: (userCode: string) =>
      apiFetch<UserPublic & { message?: string }>(`/users/${userCode}/allow-access`, {
        method: 'POST',
      }),
    onSuccess: (updated) => {
      setFeedback({
        type: 'success',
        text: updated.message || `Access allowed for ${updated.full_name}.`,
      })
      refreshAccessData()
    },
    onError: (err) =>
      setFeedback({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to allow access',
      }),
  })

  const denyAccessMutation = useMutation({
    mutationFn: (userCode: string) =>
      apiFetch<UserPublic & { message?: string }>(`/users/${userCode}/deny-access`, {
        method: 'POST',
      }),
    onSuccess: (updated) => {
      setDenyTarget(null)
      setFeedback({
        type: 'success',
        text: updated.message || `Access denied for ${updated.full_name}.`,
      })
      refreshAccessData()
    },
    onError: (err) => {
      setDenyTarget(null)
      setFeedback({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to deny access',
      })
    },
  })

  const updateRoleMutation = useMutation({
    mutationFn: ({ userCode, nextRole }: { userCode: string; nextRole: UserRole }) =>
      apiFetch(`/users/${userCode}`, {
        method: 'PATCH',
        body: JSON.stringify({ role: nextRole }),
      }),
    onSuccess: () => {
      setFeedback({ type: 'success', text: 'Employee role updated and logged to Audit Trail.' })
      refreshAccessData()
    },
    onError: (err) =>
      setFeedback({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to update employee role',
      }),
  })

  const updateEmailMutation = useMutation({
    mutationFn: ({ userCode, nextEmail }: { userCode: string; nextEmail: string }) =>
      apiFetch<
        UserPublic & {
          message?: string
          verification_email_status?: string
          verification_error?: string
        }
      >(`/users/${userCode}/email`, {
        method: 'PATCH',
        body: JSON.stringify({ email: nextEmail }),
      }),
    onSuccess: (updated) => {
      setEditEmailTarget(null)
      setEditEmailInput('')
      setEditEmailErr(null)
      const verNote =
        updated.verification_email_status === 'sent'
          ? 'A single-use verification email was dispatched to the new address.'
          : updated.verification_error || 'Verification email pending.'
      setFeedback({
        type: 'success',
        text: `${updated.message || `Updated email for ${updated.full_name}.`} ${verNote}`,
      })
      refreshAccessData()
    },
    onError: (err) =>
      setEditEmailErr(err instanceof Error ? err.message : 'Failed to update employee email'),
  })

  const resendVerificationMutation = useMutation({
    mutationFn: (userCode: string) =>
      apiFetch<{ email: string; verification_email_status: string; error_message?: string }>(
        `/users/${userCode}/resend-verification`,
        { method: 'POST' }
      ),
    onSuccess: (res) => {
      setFeedback({
        type: res.verification_email_status === 'sent' ? 'success' : 'error',
        text:
          res.verification_email_status === 'sent'
            ? `Verification link sent to ${res.email}.`
            : res.error_message || `Verification dispatch failed for ${res.email}.`,
      })
      refreshAccessData()
    },
    onError: (err) =>
      setFeedback({
        type: 'error',
        text: err instanceof Error ? err.message : 'Failed to resend verification email',
      }),
  })

  const filteredEmployees = useMemo(() => {
    const items = data?.items || []
    const q = searchQuery.trim().toLowerCase()
    return items.filter((u) => {
      const effectiveAccess: AccessStatus =
        u.access_status ?? (u.is_active ? 'allowed' : 'denied')
      const matchesSearch =
        !q ||
        u.full_name.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        u.user_code.toLowerCase().includes(q)
      const matchesRole = roleFilter === 'ALL' || u.role === roleFilter
      const matchesAccess = accessFilter === 'ALL' || effectiveAccess === accessFilter
      return matchesSearch && matchesRole && matchesAccess
    })
  }, [data?.items, searchQuery, roleFilter, accessFilter])

  if (!isStrictAdmin) {
    return <ErrorBanner message="Access restricted to the designated Admin account." />
  }
  if (isLoading) return <LoadingPanel label="Loading employee access records..." />
  if (error || !data) {
    return (
      <ErrorBanner
        message={error instanceof Error ? error.message : 'Access restricted to Admin'}
      />
    )
  }

  const totalCount = data.summary?.total ?? data.items.length
  const allowedCount =
    data.summary?.allowed ??
    data.items.filter((u) => (u.access_status ?? (u.is_active ? 'allowed' : 'denied')) === 'allowed')
      .length
  const deniedCount = data.summary?.denied ?? totalCount - allowedCount

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    setErrMsg(null)
    createMutation.mutate()
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">
            Employee Access Control
          </h1>
          <p className="font-body text-body-md text-text-secondary">
            Admin-only employee access control, immediate session revocation, RBAC role assignment, and audit-logged provisioning.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowAdd(true)}
          className="inline-flex items-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-lg font-label hover:bg-primary-hover"
        >
          <UserPlus className="w-4 h-4" />
          <span>Add Employee</span>
        </button>
      </div>

      {feedback && (
        <div
          role={feedback.type === 'error' ? 'alert' : 'status'}
          className={`p-gutter-sm rounded-sm border text-body-sm flex items-center justify-between gap-gutter-sm ${
            feedback.type === 'error'
              ? 'bg-risk-critical-bg border-border text-risk-critical-text'
              : 'bg-risk-low-bg border-border text-risk-low-text'
          }`}
        >
          <span className="flex items-center gap-gutter-xs">
            {feedback.type === 'error' ? (
              <ShieldAlert className="w-4 h-4 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.text}</span>
          </span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            aria-label="Dismiss notification"
            className="p-0.5 hover:opacity-75"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Summary & Search/Filters */}
      <section className="bg-surface border border-border rounded p-gutter-lg flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-md">
          <div className="flex flex-wrap items-center gap-gutter-md text-body-sm">
            <span className="px-gutter-sm py-1 rounded-xs bg-surface-secondary text-text-primary font-label">
              Total Employees: <strong className="tabular-nums">{totalCount}</strong>
            </span>
            <span className="px-gutter-sm py-1 rounded-xs bg-risk-low-bg text-risk-low-text font-label">
              Allowed: <strong className="tabular-nums">{allowedCount}</strong>
            </span>
            <span className="px-gutter-sm py-1 rounded-xs bg-risk-critical-bg text-risk-critical-text font-label">
              Denied: <strong className="tabular-nums">{deniedCount}</strong>
            </span>
          </div>
          <span className="text-body-sm text-text-secondary">
            Showing <strong className="tabular-nums">{filteredEmployees.length}</strong> of{' '}
            <strong className="tabular-nums">{totalCount}</strong>
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md">
          <label className="relative flex items-center">
            <Search className="w-4 h-4 text-text-secondary absolute left-gutter-md pointer-events-none" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search employees by name or email..."
              aria-label="Search employees"
              className="w-full pl-9 pr-gutter-md py-gutter-xs rounded-sm border-border bg-background text-body-sm text-text-primary placeholder:text-text-secondary focus:border-primary focus:ring-1 focus:ring-primary"
            />
          </label>

          <select
            aria-label="Filter by role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="rounded-sm border-border bg-surface text-body-sm text-text-primary py-gutter-xs"
          >
            <option value="ALL">All Roles</option>
            <option value="admin">admin</option>
            <option value="System Administrator">System Administrator</option>
            <option value="Investigation Supervisor">Investigation Supervisor</option>
            <option value="Senior Fraud Analyst">Senior Fraud Analyst</option>
            <option value="Fraud Analyst">Fraud Analyst</option>
            <option value="Delivery Agent">Delivery Agent</option>
          </select>

          <select
            aria-label="Filter by access status"
            value={accessFilter}
            onChange={(e) => setAccessFilter(e.target.value as 'ALL' | AccessStatus)}
            className="rounded-sm border-border bg-surface text-body-sm text-text-primary py-gutter-xs"
          >
            <option value="ALL">All Access Statuses</option>
            <option value="allowed">Allowed</option>
            <option value="denied">Denied</option>
          </select>
        </div>
      </section>

      <section className="bg-surface border border-border rounded overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Employee</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Email</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Role</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Account</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Access Status</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Last Login</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Created</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Access Control</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {filteredEmployees.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-gutter-lg py-gutter-xl text-center text-text-secondary">
                    No employees match the current search or filter criteria.
                  </td>
                </tr>
              ) : (
                filteredEmployees.map((u) => {
                  const accessStatus: AccessStatus =
                    u.access_status ?? (u.is_active ? 'allowed' : 'denied')
                  const isSelfOrAdmin = u.role === 'admin' || u.user_code === user?.user_code
                  const rowBusy =
                    (allowAccessMutation.isPending && allowAccessMutation.variables === u.user_code) ||
                    (denyAccessMutation.isPending && denyAccessMutation.variables === u.user_code)

                  return (
                    <tr key={u.user_code} data-testid={`employee-row-${u.user_code}`}>
                      <td className="px-gutter-lg py-gutter-md font-medium text-text-primary">
                        {u.full_name}
                        <div className="font-mono text-mono-sm text-text-secondary">{u.user_code}</div>
                      </td>
                      <td className="px-gutter-lg py-gutter-md text-text-secondary">
                        <div>{u.email}</div>
                        <div className="text-label-sm font-label">
                          {u.email_verified === false ? (
                            <span className="text-risk-critical-text">Unverified Email</span>
                          ) : (
                            <span className="text-risk-low-text">Verified Email</span>
                          )}
                        </div>
                      </td>
                      <td className="px-gutter-lg py-gutter-md">
                        {u.role === 'admin' ? (
                          <span className="px-gutter-sm py-0.5 rounded-xs bg-primary/10 text-primary border border-primary/20 text-label-sm font-label uppercase">
                            Admin
                          </span>
                        ) : (
                          <select
                            aria-label={`Role for ${u.email}`}
                            value={u.role}
                            onChange={(e) =>
                              updateRoleMutation.mutate({
                                userCode: u.user_code,
                                nextRole: e.target.value as UserRole,
                              })
                            }
                            className="rounded-sm border-border text-body-sm py-1"
                          >
                            <option>Fraud Analyst</option>
                            <option>Senior Fraud Analyst</option>
                            <option>Investigation Supervisor</option>
                            <option>System Administrator</option>
                            <option>Delivery Agent</option>
                          </select>
                        )}
                      </td>
                      <td className="px-gutter-lg py-gutter-md">
                        {u.is_active ? (
                          <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-secondary text-text-primary text-label-sm font-label">
                            Active
                          </span>
                        ) : (
                          <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-secondary text-text-secondary text-label-sm font-label">
                            Inactive
                          </span>
                        )}
                      </td>
                      <td className="px-gutter-lg py-gutter-md">
                        {accessStatus === 'allowed' ? (
                          <span
                            data-testid={`access-status-${u.user_code}`}
                            className="inline-flex items-center gap-1 px-gutter-sm py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text text-label-sm font-label"
                          >
                            <ShieldCheck className="w-3.5 h-3.5" />
                            <span>Allowed</span>
                          </span>
                        ) : (
                          <span
                            data-testid={`access-status-${u.user_code}`}
                            className="inline-flex items-center gap-1 px-gutter-sm py-0.5 rounded-xs bg-risk-critical-bg text-risk-critical-text text-label-sm font-label"
                          >
                            <ShieldAlert className="w-3.5 h-3.5" />
                            <span>Denied</span>
                          </span>
                        )}
                      </td>
                      <td className="px-gutter-lg py-gutter-md tabular-nums">
                        {u.last_login ? formatDateTimeIST(u.last_login) : 'Never'}
                      </td>
                      <td className="px-gutter-lg py-gutter-md tabular-nums text-text-secondary">
                        {formatDateDDMMMYYYY(u.created_at)}
                      </td>
                      <td className="px-gutter-lg py-gutter-md text-right">
                        {isSelfOrAdmin ? (
                          <span className="text-label-sm text-text-secondary">Protected</span>
                        ) : (
                          <div className="inline-flex flex-wrap items-center justify-end gap-gutter-xs">
                            <button
                              type="button"
                              onClick={() => {
                                setEditEmailTarget(u)
                                setEditEmailInput(u.email)
                                setEditEmailErr(null)
                              }}
                              className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-sm border border-border bg-surface text-primary text-label-sm font-label hover:bg-surface-secondary"
                            >
                              <Mail className="w-3 h-3" />
                              <span>Edit Email</span>
                            </button>
                            {u.email_verified === false && (
                              <button
                                type="button"
                                disabled={resendVerificationMutation.isPending}
                                onClick={() => resendVerificationMutation.mutate(u.user_code)}
                                className="px-gutter-sm py-1 rounded-sm border border-border bg-surface text-text-primary text-label-sm font-label hover:bg-surface-secondary disabled:opacity-40"
                              >
                                Resend Verification
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={accessStatus === 'allowed' || rowBusy}
                              onClick={() => allowAccessMutation.mutate(u.user_code)}
                              className="px-gutter-sm py-1 rounded-sm border border-border bg-surface text-risk-low-text text-label-sm font-label hover:bg-risk-low-bg disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              Allow Access
                            </button>
                            <button
                              type="button"
                              disabled={accessStatus === 'denied' || rowBusy}
                              onClick={() => setDenyTarget(u)}
                              className="px-gutter-sm py-1 rounded-sm border border-border bg-surface text-risk-critical-text text-label-sm font-label hover:bg-risk-critical-bg disabled:opacity-40 disabled:cursor-not-allowed"
                            >
                              Deny Access
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {editEmailTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-email-dialog-title"
          className="fixed inset-0 z-50 bg-sidebar/50 flex items-center justify-center p-gutter-lg"
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              const clean = editEmailInput.trim().toLowerCase()
              const emailRx = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
              if (!clean) {
                setEditEmailErr('Please enter a new email address.')
                return
              }
              if (!emailRx.test(clean)) {
                setEditEmailErr('Please enter a valid email address format.')
                return
              }
              if (clean === editEmailTarget.email.toLowerCase()) {
                setEditEmailErr('New email address must differ from the current email address.')
                return
              }
              setEditEmailErr(null)
              updateEmailMutation.mutate({ userCode: editEmailTarget.user_code, nextEmail: clean })
            }}
            className="w-full max-w-md bg-surface border border-border rounded p-gutter-xl flex flex-col gap-gutter-md"
          >
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 id="edit-email-dialog-title" className="font-title text-title-lg text-text-primary">
                Edit Employee Email
              </h2>
              <button
                type="button"
                onClick={() => {
                  setEditEmailTarget(null)
                  setEditEmailErr(null)
                }}
                aria-label="Close edit email dialog"
              >
                <X className="w-4 h-4 text-text-secondary" />
              </button>
            </header>

            {editEmailErr && <ErrorBanner message={editEmailErr} />}

            <dl className="grid grid-cols-1 gap-gutter-xs p-gutter-sm rounded-sm bg-surface-secondary border border-border text-body-sm">
              <div>
                <dt className="text-label-sm font-label text-text-secondary uppercase">Employee Name</dt>
                <dd className="font-medium text-text-primary">{editEmailTarget.full_name}</dd>
              </div>
              <div>
                <dt className="text-label-sm font-label text-text-secondary uppercase">User ID</dt>
                <dd className="font-mono text-mono-sm text-text-primary">{editEmailTarget.user_code}</dd>
              </div>
              <div>
                <dt className="text-label-sm font-label text-text-secondary uppercase">Current Email</dt>
                <dd className="font-mono text-mono-sm text-text-secondary">{editEmailTarget.email}</dd>
              </div>
            </dl>

            <label className="flex flex-col gap-gutter-xs text-body-sm">
              <span className="text-label-md font-label text-text-primary">New Email Address *</span>
              <input
                type="email"
                required
                value={editEmailInput}
                onChange={(e) => {
                  setEditEmailInput(e.target.value)
                  if (editEmailErr) setEditEmailErr(null)
                }}
                placeholder="Enter verified mailbox address..."
                className="rounded-sm border-border bg-surface text-body-md text-text-primary"
              />
            </label>

            <p className="text-body-sm text-text-secondary">
              Saving changes resets email verification to <strong>Unverified</strong> and dispatches a single-use, 30-minute verification link to the new address.
            </p>

            <div className="flex justify-end gap-gutter-sm pt-gutter-sm border-t border-border">
              <button
                type="button"
                onClick={() => {
                  setEditEmailTarget(null)
                  setEditEmailErr(null)
                }}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border text-label-md"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={updateEmailMutation.isPending || !editEmailInput.trim()}
                className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-50"
              >
                {updateEmailMutation.isPending ? 'Saving Changes...' : 'Save Changes'}
              </button>
            </div>
          </form>
        </div>
      )}

      {denyTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="deny-dialog-title"
          className="fixed inset-0 z-50 bg-sidebar/50 flex items-center justify-center p-gutter-lg"
        >
          <div className="w-full max-w-md bg-surface border border-border rounded p-gutter-xl flex flex-col gap-gutter-md">
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 id="deny-dialog-title" className="font-title text-title-lg text-text-primary">
                Confirm Deny Employee Access
              </h2>
              <button type="button" onClick={() => setDenyTarget(null)} aria-label="Close confirmation">
                <X className="w-4 h-4 text-text-secondary" />
              </button>
            </header>
            <p className="text-body-md text-text-primary">
              Deny application access for <strong>{denyTarget.full_name}</strong> ({denyTarget.email})?
            </p>
            <p className="text-body-sm text-text-secondary">
              This will immediately revoke active authentication sessions, block new login attempts, and log the action to the tamper-evident Audit Trail. Their investigation and decision history will remain intact.
            </p>
            <div className="flex justify-end gap-gutter-sm pt-gutter-sm border-t border-border">
              <button
                type="button"
                onClick={() => setDenyTarget(null)}
                className="px-gutter-md py-gutter-xs rounded-sm border border-border text-label-md"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={denyAccessMutation.isPending}
                onClick={() => denyAccessMutation.mutate(denyTarget.user_code)}
                className="px-gutter-md py-gutter-xs rounded-sm bg-risk-critical text-on-risk-critical text-label-md font-label hover:opacity-90 disabled:opacity-60"
              >
                {denyAccessMutation.isPending ? 'Denying...' : 'Confirm Deny Access'}
              </button>
            </div>
          </div>
        </div>
      )}

      {showAdd && (
        <div className="fixed inset-0 z-50 bg-sidebar/50 flex items-center justify-center p-gutter-lg">
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md bg-surface border border-border rounded p-gutter-xl flex flex-col gap-gutter-md"
          >
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-lg text-text-primary">Create Employee Account</h2>
              <button type="button" onClick={() => setShowAdd(false)} aria-label="Close">
                <X className="w-4 h-4 text-text-secondary" />
              </button>
            </header>
            {errMsg && <ErrorBanner message={errMsg} />}
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Full Name *</span>
              <input type="text" required value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Kabir Malhotra" className="rounded-sm border-border text-body-md" />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Corporate Email *</span>
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="kabir.m@returnshield.in" className="rounded-sm border-border text-body-md" />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Initial Password *</span>
              <div className="relative flex items-center">
                <input
                  data-testid="create-user-password-input"
                  type={showAddPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full pr-9 rounded-sm border-border text-body-md"
                />
                <button
                  type="button"
                  onClick={() => setShowAddPassword((s) => !s)}
                  aria-label={showAddPassword ? 'Hide initial password' : 'Show initial password'}
                  className="absolute right-2 p-1 text-text-secondary hover:text-text-primary"
                >
                  {showAddPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </label>
            <PasswordStrengthChecklist password={password} />
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Role *</span>
              <select value={role} onChange={(e) => setRole(e.target.value as UserRole)} className="rounded-sm border-border text-body-md">
                <option>Fraud Analyst</option>
                <option>Senior Fraud Analyst</option>
                <option>Investigation Supervisor</option>
                <option>System Administrator</option>
                <option>Delivery Agent</option>
              </select>
            </label>
            <div className="flex justify-end gap-gutter-sm pt-gutter-sm border-t border-border">
              <button type="button" onClick={() => setShowAdd(false)} className="px-gutter-md py-gutter-xs rounded-sm border border-border text-label-md">Cancel</button>
              <button type="submit" disabled={createMutation.isPending || !isStrongPassword(password)} className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md disabled:opacity-50">
                {createMutation.isPending ? 'Creating...' : 'Create Account'}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  )
}
