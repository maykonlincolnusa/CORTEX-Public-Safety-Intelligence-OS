export type ObjectType = 'VEHICLE' | 'PERSON' | 'BICYCLE' | string

export interface Track {
  track_id: string
  object_type: ObjectType
  first_seen: string
  last_seen: string
  longitude: number
  latitude: number
  velocity_mps: number
  direction_degrees: number
  observations: number
  source_sensors: string[]
  confidence: number
}

export interface Sensor {
  sensor_id: string
  sensor_type: string
  name: string
  status: string
  longitude: number
  latitude: number
}

export interface OperationalEvent {
  event_id: string
  event_type: string
  source: string
  event_time: string
  correlation_id: string
  trace_id: string
  payload: Record<string, unknown>
}

export interface OperationalState {
  active_tracks: Track[]
  active_incidents: unknown[]
  simulation: { enabled: boolean }
  system_health: Record<string, string>
}

export interface LiveMessage {
  type: string
  data: Track | { enabled: boolean } | Record<string, unknown>
}

export interface AnalyticsTrendPoint {
  hour: string
  events: number
}

export interface AnalyticsTypeBreakdown {
  event_type: string
  events: number
}

export interface AnalyticsOverview {
  available: boolean
  generated_at: string
  events_24h: number
  detections_24h: number
  incidents_24h: number
  trend: AnalyticsTrendPoint[]
  by_type: AnalyticsTypeBreakdown[]
}
