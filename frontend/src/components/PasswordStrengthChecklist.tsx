import { Check, CheckCircle2, Circle } from 'lucide-react'
import { useAuthTheme } from '@/components/auth/AuthBrandVisuals'

export const STRONG_PASSWORD_REGEX = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,}$/

export interface PasswordRuleStatus {
  id: string
  label: string
  met: boolean
}

export function getPasswordChecks(password: string): PasswordRuleStatus[] {
  return [
    { id: 'length', label: 'At least 8 characters', met: password.length >= 8 },
    { id: 'uppercase', label: 'One uppercase letter (A-Z)', met: /[A-Z]/.test(password) },
    { id: 'lowercase', label: 'One lowercase letter (a-z)', met: /[a-z]/.test(password) },
    { id: 'digit', label: 'One numerical digit (0-9)', met: /\d/.test(password) },
    { id: 'special', label: 'One special character (!@#$%^&*...)', met: /[^A-Za-z0-9]/.test(password) },
  ]
}

export function isStrongPassword(password: string): boolean {
  return STRONG_PASSWORD_REGEX.test(password)
}

interface PasswordStrengthChecklistProps {
  password: string
  variant?: 'auto' | 'dark' | 'light'
}

export function PasswordStrengthChecklist({ password, variant = 'auto' }: PasswordStrengthChecklistProps) {
  const { isDark: authThemeIsDark } = useAuthTheme()
  const isDark = variant === 'dark' ? true : variant === 'light' ? false : authThemeIsDark

  const checks = getPasswordChecks(password)
  const metCount = checks.filter((c) => c.met).length
  const allValid = isStrongPassword(password)

  const strengthLabel =
    password.length === 0
      ? 'Not entered'
      : allValid
        ? 'Strong Password'
        : metCount >= 4
          ? 'Almost Strong'
          : metCount >= 2
            ? 'Fair'
            : 'Weak'

  const barColor = allValid
    ? 'bg-[#22C55E]'
    : metCount >= 4
      ? 'bg-[#14B8A6]'
      : metCount >= 2
        ? 'bg-[#F59E0B]'
        : 'bg-[#EF4444]'

  return (
    <div
      data-testid="password-strength-checklist"
      aria-live="polite"
      className={`p-3.5 rounded-lg border text-body-sm flex flex-col gap-2.5 transition-colors ${
        allValid
          ? isDark
            ? 'bg-[#052E1E]/55 border-[#22C55E]/40 text-[#86EFAC]'
            : 'bg-risk-low-bg border-risk-low/40 text-risk-low-text'
          : isDark
            ? 'bg-[#0B1420]/90 border-[#263448] text-[#F1F5F9]'
            : 'bg-surface-secondary border-border text-text-primary'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className={`font-label text-[11px] uppercase tracking-wider ${isDark ? 'text-[#94A3B8]' : 'text-text-secondary'}`}>
          Password Strength: <strong className={allValid ? (isDark ? 'text-[#4ADE80]' : 'text-risk-low-text') : (isDark ? 'text-[#F1F5F9]' : 'text-text-primary')}>{strengthLabel}</strong>
        </span>
        {allValid && (
          <span
            data-testid="password-strength-valid"
            className={`inline-flex items-center gap-1 text-[11px] font-semibold ${isDark ? 'text-[#4ADE80]' : 'text-risk-low-text'}`}
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            Strong Password
          </span>
        )}
      </div>

      {/* 5-segment progress meter */}
      <div className="grid grid-cols-5 gap-1.5" aria-hidden="true">
        {checks.map((rule, idx) => (
          <div
            key={rule.id}
            className={`h-1.5 rounded-full transition-colors ${
              idx < metCount ? barColor : isDark ? 'bg-[#1E293B]' : 'bg-border'
            }`}
          />
        ))}
      </div>

      <ul className="grid grid-cols-1 gap-1.5">
        {checks.map((rule) => (
          <li
            key={rule.id}
            data-met={rule.met ? 'true' : 'false'}
            className={`flex items-center gap-2 text-[12px] ${
              rule.met
                ? isDark
                  ? 'text-[#4ADE80] font-medium'
                  : 'text-risk-low-text font-medium'
                : isDark
                  ? 'text-[#94A3B8]'
                  : 'text-text-secondary'
            }`}
          >
            {rule.met ? (
              <Check className={`w-3.5 h-3.5 shrink-0 ${isDark ? 'text-[#22C55E]' : 'text-risk-low'}`} />
            ) : (
              <Circle className={`w-3.5 h-3.5 shrink-0 ${isDark ? 'text-[#475569]' : 'text-text-secondary'}`} />
            )}
            <span>{rule.label}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
