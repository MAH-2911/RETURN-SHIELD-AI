import { Check, CheckCircle2, Circle } from 'lucide-react'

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
}

export function PasswordStrengthChecklist({ password }: PasswordStrengthChecklistProps) {
  const checks = getPasswordChecks(password)
  const allValid = isStrongPassword(password)

  return (
    <div
      data-testid="password-strength-checklist"
      aria-live="polite"
      className={`p-3 rounded-sm border text-body-sm flex flex-col gap-2 transition-colors ${
        allValid
          ? 'bg-risk-low-bg border-risk-low/40 text-risk-low-text'
          : 'bg-surface-secondary border-border text-text-primary'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-label text-label-sm uppercase">Password Requirements</span>
        {allValid && (
          <span
            data-testid="password-strength-valid"
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-risk-low-text"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            Strong Password
          </span>
        )}
      </div>
      <ul className="grid grid-cols-1 gap-1">
        {checks.map((rule) => (
          <li
            key={rule.id}
            data-met={rule.met ? 'true' : 'false'}
            className={`flex items-center gap-2 text-[12px] ${
              rule.met ? 'text-risk-low-text font-medium' : 'text-text-secondary'
            }`}
          >
            {rule.met ? (
              <Check className="w-3.5 h-3.5 text-risk-low shrink-0" />
            ) : (
              <Circle className="w-3.5 h-3.5 text-text-secondary shrink-0" />
            )}
            <span>{rule.label}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
