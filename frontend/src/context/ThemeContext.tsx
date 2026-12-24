import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { apiFetch } from '@/api/client'
import { useAuth } from '@/context/AuthContext'
import type { ThemeMode, UserPreferences } from '@/types/api'

const USER_THEME_PREFIX = 'rs_theme_user_'
const PRELOGIN_THEME_PREFIX = 'rs_theme_prelogin_'
const LEGACY_SHARED_KEYS = ['rs_auth_theme', 'theme']
const THEME_BROADCAST_CHANNEL = 'rs-theme-sync'

interface ThemeContextValue {
  theme: ThemeMode
  isDark: boolean
  isSaving: boolean
  themeFeedback: string | null
  themeError: string | null
  setTheme: (next: ThemeMode) => Promise<void>
  toggleTheme: () => Promise<void>
  setPreloginEmail: (email: string) => void
  clearFeedback: () => void
}

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined)

function isValidTheme(value: unknown): value is ThemeMode {
  return value === 'dark' || value === 'light'
}

function normalizeEmail(email: string): string {
  return email.trim().toLowerCase()
}

function readScopedTheme(key: string): ThemeMode | null {
  try {
    if (typeof window === 'undefined') return null
    const raw = window.localStorage.getItem(key)
    return isValidTheme(raw) ? raw : null
  } catch {
    return null
  }
}

function writeScopedTheme(key: string, theme: ThemeMode): void {
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(key, theme)
    }
  } catch {
    // Ignore storage quota errors
  }
}

function removeScopedKey(key: string): void {
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(key)
    }
  } catch {
    // Ignore storage errors
  }
}

