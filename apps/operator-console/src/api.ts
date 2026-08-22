import type { AnalyticsOverview, OperationalEvent, OperationalState, Sensor, Track } from './types'

const apiUrl = import.meta.env.VITE_API_URL ?? 'http://localhost:8000/api/v1'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${apiUrl}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options?.headers },
  })
  if (!response.ok) {
    throw new Error(`CORTEX API returned ${response.status}`)
  }
  return response.json() as Promise<T>
}

export const cortexApi = {
  operationalState: () => request<OperationalState>('/operational-state'),
  tracks: () => request<Track[]>('/tracks?limit=100'),
  sensors: () => request<Sensor[]>('/sensors'),
  events: () => request<OperationalEvent[]>('/events?limit=30'),
  analyticsOverview: () => request<AnalyticsOverview>('/analytics/overview'),
  setSimulation: (enabled: boolean) => request<{ enabled: boolean }>(`/simulation/${enabled ? 'start' : 'stop'}`, { method: 'POST' }),
  websocketUrl: () => `${apiUrl.replace(/^http/, 'ws')}/ws/operational`,
}
