import React, { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, CheckCircle2, Eye, EyeOff, Lock, Mail, ShieldCheck } from 'lucide-react'
import { useAuth } from '@/context/AuthContext'

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const resetMessage = (location.state as { resetMessage?: string } | null)?.resetMessage

  const [email, setEmail] = useState('ananya.sharma@returnshield.in')
  const [password, setPassword] = useState('Analyst@1234')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(email, password)
      navigate('/dashboard')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="bg-background text-text-primary font-body min-h-screen flex flex-col justify-between">
      <header className="w-full px-gutter-xl py-gutter-lg border-b border-border bg-surface flex items-center justify-between">
        <div className="flex items-center gap-gutter-sm">
          <div className="w-8 h-8 rounded-sm bg-sidebar text-on-sidebar flex items-center justify-center">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <div className="flex items-baseline gap-gutter-sm">
            <span className="font-title text-title-md text-text-primary">Return Shield AI</span>
            <span className="font-label text-label-sm text-text-secondary uppercase">Risk Intelligence</span>
          </div>
        </div>
        <div className="flex items-center gap-gutter-md">
          <span className="font-body text-body-sm text-text-secondary">
            Environment: Academic Demo (IN-MUM-01)
          </span>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-gutter-lg py-section">
        <div className="w-full max-w-md bg-surface border border-border rounded p-section flex flex-col gap-gutter-xl">
          <div className="flex flex-col gap-gutter-xs border-b border-border pb-gutter-lg">
            <h1 className="font-headline text-headline-md text-text-primary">
              Sign in to Investigation Portal
            </h1>
            <p className="font-body text-body-md text-text-secondary">
              Enter your corporate credentials to access return fraud operations. Public registration is disabled.
            </p>
          </div>

          {resetMessage && (
            <div
              role="status"
              data-testid="login-reset-success-banner"
              className="p-gutter-sm rounded-sm bg-risk-low-bg border border-risk-low/40 text-risk-low-text text-body-sm flex items-start gap-2"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{resetMessage}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="p-gutter-sm rounded-sm bg-risk-critical-bg border border-border text-risk-critical-text text-body-sm"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="flex flex-col gap-gutter-lg">
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-text-primary">Work Email</span>
              <div className="relative flex items-center">
                <span aria-hidden="true" className="absolute left-gutter-md text-text-secondary pointer-events-none">
                  <Mail className="w-4 h-4" />
                </span>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="analyst@returnshield.in"
                  className="w-full pl-9 pr-gutter-md py-gutter-sm rounded-sm border-border bg-surface text-body-md text-text-primary placeholder:text-text-secondary focus:border-primary focus:ring-1 focus:ring-primary"
                />
              </div>
            </label>

            <div className="flex flex-col gap-gutter-xs">
              <div className="flex items-center justify-between">
                <label htmlFor="password-input" className="font-label text-label-md text-text-primary">
                  Password
                </label>
                <button
                  type="button"
                  data-testid="forgot-password-link"
                  onClick={() => navigate('/forgot-password')}
                  className="text-label-md font-label text-primary hover:underline"
                >
                  Forgot password?
                </button>
              </div>
              <div className="relative flex items-center">
                <span aria-hidden="true" className="absolute left-gutter-md text-text-secondary pointer-events-none">
                  <Lock className="w-4 h-4" />
                </span>
                <input
                  id="password-input"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  autoComplete="current-password"
                  className="w-full pl-9 pr-10 py-gutter-sm rounded-sm border-border bg-surface text-body-md text-text-primary placeholder:text-text-secondary focus:border-primary focus:ring-1 focus:ring-primary"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute right-gutter-sm p-gutter-xs text-text-secondary hover:text-text-primary"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {/* Quick demo role switcher */}
            <div className="p-gutter-sm rounded-sm bg-surface-secondary border border-border flex flex-col gap-gutter-xs">
              <span className="text-label-sm font-label text-text-secondary uppercase">Demo Accounts (Seeded)</span>
              <div className="flex flex-wrap gap-gutter-xs">
                <button
                  type="button"
                  onClick={() => {
                    setEmail('admin@returnshield.in')
                    setPassword('Admin@1234')
                  }}
                  className="px-gutter-sm py-0.5 rounded-xs bg-surface border border-border text-label-sm hover:bg-surface-hover"
                >
                  Admin
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEmail('ananya.sharma@returnshield.in')
                    setPassword('Analyst@1234')
                  }}
                  className="px-gutter-sm py-0.5 rounded-xs bg-surface border border-border text-label-sm hover:bg-surface-hover"
                >
                  Senior Analyst
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEmail('vikram.nair@returnshield.in')
                    setPassword('Supervisor@1234')
                  }}
                  className="px-gutter-sm py-0.5 rounded-xs bg-surface border border-border text-label-sm hover:bg-surface-hover"
                >
                  Supervisor
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEmail('delivery.pune01@returnshield.in')
                    setPassword('Delivery@1234')
                  }}
                  className="px-gutter-sm py-0.5 rounded-xs bg-surface border border-border text-label-sm hover:bg-surface-hover"
                >
                  Delivery Agent
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-60 transition-colors duration-state-change"
            >
              <span className="font-label text-label-lg">
                {submitting ? 'Signing In...' : 'Sign In to Workspace'}
              </span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>

          <div className="pt-gutter-lg border-t border-border flex items-center justify-between text-text-secondary">
            <div className="flex items-center gap-gutter-xs">
              <Lock className="w-3.5 h-3.5 text-risk-low" />
              <span className="font-body text-body-sm text-text-secondary">
                Argon2id · JWT · Audit-logged
              </span>
            </div>
            <span className="font-mono text-mono-sm text-text-secondary">v2.14.0</span>
          </div>
        </div>
      </main>

      <footer className="w-full px-gutter-xl py-gutter-lg border-t border-border bg-surface flex flex-wrap items-center justify-between gap-gutter-md">
        <p className="font-body text-body-sm text-text-secondary">
          © 2026 Return Shield AI · Final-Year Academic Project
        </p>
        <p className="font-body text-body-sm text-text-secondary">
          Authorised Fraud Operations Personnel Only
        </p>
      </footer>
    </div>
  )
}
