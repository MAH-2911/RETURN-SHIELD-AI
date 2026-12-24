import React from 'react'
import { Eye, EyeOff, Lock } from 'lucide-react'
import { useAuthTheme } from './AuthBrandVisuals'

export function AuthCard({
  children,
  className = '',
}: {
  children: React.ReactNode
  className?: string
}) {
  const { isDark } = useAuthTheme()
  return (
    <div
      className={`w-full max-w-[440px] rounded-2xl border p-6 sm:p-8 flex flex-col gap-5 backdrop-blur-md transition-colors ${
        isDark
          ? 'bg-[#111C2A]/95 border-[#263448] shadow-[0_24px_60px_rgba(2,8,23,0.72),0_0_0_1px_rgba(139,124,246,0.08)] text-[#F1F5F9]'
          : 'bg-white border-[#CBD5E1] shadow-[0_20px_50px_rgba(15,23,42,0.10)] text-[#0F172A]'
      } ${className}`}
    >
      {children}
    </div>
  )
}

interface AuthInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string
  icon?: React.ReactNode
  rightAdornment?: React.ReactNode
  error?: string | null
  forceDark?: boolean
}

export function AuthInput({
  label,
  icon,
  rightAdornment,
  error,
  forceDark = false,
  className = '',
  id,
  ...props
}: AuthInputProps) {
  const { isDark: themeIsDark } = useAuthTheme()
  const dark = forceDark || themeIsDark

  return (
    <div className="flex flex-col gap-1.5">
      {label && (
        <label
          htmlFor={id}
          className={`text-[12px] font-medium ${dark ? 'text-[#CBD5E1]' : 'text-[#334155]'}`}
        >
          {label}
        </label>
      )}
      <div className="relative flex items-center">
        {icon && (
          <span
            aria-hidden="true"
            className={`absolute left-3.5 pointer-events-none ${dark ? 'text-[#94A3B8]' : 'text-[#64748B]'}`}
          >
            {icon}
          </span>
        )}
        <input
          id={id}
          className={`w-full py-2.5 rounded-lg border text-sm transition-all focus:outline-none focus:ring-2 ${
            icon ? 'pl-10' : 'pl-3.5'
          } ${rightAdornment ? 'pr-11' : 'pr-3.5'} ${
            dark
              ? 'bg-[#0B1420] border-[#263448] text-[#F1F5F9] placeholder:text-[#64748B] focus:border-[#8B7CF6] focus:ring-[#8B7CF6]/30'
              : 'bg-[#F8FAFC] border-[#CBD5E1] text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#3B82F6] focus:ring-[#3B82F6]/25'
          } ${error ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[#EF4444]/30' : ''} ${className}`}
          {...props}
        />
        {rightAdornment && <div className="absolute right-2.5 flex items-center">{rightAdornment}</div>}
      </div>
      {error && <span className="text-[12px] text-[#EF4444]">{error}</span>}
    </div>
  )
}

interface PasswordInputProps extends Omit<AuthInputProps, 'type' | 'icon' | 'rightAdornment'> {
  visible: boolean
  onToggleVisibility: () => void
  toggleAriaLabel?: string
}

export function PasswordInput({
  visible,
  onToggleVisibility,
  toggleAriaLabel,
  forceDark = false,
  ...rest
}: PasswordInputProps) {
  const { isDark: themeIsDark } = useAuthTheme()
  const dark = forceDark || themeIsDark

  return (
    <AuthInput
      {...rest}
      forceDark={forceDark}
      type={visible ? 'text' : 'password'}
      icon={<Lock className="w-4 h-4" />}
      rightAdornment={
        <button
          type="button"
          onClick={onToggleVisibility}
          aria-label={toggleAriaLabel || (visible ? 'Hide password' : 'Show password')}
          className={`p-1.5 rounded-md transition-colors ${
            dark
              ? 'text-[#94A3B8] hover:text-[#F1F5F9] hover:bg-[#162334]'
              : 'text-[#64748B] hover:text-[#0F172A] hover:bg-[#E2E8F0]'
          }`}
        >
          {visible ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      }
    />
  )
}

export function AuthButton({
  children,
  loading = false,
  className = '',
  disabled,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { loading?: boolean }) {
  return (
    <button
      disabled={disabled || loading}
      className={`w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-lg text-sm font-semibold text-white bg-gradient-to-r from-[#8B7CF6] via-[#6366F1] to-[#3B82F6] hover:from-[#7C6CF0] hover:to-[#2563EB] shadow-[0_10px_25px_rgba(99,102,241,0.32)] transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-[#8B7CF6] focus:ring-offset-2 focus:ring-offset-[#080F19] disabled:opacity-50 disabled:cursor-not-allowed disabled:shadow-none ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

interface OTPInputProps {
  digits: string[]
  digitRefs: React.MutableRefObject<Array<HTMLInputElement | null>>
  onChangeDigit: (index: number, raw: string) => void
  onKeyDownDigit: (index: number, e: React.KeyboardEvent<HTMLInputElement>) => void
  onPasteDigits: (e: React.ClipboardEvent<HTMLInputElement>) => void
}

export function OTPInput({
  digits,
  digitRefs,
  onChangeDigit,
  onKeyDownDigit,
  onPasteDigits,
}: OTPInputProps) {
  const { isDark } = useAuthTheme()
  return (
    <div className="grid grid-cols-6 gap-2 sm:gap-2.5">
      {digits.map((digit, idx) => {
        const filled = Boolean(digit)
        return (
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
            onChange={(e) => onChangeDigit(idx, e.target.value)}
            onKeyDown={(e) => onKeyDownDigit(idx, e)}
            onPaste={onPasteDigits}
            className={`h-12 sm:h-13 w-full text-center font-mono text-xl font-semibold rounded-lg border transition-all focus:outline-none focus:ring-2 ${
              isDark
                ? `${filled ? 'border-[#14B8A6] bg-[#162334]' : 'border-[#263448] bg-[#0B1420]'} text-[#F1F5F9] focus:border-[#8B7CF6] focus:ring-[#8B7CF6]/35`
                : `${filled ? 'border-[#14B8A6] bg-[#F0FDFA]' : 'border-[#CBD5E1] bg-[#F8FAFC]'} text-[#0F172A] focus:border-[#3B82F6] focus:ring-[#3B82F6]/30`
            }`}
          />
        )
      })}
    </div>
  )
}
