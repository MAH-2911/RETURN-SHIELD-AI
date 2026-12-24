import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { apiFetch, getStoredToken, setStoredToken } from '@/api/client'
import type { TokenResponse, UserPublic } from '@/types/api'

interface AuthContextValue {
  user: UserPublic | null
  isLoading: boolean
  login: (email: string, password: string, rememberMe?: boolean) => Promise<UserPublic>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserPublic | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    const token = getStoredToken()
    if (!token) {
      setIsLoading(false)
      return
    }
    apiFetch<UserPublic>('/auth/me')
      .then((u) => setUser(u))
      .catch(() => {
        setStoredToken(null)
        setUser(null)
      })
      .finally(() => setIsLoading(false))
  }, [])

  useEffect(() => {
    const onRevoked = () => {
      setStoredToken(null)
      setUser(null)
    }
    window.addEventListener('rs:auth-revoked', onRevoked)
    return () => window.removeEventListener('rs:auth-revoked', onRevoked)
  }, [])

  const login = useCallback(async (email: string, password: string, rememberMe = true) => {
    const res = await apiFetch<TokenResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
    setStoredToken(res.access_token, rememberMe)
    setUser(res.user)
    return res.user
  }, [])

  const logout = useCallback(async () => {
    try {
      await apiFetch('/auth/logout', { method: 'POST' })
    } catch {
      // ignore logout error if token expired
    }
    setStoredToken(null)
    setUser(null)
  }, [])

  return (
    <AuthContext.Provider value={{ user, isLoading, login, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
