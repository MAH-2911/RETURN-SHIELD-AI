import React from 'react'
import { Moon, Network, ShieldCheck, Sun, TrendingUp, Zap } from 'lucide-react'
import { useOptionalTheme, useTheme } from '@/context/ThemeContext'

export type AuthThemeMode = 'dark' | 'light'

export function ShieldCartLogo({ size = 'md' }: { size?: 'sm' | 'md' | 'lg' }) {
  const dim = size === 'lg' ? 'w-14 h-14' : size === 'sm' ? 'w-9 h-9' : 'w-11 h-11'
  return (
    <div className={`relative inline-flex items-center justify-center ${dim} shrink-0 select-none`}>
      <div
        aria-hidden="true"
        className="absolute inset-0 rounded-full bg-gradient-to-br from-[#8B7CF6]/35 via-[#3B82F6]/25 to-[#14B8A6]/35 blur-md"
      />
      <svg viewBox="0 0 64 64" className="relative w-full h-full drop-shadow-[0_4px_14px_rgba(59,130,246,0.35)]" aria-hidden="true">
        <defs>
          <linearGradient id="rs-shield-grad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#14B8A6" />
            <stop offset="50%" stopColor="#3B82F6" />
            <stop offset="100%" stopColor="#8B7CF6" />
          </linearGradient>
          <linearGradient id="rs-shield-fill" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#0E2238" />
            <stop offset="100%" stopColor="#121B33" />
          </linearGradient>
        </defs>
        <path
          d="M32 5 L53 13.5 V30 C53 43.8 43.9 54.4 32 59 C20.1 54.4 11 43.8 11 30 V13.5 L32 5 Z"
          fill="url(#rs-shield-fill)"
          stroke="url(#rs-shield-grad)"
          strokeWidth="3.2"
          strokeLinejoin="round"
        />
        {/* Inner cart emblem */}
        <path
          d="M21 22 H25.2 L28.4 35.5 H42.5 L45.2 25.5 H26.2"
          fill="none"
          stroke="#7DD3FC"
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="30" cy="40.5" r="2.1" fill="#A5B4FC" />
        <circle cx="41" cy="40.5" r="2.1" fill="#A5B4FC" />
      </svg>
    </div>
  )
}

