import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  BellRing,
  CircleDot,
  Crosshair,
  Eye,
  Layers3,
  Map as MapIcon,
  MoreHorizontal,
  Pause,
  Play,
  RadioTower,
  ScanLine,
  Search,
  Settings2,
  ShieldCheck,
  Target,
  Waves,
} from 'lucide-react'
import { cortexApi } from './api'
import { AnalyticsPanel } from './AnalyticsPanel'
import { MapView } from './MapView'
import type { LiveMessage, OperationalEvent, OperationalState, Sensor, Track } from './types'

const fallbackState: OperationalState = {
  active_tracks: [],
  active_incidents: [],
  simulation: { enabled: false },
  system_health: {},
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(new Date(value))
}

function relativeTime(value: string): string {
  const seconds = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 1000))
  return seconds < 8 ? 'agora' : `${seconds}s`
}

function objectIcon(type: string): string {
  if (type === 'VEHICLE') return 'V'
  if (type === 'PERSON') return 'P'
  return 'B'
}

export function App() {
  const [state, setState] = useState<OperationalState>(fallbackState)
  const [sensors, setSensors] = useState<Sensor[]>([])
  const [events, setEvents] = useState<OperationalEvent[]>([])
  const [selectedTrackId, setSelectedTrackId] = useState<string>()
  const [connection, setConnection] = useState<'connecting' | 'live' | 'offline'>('connecting')
  const [lastUpdated, setLastUpdated] = useState(new Date())
  const [error, setError] = useState<string>()
  const retryTimerRef = useRef<number | undefined>(undefined)

  const refreshSnapshot = useCallback(async () => {
    const [nextState, nextSensors, nextEvents] = await Promise.all([
      cortexApi.operationalState(),
      cortexApi.sensors(),
      cortexApi.events(),
    ])
    setState(nextState)
    setSensors(nextSensors)
    setEvents(nextEvents)
    setLastUpdated(new Date())
    setError(undefined)
  }, [])

  useEffect(() => {
    void refreshSnapshot().catch(() => {
      setConnection('offline')
      setError('O gateway operacional está indisponível.')
    })
  }, [refreshSnapshot])

  useEffect(() => {
    let socket: WebSocket | undefined
    let disposed = false

    const connect = () => {
      if (disposed) return
      setConnection('connecting')
      socket = new WebSocket(cortexApi.websocketUrl())
      socket.onopen = () => setConnection('live')
      socket.onmessage = (message) => {
        const live = JSON.parse(message.data) as LiveMessage
        if (live.type === 'tracking.created' || live.type === 'tracking.updated') {
          const updated = live.data as Track
          setState((current) => ({
            ...current,
            active_tracks: [updated, ...current.active_tracks.filter((track) => track.track_id !== updated.track_id)],
          }))
          setLastUpdated(new Date())
        }
        if (live.type === 'simulation.status') {
          const simulation = live.data as { enabled: boolean }
          setState((current) => ({ ...current, simulation }))
        }
      }
      socket.onclose = () => {
        if (disposed) return
        setConnection('offline')
        retryTimerRef.current = window.setTimeout(connect, 2500)
      }
      socket.onerror = () => socket?.close()
    }

    connect()
    return () => {
      disposed = true
      if (retryTimerRef.current) window.clearTimeout(retryTimerRef.current)
      socket?.close()
    }
  }, [])

  const activeTracks = state.active_tracks
  const selectedTrack = activeTracks.find((track) => track.track_id === selectedTrackId) ?? activeTracks[0]
  const isSimulationRunning = state.simulation.enabled

  const metrics = useMemo(() => [
    { label: 'Tracks ativos', value: activeTracks.length, icon: Target, tone: 'green' },
    { label: 'Sensores online', value: sensors.filter((sensor) => sensor.status === 'ONLINE').length, icon: RadioTower, tone: 'blue' },
    { label: 'Incidentes ativos', value: state.active_incidents.length, icon: BellRing, tone: 'orange' },
    { label: 'Latência de fluxo', value: '1.2s', icon: Activity, tone: 'magenta' },
  ], [activeTracks.length, sensors, state.active_incidents.length])

  const toggleSimulation = async () => {
    try {
      const next = await cortexApi.setSimulation(!isSimulationRunning)
      setState((current) => ({ ...current, simulation: next }))
    } catch {
      setError('Não foi possível alterar o simulador.')
    }
  }

  return (
    <main className="app-shell">
      <aside className="side-nav">
        <div className="brand" aria-label="CORTEX Command">
          <div className="brand-mark"><Crosshair size={21} strokeWidth={2.5} /></div>
          <span>CORTEX</span>
        </div>
        <nav aria-label="Primary navigation">
          <a className="nav-item active" href="#overview" title="Operational overview"><MapIcon size={19} /><span>Comando</span></a>
          <a className="nav-item" href="#tracks" title="Live tracks"><Target size={19} /><span>Tracks</span></a>
          <a className="nav-item" href="#analytics" title="Historical analytics"><Activity size={19} /><span>Analytics</span></a>
          <a className="nav-item" href="#events" title="Event stream"><Waves size={19} /><span>Eventos</span></a>
          <a className="nav-item" href="#sensors" title="Sensors"><RadioTower size={19} /><span>Sensores</span></a>
          <a className="nav-item" href="#settings" title="System settings"><Settings2 size={19} /><span>Configuração</span></a>
        </nav>
        <div className="side-footer">
          <div className="privacy-note"><ShieldCheck size={17} /><span>Dados sintéticos</span></div>
          <button className="icon-button" title="More options" aria-label="More options"><MoreHorizontal size={19} /></button>
        </div>
      </aside>

      <section className="workspace" id="overview">
        <header className="topbar">
          <div>
            <div className="eyebrow"><span className={`connection-dot ${connection}`} /> OPERATIONS / RIO DE JANEIRO</div>
            <h1>Operational Overview</h1>
          </div>
          <div className="top-actions">
            <div className="connection-state"><CircleDot size={15} /> {connection === 'live' ? 'LIVE' : connection === 'connecting' ? 'CONECTANDO' : 'OFFLINE'}</div>
            <button className="icon-button" title="Search operational records" aria-label="Search operational records"><Search size={19} /></button>
            <button className="icon-button" title="Notifications" aria-label="Notifications"><BellRing size={19} /></button>
            <div className="operator-avatar" title="Local operator">OP</div>
          </div>
        </header>

        {error && <div className="error-banner"><Activity size={16} />{error}</div>}

        <section className="metric-row" aria-label="Current operational metrics">
          {metrics.map(({ label, value, icon: Icon, tone }) => (
            <article className={`metric ${tone}`} key={label}>
              <div className="metric-icon"><Icon size={18} /></div>
              <div><span>{label}</span><strong>{value}</strong></div>
            </article>
          ))}
        </section>

        <section className="command-grid">
          <section className="map-panel" aria-label="Operational map and tracks">
            <div className="map-toolbar">
              <div className="map-mode"><span className="mode-active"><MapIcon size={15} /> Ao vivo</span><span><Layers3 size={15} /> Camadas</span></div>
              <button className={`simulation-control ${isSimulationRunning ? 'running' : ''}`} onClick={() => void toggleSimulation()} title={isSimulationRunning ? 'Pause simulation' : 'Start simulation'}>
                {isSimulationRunning ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}
                <span>{isSimulationRunning ? 'Pausar simulação' : 'Iniciar simulação'}</span>
              </button>
            </div>
            <MapView tracks={activeTracks} sensors={sensors} selectedTrackId={selectedTrack?.track_id} onTrackSelect={setSelectedTrackId} />
            <div className="map-legend">
              <span><i className="legend-dot person" />Pessoa</span>
              <span><i className="legend-dot vehicle" />Veículo</span>
              <span><i className="legend-dot bicycle" />Bicicleta</span>
              <span><i className="legend-sensor" />Câmera</span>
            </div>
            <div className="map-meta"><ScanLine size={14} /> SINCRONIZADO {formatTime(lastUpdated.toISOString())}</div>
          </section>

          <aside className="intel-rail">
            <section className="rail-section track-focus" id="tracks">
              <div className="section-heading"><div><span>SELECIONADO</span><h2>Track detail</h2></div><button className="icon-button compact" title="Focus track" aria-label="Focus selected track"><Crosshair size={17} /></button></div>
              {selectedTrack ? (
                <>
                  <div className="track-identity"><div className={`object-badge ${selectedTrack.object_type.toLowerCase()}`}>{objectIcon(selectedTrack.object_type)}</div><div><strong>{selectedTrack.track_id}</strong><span>{selectedTrack.object_type}</span></div><em>{Math.round(selectedTrack.confidence * 100)}%</em></div>
                  <dl className="track-stats">
                    <div><dt>Primeira detecção</dt><dd>{formatTime(selectedTrack.first_seen)}</dd></div>
                    <div><dt>Última atualização</dt><dd>{relativeTime(selectedTrack.last_seen)}</dd></div>
                    <div><dt>Velocidade</dt><dd>{selectedTrack.velocity_mps.toFixed(1)} m/s</dd></div>
                    <div><dt>Observações</dt><dd>{selectedTrack.observations}</dd></div>
                  </dl>
                  <div className="source-row"><Eye size={15} /><span>{selectedTrack.source_sensors.join(' · ')}</span></div>
                </>
              ) : <div className="empty-state">Aguardando observações do simulador.</div>}
            </section>

            <section className="rail-section sensor-section" id="sensors">
              <div className="section-heading"><div><span>REDE DE SENSORES</span><h2>Estado da malha</h2></div><span className="count-badge">{sensors.length}</span></div>
              <div className="sensor-list">
                {sensors.map((sensor) => <div className="sensor-row" key={sensor.sensor_id}><span className="online-pulse" /><div><strong>{sensor.sensor_id}</strong><small>{sensor.name}</small></div><span>ONLINE</span></div>)}
              </div>
            </section>
          </aside>
        </section>

        <AnalyticsPanel />

        <section className="bottom-grid">
          <section className="event-panel" id="events">
            <div className="section-heading"><div><span>EVENT STREAM</span><h2>Últimos eventos</h2></div><span className="stream-rate"><span className="connection-dot live" /> Redpanda</span></div>
            <div className="event-table" role="table" aria-label="Recent events">
              <div className="event-head" role="row"><span>Hora</span><span>Tipo</span><span>Origem</span><span>Track</span><span>Status</span></div>
              {events.slice(0, 5).map((event) => {
                const payload = event.payload as { track_candidate?: string }
                return <div className="event-row" role="row" key={event.event_id}><span>{formatTime(event.event_time)}</span><strong>{event.event_type}</strong><span>{event.source}</span><span>{payload.track_candidate ?? '—'}</span><span className="processed">PROCESSADO</span></div>
              })}
              {!events.length && <div className="empty-state">Nenhum evento recebido ainda.</div>}
            </div>
          </section>
          <section className="timeline-panel">
            <div className="section-heading"><div><span>ACTIVITY</span><h2>System timeline</h2></div><button className="icon-button compact" title="Open activity history" aria-label="Open activity history"><MoreHorizontal size={18} /></button></div>
            <ol className="timeline">
              <li><i className="timeline-point green" /><div><strong>WebSocket gateway conectado</strong><span>Atualizações de track em tempo real</span></div><time>{connection === 'live' ? 'LIVE' : '—'}</time></li>
              <li><i className="timeline-point blue" /><div><strong>Read model operacional</strong><span>Redis e PostGIS disponíveis</span></div><time>OK</time></li>
              <li><i className="timeline-point orange" /><div><strong>Incident engine</strong><span>Próxima vertical slice</span></div><time>PENDENTE</time></li>
            </ol>
          </section>
        </section>
      </section>
    </main>
  )
}
