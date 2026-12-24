import React, { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowLeft, ArrowRight, CheckCircle2, KeyRound, Mail, RefreshCw, ShieldCheck } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { isStrongPassword, PasswordStrengthChecklist } from '@/components/PasswordStrengthChecklist'
import { AuthLayout, ShieldCartLogo, useAuthTheme } from '@/components/auth/AuthBrandVisuals'
import { AuthButton, AuthCard, AuthInput, OTPInput, PasswordInput } from '@/components/auth/AuthPrimitives'

type RecoveryStep = 'email' | 'otp' | 'password' | 'success'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function ForgotPasswordContent() {
  const { isDark } = useAuthTheme()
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
  const [resetDoneMsg, setResetDoneMsg] = useState<string>('')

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
      setError('Passwords do not match.')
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
      setInfoMessage(null)
      setResetDoneMsg(res.message)
      setStep('success')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset password.')
    } finally {
      setSubmitting(false)
    }
  }

  const stepIndex = step === 'email' ? 1 : step === 'otp' ? 2 : 3

  return (
    <>
      {/* Brand header */}
      <div className="flex items-center gap-3">
        <ShieldCartLogo size="md" />
        <div>
          <div className={`text-lg font-bold tracking-tight ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
            RETURN SHIELD <span className="text-[#8B7CF6]">AI</span>
          </div>
          <div className={`text-[11px] uppercase tracking-wider ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
            Detect • Investigate • Prevent
          </div>
        </div>
      </div>

      <AuthCard>
        {/* 3-step progress bar */}
        {step !== 'success' && (
          <div className={`flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider pb-3 border-b ${isDark ? 'border-[#263448]' : 'border-[#E2E8F0]'}`}>
            {[
              { idx: 1, label: '1. Email' },
              { idx: 2, label: '2. Verify' },
              { idx: 3, label: '3. Reset' },
            ].map((item, arrIdx) => {
              const active = stepIndex === item.idx
              const completed = stepIndex > item.idx
              return (
                <React.Fragment key={item.idx}>
                  <span
                    className={
                      completed
                        ? 'text-[#14B8A6] font-semibold'
                        : active
                          ? 'text-[#8B7CF6] font-semibold'
                          : isDark
                            ? 'text-[#64748B]'
                            : 'text-[#94A3B8]'
                    }
                  >
                    {item.label}
                  </span>
                  {arrIdx < 2 && (
                    <span
                      className={`h-px flex-1 ${
                        completed
                          ? 'bg-[#14B8A6]'
                          : isDark
                            ? 'bg-[#263448]'
                            : 'bg-[#E2E8F0]'
                      }`}
                    />
                  )}
                </React.Fragment>
              )
            })}
          </div>
        )}

        {/* Heading & description */}
        <div className="flex flex-col items-center text-center gap-2">
          <div
            className={`w-11 h-11 rounded-full flex items-center justify-center border ${
              step === 'success'
                ? 'bg-[#052E1E]/70 border-[#22C55E]/50 text-[#22C55E]'
                : isDark
                  ? 'bg-[#162334] border-[#263448] text-[#14B8A6]'
                  : 'bg-[#EFF6FF] border-[#BFDBFE] text-[#3B82F6]'
            }`}
          >
            {step === 'success' ? (
              <ShieldCheck className="w-5 h-5" />
            ) : (
              <KeyRound className="w-5 h-5" />
            )}
          </div>
          <h1 className={`text-xl font-bold tracking-tight ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
            {step === 'email'
              ? 'Forgot Your Password?'
              : step === 'otp'
                ? 'Verify Your Identity'
                : step === 'password'
                  ? 'Create a New Password'
                  : 'Password Reset Complete'}
          </h1>
          <p className={`text-[13px] leading-relaxed ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
            {step === 'email'
              ? 'Enter your registered email address. We will send you a verification code to securely reset your password.'
              : step === 'otp'
                ? 'Enter the six-digit verification code sent to your registered email address.'
                : step === 'password'
                  ? 'Choose a strong password to secure your RETURN SHIELD AI account.'
                  : 'Your credentials have been updated securely.'}
          </p>
        </div>

        {infoMessage && step !== 'success' && (
          <div
            role="status"
            className={`p-3 rounded-lg border text-[13px] flex items-start gap-2 ${
              isDark
                ? 'bg-[#0F2942]/60 border-[#3B82F6]/40 text-[#93C5FD]'
                : 'bg-[#EFF6FF] border-[#BFDBFE] text-[#1E40AF]'
            }`}
          >
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-[#14B8A6]" />
            <span>{infoMessage}</span>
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

        {/* Step 1: Email */}
        {step === 'email' && (
          <form onSubmit={handleRequestOtp} noValidate className="flex flex-col gap-4">
            <AuthInput
              id="forgot-email-input"
              data-testid="forgot-email-input"
              type="email"
              required
              autoComplete="email"
              icon={<Mail className="w-4 h-4" />}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Registered email address"
              aria-label="Registered email address"
            />

            <AuthButton
              type="submit"
              data-testid="forgot-send-otp-btn"
              loading={submitting}
              disabled={!email.trim() || submitting}
            >
              <span>{submitting ? 'Sending Verification Code...' : 'Send Verification Code'}</span>
              <ArrowRight className="w-4 h-4" />
            </AuthButton>
          </form>
        )}

        {/* Step 2: 6-digit OTP */}
        {step === 'otp' && (
          <form onSubmit={handleVerifyOtp} className="flex flex-col gap-4">
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between text-[12px]">
                <span className={isDark ? 'text-[#CBD5E1] font-medium' : 'text-[#334155] font-medium'}>
                  6-Digit Verification Code
                </span>
                <span className="font-mono text-[#14B8A6] truncate max-w-[190px]" title={email}>
                  {email}
                </span>
              </div>
              <OTPInput
                digits={otpDigits}
                digitRefs={digitRefs}
                onChangeDigit={handleDigitChange}
                onKeyDownDigit={handleDigitKeyDown}
                onPasteDigits={handleDigitPaste}
              />
              <span className={`text-[11px] ${isDark ? 'text-[#64748B]' : 'text-[#64748B]'}`}>
                Single-use code expires in 5 minutes (maximum 5 verification attempts).
              </span>
            </div>

            <AuthButton
              type="submit"
              data-testid="verify-otp-btn"
              loading={submitting}
              disabled={submitting || otpCode.length !== 6}
            >
              <span>{submitting ? 'Verifying Code...' : 'Verify OTP & Continue'}</span>
              <ArrowRight className="w-4 h-4" />
            </AuthButton>

            <div className={`flex items-center justify-between text-[13px] pt-3 border-t ${isDark ? 'border-[#263448]' : 'border-[#E2E8F0]'}`}>
              <button
                type="button"
                onClick={() => {
                  setStep('email')
                  setOtpDigits(['', '', '', '', '', ''])
                  setError(null)
                }}
                className={`inline-flex items-center gap-1 ${isDark ? 'text-[#94A3B8] hover:text-[#F1F5F9]' : 'text-[#475569] hover:text-[#0F172A]'}`}
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Change Email</span>
              </button>
              <button
                type="button"
                data-testid="resend-otp-btn"
                disabled={cooldownSec > 0 || submitting}
                onClick={() => handleRequestOtp()}
                className={`inline-flex items-center gap-1.5 font-medium hover:underline disabled:opacity-50 disabled:no-underline ${
                  isDark ? 'text-[#60A5FA] hover:text-[#93C5FD]' : 'text-[#2563EB] hover:text-[#1D4ED8]'
                }`}
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>{cooldownSec > 0 ? `Resend in ${cooldownSec}s` : 'Resend Code'}</span>
              </button>
            </div>
          </form>
        )}

        {/* Step 3: Create New Password */}
        {step === 'password' && (
          <form onSubmit={handleResetPassword} className="flex flex-col gap-4">
            <PasswordInput
              id="reset-new-password-input"
              data-testid="reset-new-password-input"
              label="New Password"
              required
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New Password"
              visible={showNewPassword}
              onToggleVisibility={() => setShowNewPassword((s) => !s)}
              toggleAriaLabel={showNewPassword ? 'Hide new password' : 'Show new password'}
            />

            <PasswordStrengthChecklist password={newPassword} />

            <PasswordInput
              id="reset-confirm-password-input"
              data-testid="reset-confirm-password-input"
              label="Confirm New Password"
              required
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Confirm New Password"
              visible={showConfirmPassword}
              onToggleVisibility={() => setShowConfirmPassword((s) => !s)}
              toggleAriaLabel={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
              error={confirmPassword.length > 0 && !passwordsMatch ? 'Passwords do not match.' : null}
            />

            <AuthButton
              type="submit"
              data-testid="reset-submit-btn"
              loading={submitting}
              disabled={!canSubmitNewPassword}
              className="mt-1"
            >
              <span>{submitting ? 'Updating Password...' : 'Reset Password'}</span>
              <ArrowRight className="w-4 h-4" />
            </AuthButton>
          </form>
        )}

        {/* Step 4: Success screen with explicit Return to Sign In button */}
        {step === 'success' && (
          <div data-testid="reset-success-panel" className="flex flex-col gap-4">
            <div
              role="status"
              className={`p-3.5 rounded-lg border text-[13px] flex items-start gap-2.5 ${
                isDark
                  ? 'bg-[#052E1E]/60 border-[#22C55E]/40 text-[#86EFAC]'
                  : 'bg-risk-low-bg border-risk-low/40 text-risk-low-text'
              }`}
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{resetDoneMsg}</span>
            </div>
            <AuthButton
              type="button"
              data-testid="reset-return-login-btn"
              onClick={() =>
                navigate('/login', {
                  replace: true,
                  state: { resetMessage: resetDoneMsg },
                })
              }
            >
              <span>Return to Sign In</span>
              <ArrowRight className="w-4 h-4" />
            </AuthButton>
          </div>
        )}

        {step !== 'success' && (
          <div className={`text-center pt-2 border-t ${isDark ? 'border-[#263448]' : 'border-[#E2E8F0]'}`}>
            <Link
              to="/login"
              className={`inline-flex items-center gap-1.5 text-[13px] font-medium hover:underline ${
                isDark ? 'text-[#60A5FA] hover:text-[#93C5FD]' : 'text-[#2563EB] hover:text-[#1D4ED8]'
              }`}
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Sign In</span>
            </Link>
          </div>
        )}
      </AuthCard>
    </>
  )
}

export function ForgotPasswordPage() {
  return (
    <AuthLayout centered>
      <ForgotPasswordContent />
    </AuthLayout>
  )
}
