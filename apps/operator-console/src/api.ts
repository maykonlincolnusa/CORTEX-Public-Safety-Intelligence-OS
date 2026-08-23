import type { AnalyticsOverview, OperationalEvent, OperationalState, Sensor, Track } from './types'

const defaultApiUrl = import.meta.env.DEV ? 'http://localhost:8000/api/v1' : '/api/v1'
const apiUrl = (import.meta.env.VITE_API_URL?.trim() || defaultApiUrl).replace(/\/+$/, '')
const configuredAuthMode = import.meta.env.VITE_AUTH_REQUIRED?.trim().toLowerCase()
const authRequired = configuredAuthMode === undefined ? !import.meta.env.DEV : configuredAuthMode === 'true'
const sessionStorageKey = 'cortex.operator.session'
const tokenRefreshLeewayMs = 30_000

interface TokenResponse {
  access_token: string
  refresh_token: string
  expires_in: number
}

export interface OperatorSession {
  accessToken: string
  refreshToken: string
  expiresAt: number
}

export class CortexApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
    this.name = 'CortexApiError'
  }
}

function storage(): Storage | undefined {
  if (typeof window === 'undefined') return undefined
  try {
    return window.sessionStorage
  } catch {
    return undefined
  }
}

function readSession(): OperatorSession | undefined {
  const serialized = storage()?.getItem(sessionStorageKey)
  if (!serialized) return undefined

  try {
    const candidate = JSON.parse(serialized) as Partial<OperatorSession>
    if (
      typeof candidate.accessToken !== 'string' || !candidate.accessToken ||
      typeof candidate.refreshToken !== 'string' || !candidate.refreshToken ||
      typeof candidate.expiresAt !== 'number' || !Number.isFinite(candidate.expiresAt)
    ) {
      storage()?.removeItem(sessionStorageKey)
      return undefined
    }
    return candidate as OperatorSession
  } catch {
    storage()?.removeItem(sessionStorageKey)
    return undefined
  }
}

let activeSession = readSession()
let refreshInFlight: Promise<OperatorSession> | undefined

function persistSession(session: OperatorSession | undefined): void {
  activeSession = session
  const sessionStore = storage()
  if (!sessionStore) return
  if (session) sessionStore.setItem(sessionStorageKey, JSON.stringify(session))
  else sessionStore.removeItem(sessionStorageKey)
}

function saveTokenResponse(response: TokenResponse): OperatorSession {
  const session: OperatorSession = {
    accessToken: response.access_token,
    refreshToken: response.refresh_token,
    expiresAt: Date.now() + Math.max(1, response.expires_in) * 1_000,
  }
  persistSession(session)
  return session
}

function requestHeaders(headers: HeadersInit | undefined, body: BodyInit | null | undefined, accessToken?: string): Headers {
  const nextHeaders = new Headers(headers)
  if (body !== undefined && body !== null && !nextHeaders.has('Content-Type')) nextHeaders.set('Content-Type', 'application/json')
  if (accessToken) nextHeaders.set('Authorization', `Bearer ${accessToken}`)
  return nextHeaders
}

async function send(path: string, options: RequestInit = {}, accessToken?: string): Promise<Response> {
  return fetch(`${apiUrl}${path}`, {
    ...options,
    headers: requestHeaders(options.headers, options.body, accessToken),
  })
}

async function errorFor(response: Response): Promise<CortexApiError> {
  let message = `CORTEX API returned ${response.status}`
  try {
    const payload = await response.json() as { detail?: unknown }
    if (typeof payload.detail === 'string' && payload.detail) message = payload.detail
  } catch {
    // The gateway may return a non-JSON error before it is ready.
  }
  return new CortexApiError(response.status, message)
}

async function refreshAccessToken(): Promise<OperatorSession> {
  const currentSession = activeSession
  if (!currentSession) throw new CortexApiError(401, 'Operator session required')

  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      const response = await send('/auth/refresh', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: currentSession.refreshToken }),
      })
      if (!response.ok) {
        persistSession(undefined)
        throw await errorFor(response)
      }
      return saveTokenResponse(await response.json() as TokenResponse)
    })().finally(() => {
      refreshInFlight = undefined
    })
  }

  return refreshInFlight
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response = await send(path, options, activeSession?.accessToken)
  if (response.status === 401 && activeSession?.refreshToken) {
    try {
      const session = await refreshAccessToken()
      response = await send(path, options, session.accessToken)
    } catch {
      persistSession(undefined)
    }
  }
  if (!response.ok) throw await errorFor(response)
  return response.json() as Promise<T>
}

function websocketUrl(): string {
  const origin = typeof window === 'undefined' ? 'http://localhost' : window.location.origin
  const endpoint = new URL(apiUrl, origin)
  endpoint.protocol = endpoint.protocol === 'https:' ? 'wss:' : 'ws:'
  endpoint.pathname = `${endpoint.pathname.replace(/\/+$/, '')}/ws/operational`
  endpoint.search = ''
  if (activeSession?.accessToken) endpoint.searchParams.set('access_token', activeSession.accessToken)
  return endpoint.toString()
}

export const cortexApi = {
  authRequired,
  currentSession: (): OperatorSession | undefined => activeSession,
  login: async (username: string, password: string): Promise<OperatorSession> => {
    const response = await send('/auth/token', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
    if (!response.ok) throw await errorFor(response)
    return saveTokenResponse(await response.json() as TokenResponse)
  },
  logout: (): void => persistSession(undefined),
  ensureAccessToken: async (): Promise<string | undefined> => {
    if (!activeSession) return undefined
    if (activeSession.expiresAt - Date.now() > tokenRefreshLeewayMs) return activeSession.accessToken
    return (await refreshAccessToken()).accessToken
  },
  operationalState: () => request<OperationalState>('/operational-state'),
  tracks: () => request<Track[]>('/tracks?limit=100'),
  sensors: () => request<Sensor[]>('/sensors'),
  events: () => request<OperationalEvent[]>('/events?limit=30'),
  analyticsOverview: () => request<AnalyticsOverview>('/analytics/overview'),
  setSimulation: (enabled: boolean) => request<{ enabled: boolean }>(`/simulation/${enabled ? 'start' : 'stop'}`, { method: 'POST' }),
  websocketUrl,
}
