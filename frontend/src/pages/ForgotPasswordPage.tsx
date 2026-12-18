import React, { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  Mail,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { apiFetch } from '@/api/client'
import {
  isStrongPassword,
  PasswordStrengthChecklist,
} from '@/components/PasswordStrengthChecklist'

type RecoveryStep = 'email' | 'otp' | 'password'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function ForgotPasswordPage() {
  const navigate = useNavigate()

  const [step, setStep] = useState<RecoveryStep>('email')
  const [email, setEmail] = useState('')
  const [otpDigits, setOtpDigits] = useState<string[]>(['', '', '', '', '', ''])
  const [resetToken, setResetToken] = useState<string | null>(null)
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showNewPassword, setShowNewPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [cooldownSec, setCooldownSec] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [infoMessage, setInfoMessage] = useState<string | null>(null)

  const digitRefs = useRef<Array<HTMLInputElement | null>>([])

  useEffect(() => {
    if (cooldownSec <= 0) return
    const timer = window.setInterval(() => {
      setCooldownSec((c) => (c <= 1 ? 0 : c - 1))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldownSec])

  const otpCode = otpDigits.join('')
  const passwordsMatch = newPassword.length > 0 && newPassword === confirmPassword
  const canSubmitNewPassword =
    Boolean(resetToken) && isStrongPassword(newPassword) && passwordsMatch && !submitting

  const handleRequestOtp = async (e?: React.FormEvent) => {
    if (e) e.preventDefault()
    setError(null)
    const cleanEmail = email.trim().toLowerCase()
    if (!EMAIL_PATTERN.test(cleanEmail)) {
      setError('Please enter a valid corporate email address.')
      return
    }
    setSubmitting(true)
    try {
      const res = await apiFetch<{ message: string; cooldown_seconds: number }>(
        '/auth/forgot-password',
        {
          method: 'POST',
          body: JSON.stringify({ email: cleanEmail }),
        }
      )
      setEmail(cleanEmail)
      setInfoMessage(res.message)
      setCooldownSec(res.cooldown_seconds || 60)
      setStep('otp')
      window.setTimeout(() => digitRefs.current[0]?.focus(), 50)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to send verification code.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDigitChange = (index: number, raw: string) => {
    const digitsOnly = raw.replace(/\D/g, '')
    if (!digitsOnly) {
      const next = [...otpDigits]
      next[index] = ''
      setOtpDigits(next)
      return
    }
    if (digitsOnly.length > 1) {
      // Support pasting or multi-char entry across boxes
      const next = [...otpDigits]
      for (let offset = 0; offset < digitsOnly.length && index + offset < 6; offset++) {
        next[index + offset] = digitsOnly[offset]
      }
      setOtpDigits(next)
      const focusIdx = Math.min(5, index + digitsOnly.length)
      digitRefs.current[focusIdx]?.focus()
      return
    }
    const next = [...otpDigits]
    next[index] = digitsOnly
    setOtpDigits(next)
    if (index < 5) {
      digitRefs.current[index + 1]?.focus()
    }
  }

  const handleDigitKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !otpDigits[index] && index > 0) {
      digitRefs.current[index - 1]?.focus()
    }
  }

  const handleDigitPaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (!pasted) return
    e.preventDefault()
    const next = ['', '', '', '', '', '']
    for (let i = 0; i < pasted.length; i++) {
      next[i] = pasted[i]
    }
    setOtpDigits(next)
    digitRefs.current[Math.min(5, pasted.length - 1)]?.focus()
  }

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!/^\d{6}$/.test(otpCode)) {
      setError('Please enter the complete 6-digit verification code.')
      return
    }
    setSubmitting(true)
    try {
      const res = await apiFetch<{ verified: boolean; reset_token: string; message: string }>(
        '/auth/verify-reset-otp',
        {
          method: 'POST',
          body: JSON.stringify({ email: email.trim().toLowerCase(), otp: otpCode }),
        }
      )
      setResetToken(res.reset_token)
      setInfoMessage(res.message)
      setStep('password')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (!resetToken) {
      setStep('email')
      setError('Password reset session expired. Please verify your email again.')
      return
    }
    if (!isStrongPassword(newPassword)) {
      setError('Password does not meet all security requirements.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Password confirmation does not match.')
      return
    }
    setSubmitting(true)
    try {
      const res = await apiFetch<{ reset: boolean; message: string }>('/auth/reset-password', {
        method: 'POST',
        body: JSON.stringify({
          reset_token: resetToken,
          new_password: newPassword,
          confirm_password: confirmPassword,
        }),
      })
      setResetToken(null)
      navigate('/login', {
        replace: true,
        state: { resetMessage: res.message },
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset password.')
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
            <span className="font-label text-label-sm text-text-secondary uppercase">Account Recovery</span>
          </div>
        </div>
        <Link
          to="/login"
          className="inline-flex items-center gap-1.5 text-label-md font-label text-primary hover:underline"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Sign In</span>
        </Link>
      </header>

      <main className="flex-1 flex items-center justify-center px-gutter-lg py-section">
        <div className="w-full max-w-md bg-surface border border-border rounded p-section flex flex-col gap-gutter-lg">
          {/* Progress indicator */}
          <div className="flex items-center justify-between gap-2 text-[11px] font-label uppercase text-text-secondary border-b border-border pb-gutter-md">
            <span className={step === 'email' ? 'text-primary font-semibold' : 'text-risk-low-text'}>
              1. Email
            </span>
            <span className="h-px flex-1 bg-border" />
            <span
              className={
                step === 'otp'
                  ? 'text-primary font-semibold'
                  : step === 'password'
                    ? 'text-risk-low-text'
                    : ''
              }
            >
              2. OTP Code
            </span>
            <span className="h-px flex-1 bg-border" />
            <span className={step === 'password' ? 'text-primary font-semibold' : ''}>
              3. New Password
            </span>
          </div>

          <div className="flex flex-col gap-1">
            <h1 className="font-headline text-headline-md text-text-primary flex items-center gap-2">
              <KeyRound className="w-5 h-5 text-primary" />
              <span>
                {step === 'email'
                  ? 'Recover Your Password'
                  : step === 'otp'
                    ? 'Enter 6-Digit Verification Code'
                    : 'Set New Strong Password'}
              </span>
            </h1>
            <p className="font-body text-body-sm text-text-secondary">
              {step === 'email'
                ? 'Enter your registered employee email to receive a 5-minute single-use verification code.'
                : step === 'otp'
                  ? `Enter the 6-digit code sent to ${email}. Valid for 5 minutes (max 5 attempts).`
                  : 'Create a strong password that satisfies all security rules and differs from your current password.'}
            </p>
          </div>

          {infoMessage && (
            <div
              role="status"
              className="p-gutter-sm rounded-sm bg-primary-container border border-primary/20 text-on-primary-container text-body-sm flex items-start gap-2"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{infoMessage}</span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="p-gutter-sm rounded-sm bg-risk-critical-bg border border-risk-critical/40 text-risk-critical-text text-body-sm"
            >
              {error}
            </div>
          )}

          {step === 'email' && (
            <form onSubmit={handleRequestOtp} className="flex flex-col gap-gutter-lg">
              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">Registered Work Email</span>
                <div className="relative flex items-center">
                  <span aria-hidden="true" className="absolute left-gutter-md text-text-secondary pointer-events-none">
                    <Mail className="w-4 h-4" />
                  </span>
                  <input
                    data-testid="forgot-email-input"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="employee@returnshield.in"
                    className="w-full pl-9 pr-gutter-md py-gutter-sm rounded-sm border-border bg-surface text-body-md text-text-primary focus:border-primary focus:ring-1 focus:ring-primary"
                  />
                </div>
              </label>

              <button
                type="submit"
                data-testid="forgot-send-otp-btn"
                disabled={submitting || !email.trim()}
                className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-60"
              >
                <span>{submitting ? 'Sending Verification Code...' : 'Send Verification Code'}</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          )}

          {step === 'otp' && (
            <form onSubmit={handleVerifyOtp} className="flex flex-col gap-gutter-lg">
              <div className="flex flex-col gap-2">
                <span className="font-label text-label-md text-text-primary">6-Digit OTP Code</span>
                <div className="grid grid-cols-6 gap-2">
                  {otpDigits.map((digit, idx) => (
                    <input
                      key={idx}
                      ref={(el) => {
                        digitRefs.current[idx] = el
                      }}
                      data-testid={`otp-digit-${idx}`}
                      type="text"
                      inputMode="numeric"
                      autoComplete={idx === 0 ? 'one-time-code' : 'off'}
                      maxLength={6}
                      aria-label={`OTP digit ${idx + 1}`}
                      value={digit}
                      onChange={(e) => handleDigitChange(idx, e.target.value)}
                      onKeyDown={(e) => handleDigitKeyDown(idx, e)}
                      onPaste={handleDigitPaste}
                      className="h-12 text-center font-mono text-headline-md rounded-sm border border-border-strong bg-background text-text-primary focus:border-primary focus:ring-1 focus:ring-primary"
                    />
                  ))}
                </div>
              </div>

              <button
                type="submit"
                data-testid="verify-otp-btn"
                disabled={submitting || otpCode.length !== 6}
                className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-60"
              >
                <span>{submitting ? 'Verifying Code...' : 'Verify OTP & Continue'}</span>
                <ArrowRight className="w-4 h-4" />
              </button>

              <div className="flex items-center justify-between text-body-sm pt-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => {
                    setStep('email')
                    setOtpDigits(['', '', '', '', '', ''])
                    setError(null)
                  }}
                  className="text-text-secondary hover:text-text-primary inline-flex items-center gap-1"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  <span>Change Email</span>
                </button>
                <button
                  type="button"
                  data-testid="resend-otp-btn"
                  disabled={cooldownSec > 0 || submitting}
                  onClick={() => handleRequestOtp()}
                  className="inline-flex items-center gap-1 text-primary font-medium hover:underline disabled:text-text-secondary disabled:no-underline"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>
                    {cooldownSec > 0 ? `Resend in ${cooldownSec}s` : 'Resend Code'}
                  </span>
                </button>
              </div>
            </form>
          )}

          {step === 'password' && (
            <form onSubmit={handleResetPassword} className="flex flex-col gap-gutter-md">
              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">New Password</span>
                <div className="relative flex items-center">
                  <span aria-hidden="true" className="absolute left-gutter-md text-text-secondary pointer-events-none">
                    <Lock className="w-4 h-4" />
                  </span>
                  <input
                    data-testid="reset-new-password-input"
                    type={showNewPassword ? 'text' : 'password'}
                    required
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Enter new strong password"
                    autoComplete="new-password"
                    className="w-full pl-9 pr-10 py-gutter-sm rounded-sm border-border bg-surface text-body-md text-text-primary"
                  />
                  <button
                    type="button"
                    onClick={() => setShowNewPassword((s) => !s)}
                    aria-label={showNewPassword ? 'Hide new password' : 'Show new password'}
                    className="absolute right-gutter-sm p-gutter-xs text-text-secondary hover:text-text-primary"
                  >
                    {showNewPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </label>

              <PasswordStrengthChecklist password={newPassword} />

              <label className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-text-primary">Confirm New Password</span>
                <div className="relative flex items-center">
                  <span aria-hidden="true" className="absolute left-gutter-md text-text-secondary pointer-events-none">
                    <Lock className="w-4 h-4" />
                  </span>
                  <input
                    data-testid="reset-confirm-password-input"
                    type={showConfirmPassword ? 'text' : 'password'}
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter new password"
                    autoComplete="new-password"
                    className="w-full pl-9 pr-10 py-gutter-sm rounded-sm border-border bg-surface text-body-md text-text-primary"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword((s) => !s)}
                    aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    className="absolute right-gutter-sm p-gutter-xs text-text-secondary hover:text-text-primary"
                  >
                    {showConfirmPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
                {confirmPassword.length > 0 && !passwordsMatch && (
                  <span className="text-[12px] text-risk-critical-text">Passwords do not match.</span>
                )}
              </label>

              <button
                type="submit"
                data-testid="reset-submit-btn"
                disabled={!canSubmitNewPassword}
                className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-gutter-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-50 mt-2"
              >
                <span>{submitting ? 'Updating Password...' : 'Reset Password'}</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>
          )}
        </div>
      </main>
    </div>
  )
}
