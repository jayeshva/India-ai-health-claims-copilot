/** Fired when the server says the session is gone (signed out elsewhere, expired, blocked): the app shows sign-in. */
export const AUTH_EXPIRED = 'auth:expired'
/** Fired when the server needs the password replaced first (a temporary or the default password). */
export const PASSWORD_REQUIRED = 'auth:password-required'

export async function api<T = any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as any) }
  let body = init.body
  if (init.json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(init.json)
  }
  // the session is an httpOnly cookie: same-origin requests carry it, scripts can never read it
  const r = await fetch(path, { credentials: 'same-origin', ...init, headers, body })
  if (!r.ok) {
    let msg = `${r.status}`
    let code = ''
    try { const j = await r.json(); msg = j.detail || JSON.stringify(j); code = j.code || '' } catch { /* empty */ }
    if (r.status === 403 && code === 'password_change_required') window.dispatchEvent(new Event(PASSWORD_REQUIRED))
    if (r.status === 401 && !path.startsWith('/api/auth/')) window.dispatchEvent(new Event(AUTH_EXPIRED))
    const err: any = new Error(msg)
    err.status = r.status
    throw err
  }
  return r.json()
}

export { useApi } from '../hooks/useApi'
export * from '../types/api'
