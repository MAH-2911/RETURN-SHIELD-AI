import React, { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, CheckCircle2, ChevronDown, Info, Mail } from 'lucide-react'
import { useAuth } from '@/context/AuthContext'
import { useTheme } from '@/context/ThemeContext'
import { AuthBrandPanel, AuthLayout, ShieldCartLogo, useAuthTheme } from '@/components/auth/AuthBrandVisuals'
import { AuthButton, AuthCard, AuthInput, PasswordInput } from '@/components/auth/AuthPrimitives'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function LoginCardBody() {
  const { isDark } = useAuthTheme()
  const { login } = useAuth()
  const { setPreloginEmail } = useTheme()
  const navigate = useNavigate()
  const location = useLocation()
  const resetMessage = (location.state as { resetMessage?: string } | null)?.resetMessage

  const [email, setEmail] = useState('ananya.sharma@returnshield.in')

  useEffect(() => {
    setPreloginEmail(email)
  }, [email, setPreloginEmail])
  const [password, setPassword] = useState('Analyst@1234')
  const [showPassword, setShowPassword] = useState(false)
  const [rememberMe, setRememberMe] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [showContactAdmin, setShowContactAdmin] = useState(false)
  const [showDemoAccounts, setShowDemoAccounts] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    const cleanEmail = email.trim().toLowerCase()
    if (!EMAIL_PATTERN.test(cleanEmail)) {
      setError('Please enter a valid email address.')
      return
    }
    if (!password) {
      setError('Please enter your password.')
      return
    }
    setSubmitting(true)
    try {
      const loggedUser = await login(cleanEmail, password, rememberMe)
      navigate(loggedUser.role === 'Delivery Agent' ? '/delivery-portal' : '/dashboard')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthCard>
      {/* Centered shield emblem + heading */}
      <div className="flex flex-col items-center text-center gap-2.5 pt-1">
        <ShieldCartLogo size="lg" />
        <div className="space-y-1">
          <h2 className={`text-2xl font-bold tracking-tight ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
            Welcome Back
          </h2>
          <p className={`text-sm ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
            Sign in to your account to continue
          </p>
        </div>
      </div>

      {resetMessage && (
        <div
          role="status"
          data-testid="login-reset-success-banner"
          className={`p-3 rounded-lg border text-[13px] flex items-start gap-2 ${
            isDark
              ? 'bg-[#052E1E]/60 border-[#22C55E]/40 text-[#86EFAC]'
              : 'bg-risk-low-bg border-risk-low/40 text-risk-low-text'
          }`}
        >
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{resetMessage}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className={`p-3 rounded-lg border text-[13px] ${
            isDark
              ? 'bg-[#450A0A]/65 border-[#EF4444]/45 text-[#FCA5A5]'
              : 'bg-risk-critical-bg border-risk-critical/40 text-risk-critical-text'
          }`}
        >
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
        <AuthInput
          id="login-email-input"
          type="email"
          required
          autoComplete="email"
          icon={<Mail className="w-4 h-4" />}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="Email Address"
          aria-label="Email Address"
        />

        <PasswordInput
          id="password-input"
          required
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password"
          aria-label="Password"
          visible={showPassword}
          onToggleVisibility={() => setShowPassword((s) => !s)}
          toggleAriaLabel={showPassword ? 'Hide password' : 'Show password'}
        />

        <div className="flex items-center justify-between gap-2 text-[13px]">
          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              data-testid="login-remember-checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              className={`w-4 h-4 rounded border focus:ring-[#8B7CF6] text-[#6366F1] ${
                isDark ? 'bg-[#0B1420] border-[#263448]' : 'bg-white border-[#CBD5E1]'
              }`}
            />
            <span className={isDark ? 'text-[#CBD5E1]' : 'text-[#334155]'}>Remember Me</span>
          </label>

          <button
            type="button"
            data-testid="forgot-password-link"
            onClick={() => navigate('/forgot-password')}
            className={`font-medium hover:underline focus:outline-none ${
              isDark ? 'text-[#60A5FA] hover:text-[#93C5FD]' : 'text-[#2563EB] hover:text-[#1D4ED8]'
            }`}
          >
            Forgot Password?
          </button>
        </div>

        <AuthButton type="submit" data-testid="login-submit-btn" loading={submitting} className="mt-1">
          <span>{submitting ? 'Signing In...' : 'Sign In'}</span>
          <ArrowRight className="w-4 h-4" />
        </AuthButton>
      </form>

      {/* Contact Administrator */}
      <div className="flex flex-col gap-2.5 pt-1 text-center">
        <p className={`text-[13px] ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
          Don&apos;t have an account?{' '}
          <button
            type="button"
            data-testid="contact-admin-link"
            onClick={() => setShowContactAdmin((v) => !v)}
            className={`font-medium underline-offset-2 hover:underline ${
              isDark ? 'text-[#60A5FA] hover:text-[#93C5FD]' : 'text-[#2563EB] hover:text-[#1D4ED8]'
            }`}
          >
            Contact Administrator
          </button>
        </p>

        {showContactAdmin && (
          <div
            role="note"
            data-testid="contact-admin-notice"
            className={`p-3 rounded-lg border text-left text-[12px] flex items-start gap-2 ${
              isDark
                ? 'bg-[#0B1420] border-[#263448] text-[#CBD5E1]'
                : 'bg-[#F8FAFC] border-[#CBD5E1] text-[#334155]'
            }`}
          >
            <Info className="w-4 h-4 text-[#14B8A6] shrink-0 mt-0.5" />
            <span>
              Public registration is disabled. Request employee provisioning or access restoration from your platform administrator at{' '}
              <a
                href="mailto:admin@returnshield.in"
                className={`underline font-mono ${isDark ? 'text-[#60A5FA]' : 'text-[#2563EB]'}`}
              >
                admin@returnshield.in
              </a>
              .
            </span>
          </div>
        )}

        {/* Academic demo role quick-fill (collapsible to keep default card faithful to reference) */}
        <div className={`pt-2 border-t ${isDark ? 'border-[#1E293B]' : 'border-[#E2E8F0]'}`}>
          <button
            type="button"
            data-testid="toggle-demo-accounts-btn"
            onClick={() => setShowDemoAccounts((v) => !v)}
            className={`w-full flex items-center justify-between text-[11px] uppercase tracking-wider font-medium py-1 ${
              isDark ? 'text-[#64748B] hover:text-[#94A3B8]' : 'text-[#64748B] hover:text-[#0F172A]'
            }`}
          >
            <span>Demo Accounts (Seeded Roles)</span>
            <ChevronDown className={`w-3.5 h-3.5 transition-transform ${showDemoAccounts ? 'rotate-180' : ''}`} />
          </button>
          {showDemoAccounts && (
            <div className="space-y-2 pt-2">
              <div className="flex flex-wrap gap-1.5 justify-center">
                {[
                  { label: 'Admin', email: 'admin@returnshield.in', pw: 'Admin@1234' },
                  { label: 'Senior Analyst', email: 'ananya.sharma@returnshield.in', pw: 'Analyst@1234' },
                  { label: 'Supervisor', email: 'vikram.nair@returnshield.in', pw: 'Supervisor@1234' },
                ].map((acct) => (
                  <button
                    key={acct.label}
                    type="button"
                    onClick={() => {
                      setEmail(acct.email)
                      setPassword(acct.pw)
                      setError(null)
                    }}
                    className={`px-2.5 py-1 rounded-md border text-[11px] font-medium transition-colors ${
                      isDark
                        ? 'bg-[#0B1420] border-[#263448] text-[#CBD5E1] hover:border-[#8B7CF6] hover:text-white'
                        : 'bg-[#F8FAFC] border-[#CBD5E1] text-[#334155] hover:border-[#3B82F6]'
                    }`}
                  >
                    {acct.label}
                  </button>
                ))}
              </div>
              <p className={`text-[10.5px] text-center ${isDark ? 'text-[#64748B]' : 'text-[#64748B]'}`}>
                Delivery Agents sign in using their administrator-assigned email and password.
              </p>
            </div>
          )}
        </div>
      </div>
    </AuthCard>
  )
}

function LoginSplitView() {
  const { isDark } = useAuthTheme()
  return <AuthBrandPanel isDark={isDark} />
}

export function LoginPage() {
  return (
    <AuthLayout showSplitLayout leftContent={<LoginSplitView />}>
      <LoginCardBody />
    </AuthLayout>
  )
}
