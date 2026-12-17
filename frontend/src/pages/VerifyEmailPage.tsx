import React, { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CheckCircle2, MailCheck, ShieldAlert, ShieldCheck } from 'lucide-react'
import { apiFetch } from '@/api/client'
import { ErrorBanner, LoadingPanel } from '@/components/RiskBadge'

interface VerifyResponse {
  verified: boolean
  user_code: string
  email: string
  verified_at: string
  message: string
}

export function VerifyEmailPage() {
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
    <div className="bg-background text-text-primary font-body min-h-screen flex flex-col justify-between">
      <header className="w-full px-gutter-xl py-gutter-lg border-b border-border bg-surface flex items-center justify-between">
        <div className="flex items-center gap-gutter-sm">
          <div className="w-8 h-8 rounded-sm bg-sidebar text-on-sidebar flex items-center justify-center">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <span className="font-title text-title-md text-text-primary">Return Shield AI</span>
        </div>
        <Link to="/login" className="text-label-md font-label text-primary hover:underline">
          Back to Sign In
        </Link>
      </header>

      <main className="flex-1 flex items-center justify-center px-gutter-lg py-section">
        <div className="w-full max-w-md bg-surface border border-border rounded p-section flex flex-col gap-gutter-lg">
          <div className="flex items-center gap-gutter-sm border-b border-border pb-gutter-md">
            <MailCheck className="w-5 h-5 text-primary" />
            <h1 className="font-headline text-headline-md text-text-primary">Employee Email Verification</h1>
          </div>

          {status === 'verifying' && <LoadingPanel label="Verifying single-use token..." />}

          {status === 'verified' && result && (
            <div className="p-gutter-md rounded-sm bg-risk-low-bg border border-border text-risk-low-text flex flex-col gap-gutter-xs text-body-sm">
              <div className="flex items-center gap-gutter-xs font-medium">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>Email Verified Successfully</span>
              </div>
              <p>{result.message}</p>
              <p className="text-text-secondary">
                Operational assignment notifications and delivery-safe investigation reports can now be dispatched to{' '}
                <strong className="font-mono">{result.email}</strong>.
              </p>
              <Link
                to="/login"
                className="mt-gutter-sm inline-flex justify-center px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label"
              >
                Continue to Portal
              </Link>
            </div>
          )}

          {status === 'error' && errMsg && (
            <div className="flex flex-col gap-gutter-sm">
              <div className="flex items-center gap-gutter-xs text-risk-critical-text text-body-sm font-medium">
                <ShieldAlert className="w-4 h-4 shrink-0" />
                <span>Verification Failed</span>
              </div>
              <ErrorBanner message={errMsg} />
            </div>
          )}

          {status !== 'verified' && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                runVerification(manualToken)
              }}
              className="flex flex-col gap-gutter-md"
            >
              <label className="flex flex-col gap-gutter-xs text-body-sm">
                <span className="font-label text-label-md text-text-primary">Verification Token</span>
                <input
                  type="text"
                  value={manualToken}
                  onChange={(e) => setManualToken(e.target.value)}
                  placeholder="Paste verification token from email..."
                  className="rounded-sm border-border bg-surface text-body-sm font-mono"
                />
              </label>
              <button
                type="submit"
                disabled={!manualToken.trim() || status === 'verifying'}
                className="px-gutter-md py-gutter-xs rounded-sm bg-primary text-on-primary text-label-md font-label hover:bg-primary-hover disabled:opacity-50"
              >
                Verify Email Address
              </button>
            </form>
          )}
        </div>
      </main>
    </div>
  )
}
