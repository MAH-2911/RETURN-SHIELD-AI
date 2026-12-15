import React, { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { UserPlus, X } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'
import { formatDateDDMMMYYYY, formatDateTimeIST } from '@/utils/format'
import type { UserPublic, UserRole } from '@/types/api'

export function UserManagementPage() {
  const queryClient = useQueryClient()
  const [showAdd, setShowAdd] = useState(false)
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('Analyst@1234')
  const [role, setRole] = useState<UserRole>('Fraud Analyst')
  const [errMsg, setErrMsg] = useState<string | null>(null)

  const { data, isLoading, error } = useQuery({
    queryKey: ['users'],
    queryFn: () => apiFetch<{ items: UserPublic[]; total: number }>('/users'),
  })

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
      queryClient.invalidateQueries({ queryKey: ['users'] })
    },
    onError: (err) => setErrMsg(err instanceof Error ? err.message : 'Failed to create user'),
  })

  const toggleActiveMutation = useMutation({
    mutationFn: ({ userCode, isActive }: { userCode: string; isActive: boolean }) =>
      apiFetch(`/users/${userCode}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: isActive }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
  })

  const updateRoleMutation = useMutation({
    mutationFn: ({ userCode, nextRole }: { userCode: string; nextRole: UserRole }) =>
      apiFetch(`/users/${userCode}`, {
        method: 'PATCH',
        body: JSON.stringify({ role: nextRole }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
  })

  if (isLoading) return <LoadingPanel label="Loading user accounts..." />
  if (error || !data) {
    return <ErrorBanner message={error instanceof Error ? error.message : 'Access restricted to System Administrators'} />
  }

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    setErrMsg(null)
    createMutation.mutate()
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-text-primary">User Management</h1>
          <p className="font-body text-body-md text-text-secondary">
            Administrator-only account provisioning, RBAC role assignment, and account activation controls.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowAdd(true)}
          className="inline-flex items-center gap-gutter-sm px-gutter-lg py-gutter-sm rounded-sm bg-primary text-on-primary text-label-lg font-label hover:bg-primary-hover"
        >
          <UserPlus className="w-4 h-4" />
          <span>Add User</span>
        </button>
      </div>

      <section className="bg-surface border border-border rounded overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-secondary border-b border-border">
              <tr>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Name</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Email</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Role</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Status</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Last Login</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase">Created</th>
                <th className="px-gutter-lg py-gutter-sm text-label-sm font-label text-text-secondary uppercase text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border text-body-sm">
              {data.items.map((u) => (
                <tr key={u.user_code}>
                  <td className="px-gutter-lg py-gutter-md font-medium text-text-primary">
                    {u.full_name}
                    <div className="font-mono text-mono-sm text-text-secondary">{u.user_code}</div>
                  </td>
                  <td className="px-gutter-lg py-gutter-md text-text-secondary">{u.email}</td>
                  <td className="px-gutter-lg py-gutter-md">
                    <select
                      aria-label={`Role for ${u.email}`}
                      value={u.role}
                      onChange={(e) =>
                        updateRoleMutation.mutate({ userCode: u.user_code, nextRole: e.target.value as UserRole })
                      }
                      className="rounded-sm border-border text-body-sm py-1"
                    >
                      <option>Fraud Analyst</option>
                      <option>Senior Fraud Analyst</option>
                      <option>Investigation Supervisor</option>
                      <option>System Administrator</option>
                    </select>
                  </td>
                  <td className="px-gutter-lg py-gutter-md">
                    {u.is_active ? (
                      <span className="px-gutter-sm py-0.5 rounded-xs bg-risk-low-bg text-risk-low-text text-label-sm font-label">
                        Active
                      </span>
                    ) : (
                      <span className="px-gutter-sm py-0.5 rounded-xs bg-surface-secondary text-text-secondary text-label-sm font-label">
                        Disabled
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
                    <button
                      type="button"
                      onClick={() => toggleActiveMutation.mutate({ userCode: u.user_code, isActive: !u.is_active })}
                      className="px-gutter-sm py-1 rounded-sm border border-border text-label-sm hover:bg-surface-secondary"
                    >
                      {u.is_active ? 'Deactivate' : 'Activate'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {showAdd && (
        <div className="fixed inset-0 z-50 bg-sidebar/50 flex items-center justify-center p-gutter-lg">
          <form
            onSubmit={handleCreate}
            className="w-full max-w-md bg-surface border border-border rounded p-gutter-xl flex flex-col gap-gutter-md"
          >
            <header className="flex items-center justify-between border-b border-border pb-gutter-sm">
              <h2 className="font-title text-title-lg text-text-primary">Create User Account</h2>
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
              <span className="text-label-md font-label">Initial Password (min 8 chars) *</span>
              <input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} className="rounded-sm border-border text-body-md" />
            </label>
            <label className="flex flex-col gap-gutter-xs">
              <span className="text-label-md font-label">Role *</span>
              <select value={role} onChange={(e) => setRole(e.target.value as UserRole)} className="rounded-sm border-border text-body-md">
                <option>Fraud Analyst</option>
                <option>Senior Fraud Analyst</option>
                <option>Investigation Supervisor</option>
                <option>System Administrator</option>
              </select>
            </label>
            <div className="flex justify-end gap-gutter-sm pt-gutter-sm border-t border-border">
              <button type="button" onClick={() => setShowAdd(false)} className="px-gutter-md py-gutter-xs rounded-sm border border-border text-label-md">Cancel</button>
              <button type="submit" disabled={createMutation.isPending} className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md">
                {createMutation.isPending ? 'Creating...' : 'Create Account'}
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  )
}