function FraudPackageIllustration({ isDark }: { isDark: boolean }) {
  return (
    <div className="relative w-full max-w-[460px] mx-auto select-none pointer-events-none" aria-hidden="true">
      <svg viewBox="0 0 520 265" className="w-full h-auto overflow-visible">
        <defs>
          <radialGradient id="rs-floor-glow" cx="50%" cy="72%" r="48%">
            <stop offset="0%" stopColor="#3B82F6" stopOpacity={isDark ? '0.32' : '0.18'} />
            <stop offset="55%" stopColor="#14B8A6" stopOpacity={isDark ? '0.14' : '0.08'} />
            <stop offset="100%" stopColor="#080F19" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="rs-box-top" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#60A5FA" />
            <stop offset="100%" stopColor="#3B82F6" />
          </linearGradient>
          <linearGradient id="rs-box-left" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#2563EB" />
            <stop offset="100%" stopColor="#1E3A8A" />
          </linearGradient>
          <linearGradient id="rs-box-right" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#4F46E5" />
            <stop offset="100%" stopColor="#1D2B53" />
          </linearGradient>
          <linearGradient id="rs-card-bg" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={isDark ? '#162334' : '#1E293B'} stopOpacity="0.88" />
            <stop offset="100%" stopColor={isDark ? '#0B1420' : '#0F172A'} stopOpacity="0.92" />
          </linearGradient>
        </defs>

        {/* Orbital floor rings */}
        <ellipse cx="260" cy="212" rx="225" ry="44" fill="url(#rs-floor-glow)" />
        <ellipse cx="260" cy="212" rx="185" ry="30" fill="none" stroke="#14B8A6" strokeOpacity="0.24" strokeWidth="1.2" />
        <ellipse cx="260" cy="212" rx="125" ry="18" fill="none" stroke="#3B82F6" strokeOpacity="0.38" strokeWidth="1.2" strokeDasharray="5 5" />

        {/* Subtle network connection traces */}
        <path d="M126 112 L212 136 M318 136 L392 108 M260 110 L260 72 M176 184 L214 176 M316 176 L354 188" stroke="#38BDF8" strokeOpacity="0.35" strokeWidth="1.2" strokeDasharray="4 4" />
        <circle cx="176" cy="184" r="3" fill="#14B8A6" opacity="0.85" />
        <circle cx="392" cy="108" r="3" fill="#8B7CF6" opacity="0.85" />
        <circle cx="260" cy="72" r="3" fill="#38BDF8" opacity="0.75" />

        {/* Back subtle dossier card */}
        <g transform="translate(205, 58) rotate(-3)">
          <rect x="0" y="0" width="112" height="62" rx="9" fill="url(#rs-card-bg)" stroke="#334155" strokeWidth="1.2" />
          <line x1="16" y1="20" x2="62" y2="20" stroke="#475569" strokeWidth="3" strokeLinecap="round" />
          <line x1="16" y1="32" x2="88" y2="32" stroke="#334155" strokeWidth="2.5" strokeLinecap="round" />
          <line x1="16" y1="44" x2="72" y2="44" stroke="#334155" strokeWidth="2.5" strokeLinecap="round" />
        </g>

        {/* Left glassmorphic investigation panel */}
        <g transform="translate(46, 78) rotate(-5)">
          <rect x="0" y="0" width="118" height="78" rx="10" fill="url(#rs-card-bg)" stroke="#2DD4BF" strokeOpacity="0.4" strokeWidth="1.4" />
          <circle cx="28" cy="36" r="14" fill="#0F2942" stroke="#38BDF8" strokeWidth="1.6" />
          <circle cx="26" cy="34" r="6" fill="none" stroke="#38BDF8" strokeWidth="2" />
          <line x1="31" y1="39" x2="36" y2="44" stroke="#38BDF8" strokeWidth="2.2" strokeLinecap="round" />
          <line x1="52" y1="25" x2="98" y2="25" stroke="#94A3B8" strokeOpacity="0.75" strokeWidth="3" strokeLinecap="round" />
          <line x1="52" y1="37" x2="104" y2="37" stroke="#64748B" strokeOpacity="0.65" strokeWidth="2.5" strokeLinecap="round" />
          <line x1="52" y1="49" x2="86" y2="49" stroke="#64748B" strokeOpacity="0.65" strokeWidth="2.5" strokeLinecap="round" />
          <line x1="18" y1="62" x2="96" y2="62" stroke="#14B8A6" strokeOpacity="0.5" strokeWidth="2.2" strokeLinecap="round" />
        </g>

        {/* Right glassmorphic alert panel */}
        <g transform="translate(342, 74) rotate(5)">
          <rect x="0" y="0" width="124" height="76" rx="10" fill="url(#rs-card-bg)" stroke="#6366F1" strokeOpacity="0.45" strokeWidth="1.4" />
          <path d="M29 22 L43 47 H15 Z" fill="#EF4444" fillOpacity="0.9" stroke="#FCA5A5" strokeWidth="1" strokeLinejoin="round" />
          <line x1="29" y1="31" x2="29" y2="38" stroke="#FFFFFF" strokeWidth="2.2" strokeLinecap="round" />
          <circle cx="29" cy="42.5" r="1.3" fill="#FFFFFF" />
          <line x1="54" y1="26" x2="104" y2="26" stroke="#CBD5E1" strokeOpacity="0.75" strokeWidth="3" strokeLinecap="round" />
          <line x1="54" y1="38" x2="108" y2="38" stroke="#64748B" strokeOpacity="0.65" strokeWidth="2.5" strokeLinecap="round" />
          <line x1="54" y1="50" x2="92" y2="50" stroke="#EF4444" strokeOpacity="0.65" strokeWidth="2.5" strokeLinecap="round" />
        </g>

        {/* Floating return parcel isometric cube */}
        <g transform="translate(208, 108)">
          {/* Top face */}
          <polygon points="52,0 104,24 52,48 0,24" fill="url(#rs-box-top)" stroke="#93C5FD" strokeOpacity="0.65" strokeWidth="1.2" />
          {/* Tape strip on top */}
          <polygon points="36,7 68,22 54,29 22,14" fill="#DBEAFE" fillOpacity="0.6" />
          {/* Left face */}
          <polygon points="0,24 52,48 52,102 0,78" fill="url(#rs-box-left)" stroke="#60A5FA" strokeOpacity="0.35" strokeWidth="1" />
          {/* Vertical tape continuation */}
          <polygon points="20,33 34,39.5 34,58 20,51.5" fill="#93C5FD" fillOpacity="0.55" />
          {/* Right face */}
          <polygon points="52,48 104,24 104,78 52,102" fill="url(#rs-box-right)" stroke="#818CF8" strokeOpacity="0.4" strokeWidth="1" />
          {/* Curved return arrow symbol on parcel */}
          <path
            d="M84 56 C84 48 77 45 70 49 L65 52 M69 44 L64 52 L73 54"
            fill="none"
            stroke="#E0F2FE"
            strokeWidth="3.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M70 67 C78 70 84 64 84 56"
            fill="none"
            stroke="#7DD3FC"
            strokeWidth="3.2"
            strokeLinecap="round"
          />
        </g>

        {/* Bottom-right floating verified shield orb */}
        <g transform="translate(332, 166)">
          <circle cx="28" cy="28" r="27" fill={isDark ? '#0B1B2E' : '#1E293B'} fillOpacity="0.88" stroke="#14B8A6" strokeOpacity="0.55" strokeWidth="1.5" />
          <path
            d="M28 13 L41 18 V27.5 C41 35.6 35.3 41.8 28 44.5 C20.7 41.8 15 35.6 15 27.5 V18 L28 13 Z"
            fill="#0D9488"
            fillOpacity="0.25"
            stroke="#2DD4BF"
            strokeWidth="2"
            strokeLinejoin="round"
          />
          <path d="M22.5 28.5 L26.5 32.5 L34.5 24" fill="none" stroke="#5EEAD4" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        </g>
      </svg>
    </div>
  )
}

