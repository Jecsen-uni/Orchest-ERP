import type { TokenResponse, User } from '@/types/erp'

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1'
const ACCESS_KEY = 'erp_access_token'
const REFRESH_KEY = 'erp_refresh_token'

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

function readTokens() {
  return {
    access: localStorage.getItem(ACCESS_KEY),
    refresh: localStorage.getItem(REFRESH_KEY),
  }
}

let tokens = readTokens()
let generation = 0
let refreshing: { generation: number; promise: Promise<void> } | undefined
const sessionListeners = new Set<() => void>()

export function hasStoredSession(): boolean {
  return Boolean(tokens.access || tokens.refresh)
}

function storeTokens(response: TokenResponse, replace = false) {
  const stored = readTokens()
  if (replace || (stored.access === tokens.access && stored.refresh === tokens.refresh)) {
    localStorage.setItem(ACCESS_KEY, response.access_token)
    localStorage.setItem(REFRESH_KEY, response.refresh_token)
  }
  tokens = { access: response.access_token, refresh: response.refresh_token }
}

export function setStoredTokens(response: TokenResponse): void {
  generation++
  storeTokens(response, true)
}

export function clearStoredTokens(): void {
  generation++
  const stored = readTokens()
  if (stored.access === tokens.access && stored.refresh === tokens.refresh) {
    localStorage.removeItem(ACCESS_KEY)
    localStorage.removeItem(REFRESH_KEY)
  }
  tokens = { access: null, refresh: null }
}

export function onSessionExpired(listener: () => void): () => void {
  sessionListeners.add(listener)
  return () => { sessionListeners.delete(listener) }
}

function requireCurrentSession(requestGeneration: number) {
  if (generation !== requestGeneration) {
    throw new DOMException('The active session changed.', 'AbortError')
  }
}

function signInRequired(): ApiError {
  return new ApiError(401, 'The request was interrupted by an expired session. Try again.')
}

function lockSession() {
  clearStoredTokens()
  for (const listener of sessionListeners) listener()
}

window.addEventListener('storage', (event) => {
  if (event.storageArea === localStorage && event.key === ACCESS_KEY && event.newValue === null
    && event.oldValue && event.oldValue === tokens.access) lockSession()
})

function expireSession(requestGeneration: number): never {
  requireCurrentSession(requestGeneration)
  lockSession()
  throw signInRequired()
}

async function send(path: string, init: RequestInit) {
  const headers = new Headers(init.headers)
  if (!headers.has('Content-Type') && init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  try {
    return await fetch(API_BASE + path, { ...init, headers })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new ApiError(0, 'Could not reach the server. Try again.')
  }
}

async function checked(response: Response): Promise<Response> {
  if (response.ok) return response
  let message = response.status >= 500
    ? 'The server could not complete the request. Try again.'
    : 'Request failed (' + response.status + ')'
  try {
    const body = await response.json() as { detail?: string | Array<{ msg: string }> }
    if (typeof body.detail === 'string') {
      message = body.detail
    } else if (Array.isArray(body.detail) && body.detail.length > 0) {
      message = body.detail.map((error) => error.msg).join(', ')
    }
  } catch {
    // A gateway can return an empty body or an HTML error page.
  }
  throw new ApiError(response.status, message)
}

async function renew(requestGeneration: number): Promise<void> {
  if (!tokens.refresh) return expireSession(requestGeneration)
  const response = await send('/auth/refresh', {
    method: 'POST',
    body: JSON.stringify({ refresh_token: tokens.refresh }),
  })
  requireCurrentSession(requestGeneration)
  if (response.status === 401 || response.status === 403) return expireSession(requestGeneration)
  const refreshed = await (await checked(response)).json() as TokenResponse
  requireCurrentSession(requestGeneration)
  storeTokens(refreshed)
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const requestGeneration = generation
  if (!hasStoredSession()) throw signInRequired()
  const headers = new Headers(init.headers)
  const usedTokens = tokens
  if (usedTokens.access) headers.set('Authorization', 'Bearer ' + usedTokens.access)
  let response = await send(path, { ...init, headers })
  requireCurrentSession(requestGeneration)

  if (response.status === 401) {
    if (tokens === usedTokens) {
      if (refreshing?.generation !== requestGeneration) {
        const promise = renew(requestGeneration).finally(() => {
          if (refreshing?.generation === requestGeneration) refreshing = undefined
        })
        refreshing = { generation: requestGeneration, promise }
      }
      await refreshing.promise
    }
    init.signal?.throwIfAborted()
    requireCurrentSession(requestGeneration)
    const renewedTokens = tokens
    if (!renewedTokens.access) throw signInRequired()
    headers.set('Authorization', 'Bearer ' + renewedTokens.access)
    response = await send(path, { ...init, headers })
    requireCurrentSession(requestGeneration)
    if (response.status === 401 && renewedTokens === tokens) expireSession(requestGeneration)
  }

  return checked(response)
}

export async function authenticate(email: string, password: string) {
  const response = await checked(await send('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  }))
  const newTokens = await response.json() as TokenResponse
  const profile = await checked(await send('/auth/me', {
    headers: { Authorization: 'Bearer ' + newTokens.access_token },
  }))
  return { tokens: newTokens, user: await profile.json() as User }
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const requestGeneration = generation
  const response = await request(path, init)
  const data = response.status === 204 ? undefined : await response.json()
  requireCurrentSession(requestGeneration)
  return data as T
}

export async function apiDownload(path: string, filename: string): Promise<void> {
  const requestGeneration = generation
  const res = await request(path)
  const blob = await res.blob()
  requireCurrentSession(requestGeneration)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
