import React, { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, CheckCircle2, KeyRound, MailCheck, ShieldAlert } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { AuthLayout, ShieldCartLogo, useAuthTheme } from '@/components/auth/AuthBrandVisuals'
import { AuthButton, AuthCard, AuthInput } from '@/components/auth/AuthPrimitives'

interface VerifyResponse {
  verified: boolean
  user_code: string
  email: string
  verified_at: string
  message: string
}

function VerifyEmailContent() {
  const { isDark } = useAuthTheme()
  const [searchParams] = useSearchParams()
  const urlToken = searchParams.get('token') || ''
  const [manualToken, setManualToken] = useState(urlToken)
  const [status, setStatus] = useState<'idle' | 'verifying' | 'verified' | 'error'>(urlToken ? 'verifying' : 'idle')
  const [result, setResult] = useState<VerifyResponse | null>(null)
  const [errMsg, setErrMsg] = useState<string | null>(null)
  const autoTriggered = useRef(false)

  const runVerification = async (tok: string) => {
    const clean = tok.trim()
    if (!clean) {
      setStatus('error')
      setErrMsg('Please provide a valid verification token.')
      return
    }
    setStatus('verifying')
    setErrMsg(null)
    try {
      const res = await apiFetch<VerifyResponse>('/auth/verify-email', {
        method: 'POST',
        body: JSON.stringify({ token: clean }),
      })
      setResult(res)
      setStatus('verified')
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Email verification failed.')
      setStatus('error')
    }
  }

  useEffect(() => {
    if (urlToken && !autoTriggered.current) {
      autoTriggered.current = true
      runVerification(urlToken)
    }
  }, [urlToken])

  return (
    <>
      <div className="flex items-center gap-3">
        <ShieldCartLogo size="md" />
        <div>
          <div className={`text-lg font-bold tracking-tight ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
            RETURN SHIELD <span className="text-[#8B7CF6]">AI</span>
          </div>
          <div className={`text-[11px] uppercase tracking-wider ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
            Employee Email Verification
          </div>
        </div>
      </div>

      <AuthCard>
        <div className="flex flex-col items-center text-center gap-2">
          <div
            className={`w-11 h-11 rounded-full flex items-center justify-center border ${
              isDark ? 'bg-[#162334] border-[#263448] text-[#14B8A6]' : 'bg-[#EFF6FF] border-[#BFDBFE] text-[#3B82F6]'
            }`}
          >
            <MailCheck className="w-5 h-5" />
          </div>
          <h1 className={`text-xl font-bold tracking-tight ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
            Verify Employee Email
          </h1>
          <p className={`text-[13px] ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
            Confirm your corporate email address to activate operational claim dispatch and notifications.
          </p>
        </div>

        {status === 'verifying' && (
          <div className={`p-3 rounded-lg border text-center text-[13px] ${isDark ? 'bg-[#0B1420] border-[#263448] text-[#93C5FD]' : 'bg-[#EFF6FF] border-[#BFDBFE] text-[#1E40AF]'}`}>
            Verifying single-use token...
          </div>
        )}

        {status === 'verified' && result && (
          <div
            className={`p-4 rounded-lg border text-[13px] flex flex-col gap-2 ${
              isDark
                ? 'bg-[#052E1E]/60 border-[#22C55E]/40 text-[#86EFAC]'
                : 'bg-risk-low-bg border-risk-low/40 text-risk-low-text'
            }`}
          >
            <div className="flex items-center gap-2 font-semibold">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>Email Verified Successfully</span>
            </div>
            <p>{result.message}</p>
            <p className={isDark ? 'text-[#CBD5E1]' : 'text-text-secondary'}>
              Operational assignment notifications and delivery-safe investigation reports can now be dispatched to{' '}
              <strong className="font-mono">{result.email}</strong>.
            </p>
            <Link
              to="/login"
              className="mt-2 w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-semibold text-white bg-gradient-to-r from-[#8B7CF6] to-[#3B82F6] hover:opacity-95"
            >
              <span>Continue to Portal</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        )}

        {status === 'error' && errMsg && (
          <div
            role="alert"
            className={`p-3 rounded-lg border text-[13px] flex flex-col gap-1 ${
              isDark
                ? 'bg-[#450A0A]/65 border-[#EF4444]/45 text-[#FCA5A5]'
                : 'bg-risk-critical-bg border-risk-critical/40 text-risk-critical-text'
            }`}
          >
            <div className="flex items-center gap-1.5 font-semibold">
              <ShieldAlert className="w-4 h-4 shrink-0" />
              <span>Verification Failed</span>
            </div>
            <span>{errMsg}</span>
          </div>
        )}

        {status !== 'verified' && (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              runVerification(manualToken)
            }}
            className="flex flex-col gap-4"
          >
            <AuthInput
              id="verify-email-token-input"
              label="Verification Token"
              icon={<KeyRound className="w-4 h-4" />}
              type="text"
              value={manualToken}
              onChange={(e) => setManualToken(e.target.value)}
              placeholder="Paste verification token from email..."
              className="font-mono"
            />
            <AuthButton type="submit" disabled={!manualToken.trim() || status === 'verifying'} loading={status === 'verifying'}>
              <span>Verify Email Address</span>
              <ArrowRight className="w-4 h-4" />
            </AuthButton>
          </form>
        )}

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
      </AuthCard>
    </>
  )
}

export function VerifyEmailPage() {
  return (
    <AuthLayout centered>
      <VerifyEmailContent />
    </AuthLayout>
  )
}
