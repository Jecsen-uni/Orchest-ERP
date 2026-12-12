import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  ApiError, apiFetch, authenticate, clearStoredTokens, hasStoredSession, onSessionExpired, setStoredTokens,
} from '@/lib/api'
import type { User, UserRole } from '@/types/erp'
import { COMPANY_DEPLOYMENT } from '@/lib/deployment'

interface AuthContextValue {
  user: User | null
  loading: boolean
  profileError: boolean
  needsSignIn: boolean
  retryProfile: () => void
  login: (email: string, password: string) => Promise<void>
  resumeSession: (password: string) => Promise<void>
  logout: () => void
  hasRole: (...roles: UserRole[]) => boolean
  canSeeFinancials: boolean
  canReadStockAudit: boolean
  canReadGlobalAudit: boolean
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [profileError, setProfileError] = useState(false)
  const [needsSignIn, setNeedsSignIn] = useState(false)

  const loadProfile = useCallback(async (signal?: AbortSignal) => {
    if (!hasStoredSession()) {
      setLoading(false)
      return
    }
    setLoading(true)
    setProfileError(false)
    try {
      setUser(await apiFetch<User>('/auth/me', { signal }))
    } catch (error) {
      if (!signal?.aborted && !(error instanceof DOMException && error.name === 'AbortError')) {
        if (error instanceof ApiError && error.status === 401) setNeedsSignIn(true)
        else setProfileError(true)
      }
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const unsubscribe = onSessionExpired(() => setNeedsSignIn(true))
    void loadProfile(controller.signal)
    return () => {
      unsubscribe()
      controller.abort()
    }
  }, [loadProfile])

  const login = useCallback(async (email: string, password: string) => {
    const session = await authenticate(email, password)
    queryClient.clear()
    setStoredTokens(session.tokens)
    setUser(session.user)
    setProfileError(false)
    setNeedsSignIn(false)
  }, [queryClient])

  const resumeSession = useCallback(async (password: string) => {
    if (!user) return
    const session = await authenticate(user.email, password)
    if (session.user.id !== user.id) throw new ApiError(401, 'Sign in with the account that opened this workspace.')
    if (session.user.role !== user.role) queryClient.clear()
    setStoredTokens(session.tokens)
    setUser(session.user)
    setNeedsSignIn(false)
    void queryClient.invalidateQueries()
  }, [queryClient, user])

  const logout = useCallback(() => {
    clearStoredTokens()
    queryClient.clear()
    setUser(null)
    setProfileError(false)
    setNeedsSignIn(false)
  }, [queryClient])

  const hasRole = useCallback(
    (...roles: UserRole[]) => Boolean(user && roles.includes(user.role)),
    [user],
  )

  return (
    <AuthContext.Provider value={{
      user, loading, profileError, needsSignIn, retryProfile: () => { void loadProfile() },
      login, resumeSession, logout, hasRole,
      canSeeFinancials: !COMPANY_DEPLOYMENT || hasRole('admin', 'procurement'),
      canReadStockAudit: !COMPANY_DEPLOYMENT || hasRole('admin', 'procurement', 'warehouse'),
      canReadGlobalAudit: !COMPANY_DEPLOYMENT || hasRole('admin'),
    }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