const FEATURE_HIGHLIGHTS = [
  { label: 'AI-Powered Investigation', Icon: ShieldCheck },
  { label: 'Fraud Network Analysis', Icon: Network },
  { label: 'Risk Intelligence', Icon: TrendingUp },
  { label: 'Secure & Reliable', Icon: Zap },
] as const

export function AuthBrandPanel({ isDark }: { isDark: boolean }) {
  return (
    <div className="flex flex-col justify-between gap-8 lg:gap-6 h-full">
      {/* Top logo */}
      <div className="flex items-center gap-3.5">
        <ShieldCartLogo size="md" />
        <div>
          <div className={`text-lg sm:text-xl font-bold tracking-tight ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
            RETURN SHIELD <span className="text-[#8B7CF6]">AI</span>
          </div>
          <div className={`text-[12px] tracking-wide ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
            Detect • Investigate • Prevent
          </div>
        </div>
      </div>

      {/* Headline + supporting description + 4 highlights */}
      <div className="flex flex-col gap-5 max-w-xl">
        <h1 className={`text-3xl sm:text-4xl lg:text-[42px] font-bold leading-[1.14] tracking-[-0.02em] ${isDark ? 'text-[#F1F5F9]' : 'text-[#0F172A]'}`}>
          Smarter Fraud Detection.
          <br />
          <span className="text-[#14B8A6]">Safer</span> Returns.
        </h1>

        <p className={`text-sm sm:text-base leading-relaxed max-w-md ${isDark ? 'text-[#94A3B8]' : 'text-[#475569]'}`}>
          An Agentic AI-Powered Platform for E-commerce Return Fraud Investigation and Risk Intelligence.
        </p>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-2">
          {FEATURE_HIGHLIGHTS.map(({ label, Icon }) => (
            <div key={label} className="flex flex-col items-start sm:items-center sm:text-center gap-2">
              <div
                className={`w-10 h-10 rounded-lg border flex items-center justify-center transition-colors ${
                  isDark
                    ? 'bg-[#111C2A]/90 border-[#263448] text-[#2DD4BF]'
                    : 'bg-white border-[#CBD5E1] text-[#0D9488] shadow-xs'
                }`}
              >
                <Icon className="w-5 h-5" />
              </div>
              <span className={`text-[12px] font-medium leading-snug ${isDark ? 'text-[#CBD5E1]' : 'text-[#334155]'}`}>
                {label}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Foreground illustration (desktop & tablet; compact hidden on tiny mobile if needed) */}
      <div className="hidden sm:block pt-1">
        <FraudPackageIllustration isDark={isDark} />
      </div>

      {/* Footer note */}
      <div className={`text-[12px] pt-2 border-t ${isDark ? 'border-[#1E293B]/70 text-[#64748B]' : 'border-[#CBD5E1] text-[#64748B]'}`}>
        RETURN SHIELD AI | E-commerce Fraud Intelligence Platform
      </div>
    </div>
  )
}

interface AuthLayoutProps {
  children: React.ReactNode
  leftContent?: React.ReactNode
  centered?: boolean
  showSplitLayout?: boolean
}

export function AuthLayout({
  children,
  leftContent,
  centered = false,
  showSplitLayout = false,
}: AuthLayoutProps) {
  const { theme: themeMode, isDark, setTheme } = useTheme()
  const setThemeMode = (next: AuthThemeMode) => {
    void setTheme(next)
  }

  return (
    <AuthThemeContext.Provider value={{ themeMode, isDark, setThemeMode }}>
      <div
        data-auth-theme={themeMode}
        className={`relative min-h-screen overflow-x-hidden flex flex-col justify-between font-body ${
          isDark ? 'bg-[#080F19] text-[#F1F5F9]' : 'bg-[#F1F5F9] text-[#0F172A]'
        }`}
      >
        {/* Ambient radial gradients & subtle network constellation backdrop */}
        <div aria-hidden="true" className="pointer-events-none fixed inset-0 overflow-hidden">
          <div
            className="absolute -top-32 -left-24 w-[620px] h-[620px] rounded-full blur-3xl"
            style={{
              background: isDark
                ? 'radial-gradient(circle, rgba(20,184,166,0.16) 0%, rgba(59,130,246,0.08) 45%, transparent 72%)'
                : 'radial-gradient(circle, rgba(20,184,166,0.14) 0%, rgba(59,130,246,0.06) 50%, transparent 72%)',
            }}
          />
          <div
            className="absolute -bottom-36 right-0 w-[640px] h-[640px] rounded-full blur-3xl"
            style={{
              background: isDark
                ? 'radial-gradient(circle, rgba(139,124,246,0.18) 0%, rgba(59,130,246,0.10) 45%, transparent 72%)'
                : 'radial-gradient(circle, rgba(139,124,246,0.12) 0%, rgba(59,130,246,0.05) 50%, transparent 72%)',
            }}
          />
          <svg className="absolute inset-0 w-full h-full opacity-[0.08]" xmlns="http://www.w3.org/2000/svg">
            <defs>
              <pattern id="rs-auth-grid" width="64" height="64" patternUnits="userSpaceOnUse">
                <path d="M 64 0 L 0 0 0 64" fill="none" stroke={isDark ? '#38BDF8' : '#3B82F6'} strokeWidth="0.6" />
              </pattern>
            </defs>
            <rect width="100%" height="100%" fill="url(#rs-auth-grid)" />
          </svg>
        </div>

        {/* Top Bar with Theme Switcher matching reference */}
        <header className="relative z-10 w-full max-w-[1360px] mx-auto px-5 sm:px-10 pt-5 flex items-center justify-end">
          <div
            role="group"
            aria-label="Authentication page theme"
            className={`inline-flex items-center p-1 rounded-full border backdrop-blur-sm ${
              isDark ? 'bg-[#0B1420]/90 border-[#263448]' : 'bg-white/90 border-[#CBD5E1] shadow-xs'
            }`}
          >
            <button
              type="button"
              data-testid="auth-theme-dark"
              onClick={() => setThemeMode('dark')}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[12px] font-medium transition-all ${
                isDark
                  ? 'bg-[#162334] text-[#F1F5F9] border border-[#3B82F6]/50 shadow-xs'
                  : 'text-[#64748B] hover:text-[#0F172A]'
              }`}
            >
              <Moon className="w-3.5 h-3.5 text-[#60A5FA]" />
              <span>Dark</span>
            </button>
            <button
              type="button"
              data-testid="auth-theme-light"
              onClick={() => setThemeMode('light')}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[12px] font-medium transition-all ${
                !isDark
                  ? 'bg-[#F8FAFC] text-[#0F172A] border border-[#CBD5E1] shadow-xs'
                  : 'text-[#94A3B8] hover:text-[#F1F5F9]'
              }`}
            >
              <Sun className="w-3.5 h-3.5 text-[#F59E0B]" />
              <span>Light</span>
            </button>
          </div>
        </header>

        {/* Main Content */}
        <main
          className={`relative z-10 flex-1 w-full max-w-[1360px] mx-auto px-5 sm:px-10 py-6 sm:py-8 flex ${
            showSplitLayout
              ? 'items-center'
              : centered
                ? 'flex-col items-center justify-center'
                : 'items-center justify-center'
          }`}
        >
          {showSplitLayout ? (
            <div className="w-full grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-center">
              {/* Left 55% approx -> 7 of 12 cols on desktop */}
              <div className="lg:col-span-7">{leftContent || <AuthBrandPanel isDark={isDark} />}</div>
              {/* Right 45% approx -> 5 of 12 cols on desktop */}
              <div className="lg:col-span-5 flex justify-center lg:justify-end">{children}</div>
            </div>
          ) : (
            <div className="w-full max-w-md flex flex-col items-center gap-6">{children}</div>
          )}
        </main>
      </div>
    </AuthThemeContext.Provider>
  )
}

const AuthThemeContext = React.createContext<{
  themeMode: AuthThemeMode
  isDark: boolean
  setThemeMode: (m: AuthThemeMode) => void
} | null>(null)

export function useAuthTheme() {
  const authCtx = React.useContext(AuthThemeContext)
  const globalCtx = useOptionalTheme()
  if (authCtx) return authCtx
  if (globalCtx) {
    return {
      themeMode: globalCtx.theme,
      isDark: globalCtx.isDark,
      setThemeMode: (m: AuthThemeMode) => {
        void globalCtx.setTheme(m)
      },
    }
  }
  return {
    themeMode: 'dark' as AuthThemeMode,
    isDark: true,
    setThemeMode: () => {},
  }
}
