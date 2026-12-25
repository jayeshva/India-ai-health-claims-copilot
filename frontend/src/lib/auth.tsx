import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { AUTH_EXPIRED, PASSWORD_REQUIRED, api } from './api'

export type Role = 'admin' | 'officer'
export interface User {
  id: string; email: string; name: string; role: Role; status: string; must_change_password: boolean
  last_login_at?: string | null; created_at?: string | null; created_by?: string | null
  switched_by?: string | null          // set when an administrator has switched into this officer's account
}

interface AuthState {
  user: User | null
  ready: boolean
  expired: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  setUser: (u: User) => void
  switchTo: (userId: string) => Promise<void>
  switchBack: () => Promise<void>
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)
  const [expired, setExpired] = useState(false)

  useEffect(() => {
    api<{ user: User }>('/api/auth/me').then(r => setUser(r.user)).catch(() => setUser(null)).finally(() => setReady(true))
  }, [])
  useEffect(() => {
    const on = () => { setUser(u => { if (u) setExpired(true); return null }) }
    // the server asks for a new password (e.g. the default one was flagged after a restart): show that screen
    const pw = () => setUser(u => u && !u.must_change_password ? { ...u, must_change_password: true } : u)
    window.addEventListener(AUTH_EXPIRED, on)
    window.addEventListener(PASSWORD_REQUIRED, pw)
    return () => { window.removeEventListener(AUTH_EXPIRED, on); window.removeEventListener(PASSWORD_REQUIRED, pw) }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const r = await api<{ user: User }>('/api/auth/login', { method: 'POST', json: { email, password } })
    setExpired(false)
    setUser(r.user)
  }, [])
  const logout = useCallback(async () => {
    try { await api('/api/auth/logout', { method: 'POST' }) } finally { setUser(null); setExpired(false) }
  }, [])

  // Switching swaps the whole session, so start the app fresh on the home page: no screen keeps the other person's data.
  const switchTo = useCallback(async (userId: string) => {
    await api(`/api/users/${userId}/switch`, { method: 'POST' })
    window.location.assign('/')
  }, [])
  const switchBack = useCallback(async () => {
    try { await api('/api/auth/switch-back', { method: 'POST' }) } finally { window.location.assign('/settings/users') }
  }, [])

  return <Ctx.Provider value={{ user, ready, expired, login, logout, setUser, switchTo, switchBack }}>{children}</Ctx.Provider>
}

export function useAuth(): AuthState {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAuth outside AuthProvider')
  return c
}

export const isAdmin = (u: User | null) => u?.role === 'admin'

export function initials(name: string) {
  const p = name.trim().split(/\s+/)
  return ((p[0]?.[0] || '') + (p.length > 1 ? p[p.length - 1][0] : (p[0]?.[1] || ''))).toUpperCase()
}