function applyDocumentTheme(theme: ThemeMode): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.setAttribute('data-theme', theme)
  root.classList.toggle('dark', theme === 'dark')
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, isLoading: isAuthLoading } = useAuth()
  const [theme, setThemeState] = useState<ThemeMode>('dark')
  const [preloginEmail, setPreloginEmailState] = useState<string>('')
  const [isSaving, setIsSaving] = useState(false)
  const [themeFeedback, setThemeFeedback] = useState<string | null>(null)
  const [themeError, setThemeError] = useState<string | null>(null)

  const prevUserCodeRef = useRef<string | null>(null)
  const syncedUserCodeRef = useRef<string | null>(null)
  const ephemeralPreloginThemeRef = useRef<ThemeMode | null>(null)
  const feedbackTimerRef = useRef<number | null>(null)

  const scheduleFeedbackClear = useCallback(() => {
    if (typeof window === 'undefined') return
    if (feedbackTimerRef.current) {
      window.clearTimeout(feedbackTimerRef.current)
    }
    feedbackTimerRef.current = window.setTimeout(() => {
      setThemeFeedback(null)
      setThemeError(null)
    }, 2400)
  }, [])

  const clearFeedback = useCallback(() => {
    setThemeFeedback(null)
    setThemeError(null)
  }, [])

  // Clean up any legacy unkeyed shared keys once on mount so themes never leak across employees.
  useEffect(() => {
    for (const legacyKey of LEGACY_SHARED_KEYS) {
      removeScopedKey(legacyKey)
    }
    applyDocumentTheme('dark')
    return () => {
      if (feedbackTimerRef.current && typeof window !== 'undefined') {
        window.clearTimeout(feedbackTimerRef.current)
      }
    }
  }, [])

  // Keep <html data-theme> strictly synchronized with resolved state.
  useEffect(() => {
    applyDocumentTheme(theme)
  }, [theme])

  // Synchronize theme cleanly whenever authenticated employee identity changes (login, refresh, logout).
  useEffect(() => {
    const activeUserCode = user?.user_code ?? null
    const previousUserCode = prevUserCodeRef.current
    prevUserCodeRef.current = activeUserCode

    // User logged out or session revoked: immediately reset to default dark without deleting per-user records.
    if (!activeUserCode) {
      syncedUserCodeRef.current = null
      if (previousUserCode) {
        ephemeralPreloginThemeRef.current = null
        setPreloginEmailState('')
        setThemeState('dark')
        applyDocumentTheme('dark')
        setThemeFeedback(null)
        setThemeError(null)
      } else if (!isAuthLoading) {
        const normalized = normalizeEmail(preloginEmail)
        const scopedPrelogin = normalized
          ? readScopedTheme(`${PRELOGIN_THEME_PREFIX}${normalized}`)
          : ephemeralPreloginThemeRef.current
        const resolvedPrelogin = scopedPrelogin ?? 'dark'
        setThemeState(resolvedPrelogin)
        applyDocumentTheme(resolvedPrelogin)
      }
      return
    }

    // Authenticated employee present: apply their isolated user preference immediately.
    const userStorageKey = `${USER_THEME_PREFIX}${activeUserCode}`
    const normalizedEmail = user?.email ? normalizeEmail(user.email) : ''
    const preloginKey = normalizedEmail ? `${PRELOGIN_THEME_PREFIX}${normalizedEmail}` : ''
    const pendingPreloginChoice = preloginKey ? readScopedTheme(preloginKey) : null

    const tokenUserPref = user?.preferences?.theme
    const isServerDefault = user?.preferences?.is_default !== false
    const cachedUserTheme = readScopedTheme(userStorageKey)

    let immediateTheme: ThemeMode = 'dark'
    if (isValidTheme(tokenUserPref) && !isServerDefault) {
      immediateTheme = tokenUserPref
    } else if (pendingPreloginChoice) {
      immediateTheme = pendingPreloginChoice
    } else if (cachedUserTheme) {
      immediateTheme = cachedUserTheme
    } else if (isValidTheme(tokenUserPref)) {
      immediateTheme = tokenUserPref
    }

    setThemeState(immediateTheme)
    applyDocumentTheme(immediateTheme)
    writeScopedTheme(userStorageKey, immediateTheme)

    if (syncedUserCodeRef.current === activeUserCode) {
      return
    }
    syncedUserCodeRef.current = activeUserCode

    let cancelled = false
    const syncFromBackend = async () => {
      try {
        const serverPref = await apiFetch<UserPreferences>('/users/me/preferences')
        if (cancelled) return

        // Authoritative explicit DB preference wins over prelogin draft.
        if (serverPref && serverPref.is_default === false && isValidTheme(serverPref.theme)) {
          setThemeState(serverPref.theme)
          applyDocumentTheme(serverPref.theme)
          writeScopedTheme(userStorageKey, serverPref.theme)
          if (preloginKey) removeScopedKey(preloginKey)
          return
        }

        // First-time user who selected a theme on login screen with their email: persist it once to MongoDB.
        if (pendingPreloginChoice) {
          await apiFetch<{ theme: ThemeMode }>('/users/me/preferences', {
            method: 'PATCH',
            body: JSON.stringify({ theme: pendingPreloginChoice }),
          })
          if (cancelled) return
          setThemeState(pendingPreloginChoice)
          applyDocumentTheme(pendingPreloginChoice)
          writeScopedTheme(userStorageKey, pendingPreloginChoice)
          if (preloginKey) removeScopedKey(preloginKey)
          return
        }

        const fallbackServer = isValidTheme(serverPref?.theme) ? serverPref.theme : 'dark'
        setThemeState(fallbackServer)
        applyDocumentTheme(fallbackServer)
        writeScopedTheme(userStorageKey, fallbackServer)
      } catch {
        // Keep immediate resolved theme if background sync fails
      }
    }

    void syncFromBackend()

    return () => {
      cancelled = true
    }
  }, [user, isAuthLoading, preloginEmail])

  // Cross-tab synchronization restricted strictly to the SAME authenticated user_code.
  useEffect(() => {
    if (!user?.user_code || typeof window === 'undefined') return
    const activeUserCode = user.user_code
    const userStorageKey = `${USER_THEME_PREFIX}${activeUserCode}`

    const onStorage = (event: StorageEvent) => {
      if (event.key === userStorageKey && isValidTheme(event.newValue)) {
        setThemeState(event.newValue)
        applyDocumentTheme(event.newValue)
      }
    }

    window.addEventListener('storage', onStorage)

    let channel: BroadcastChannel | null = null
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel(THEME_BROADCAST_CHANNEL)
      channel.onmessage = (event: MessageEvent<{ userCode?: string; theme?: ThemeMode }>) => {
        if (event.data?.userCode === activeUserCode && isValidTheme(event.data?.theme)) {
          setThemeState(event.data.theme)
          applyDocumentTheme(event.data.theme)
        }
      }
    }

    return () => {
      window.removeEventListener('storage', onStorage)
      channel?.close()
    }
  }, [user?.user_code])

  const setPreloginEmail = useCallback(
    (email: string) => {
      if (user) return
      const normalized = normalizeEmail(email)
      setPreloginEmailState(normalized)
      if (!normalized) {
        const nextTheme = ephemeralPreloginThemeRef.current ?? 'dark'
        setThemeState(nextTheme)
        applyDocumentTheme(nextTheme)
        return
      }
      const savedForEmail = readScopedTheme(`${PRELOGIN_THEME_PREFIX}${normalized}`)
      if (savedForEmail) {
        setThemeState(savedForEmail)
        applyDocumentTheme(savedForEmail)
      } else {
        const fallback = ephemeralPreloginThemeRef.current ?? 'dark'
        setThemeState(fallback)
        applyDocumentTheme(fallback)
      }
    },
    [user]
  )

  const setTheme = useCallback(
    async (next: ThemeMode) => {
      if (!isValidTheme(next)) return

      // Pre-login mode: scope strictly by email if typed, or keep temporary in memory. Never share across users.
      if (!user) {
        const normalized = normalizeEmail(preloginEmail)
        if (normalized) {
          writeScopedTheme(`${PRELOGIN_THEME_PREFIX}${normalized}`, next)
        } else {
          ephemeralPreloginThemeRef.current = next
        }
        setThemeState(next)
        applyDocumentTheme(next)
        return
      }

      const previousTheme = theme
      const userStorageKey = `${USER_THEME_PREFIX}${user.user_code}`
      setThemeError(null)
      setThemeState(next)
      applyDocumentTheme(next)
      writeScopedTheme(userStorageKey, next)
      setIsSaving(true)

      try {
        const saved = await apiFetch<{ theme: ThemeMode }>('/users/me/preferences', {
          method: 'PATCH',
          body: JSON.stringify({ theme: next }),
        })
        const authoritativeTheme = isValidTheme(saved?.theme) ? saved.theme : next
        setThemeState(authoritativeTheme)
        applyDocumentTheme(authoritativeTheme)
        writeScopedTheme(userStorageKey, authoritativeTheme)

        if (typeof BroadcastChannel !== 'undefined') {
          const ch = new BroadcastChannel(THEME_BROADCAST_CHANNEL)
          ch.postMessage({ userCode: user.user_code, theme: authoritativeTheme })
          ch.close()
        }

        setThemeFeedback(
          authoritativeTheme === 'dark' ? 'Dark Theme saved' : 'Light Theme saved'
        )
        scheduleFeedbackClear()
      } catch (err) {
        setThemeState(previousTheme)
        applyDocumentTheme(previousTheme)
        writeScopedTheme(userStorageKey, previousTheme)
        setThemeError(
          err instanceof Error ? err.message : 'Unable to save theme preference'
        )
        scheduleFeedbackClear()
      } finally {
        setIsSaving(false)
      }
    },
    [user, preloginEmail, theme, scheduleFeedbackClear]
  )

  const toggleTheme = useCallback(async () => {
    await setTheme(theme === 'dark' ? 'light' : 'dark')
  }, [setTheme, theme])

  return (
    <ThemeContext.Provider
      value={{
        theme,
        isDark: theme === 'dark',
        isSaving,
        themeFeedback,
        themeError,
        setTheme,
        toggleTheme,
        setPreloginEmail,
        clearFeedback,
      }}
    >
      {children}
    </ThemeContext.Provider>
  )
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error('useTheme must be used within ThemeProvider')
  }
  return ctx
}

export function useOptionalTheme(): ThemeContextValue | undefined {
  return useContext(ThemeContext)
}
