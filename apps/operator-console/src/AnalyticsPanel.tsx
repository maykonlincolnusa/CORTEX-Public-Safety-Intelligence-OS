import { useCallback, useEffect, useMemo, useState } from 'react'
import { Activity, BellRing, ScanLine } from 'lucide-react'
import { cortexApi } from './api'
import type { AnalyticsOverview, AnalyticsTrendPoint, AnalyticsTypeBreakdown } from './types'

type AnalyticsStatus = 'loading' | 'available' | 'unavailable'

const numberFormatter = new Intl.NumberFormat('pt-BR')

function formatHour(value: string): string {
  const parsed = new Date(value)
  if (!Number.isNaN(parsed.getTime())) {
    return new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit' }).format(parsed)
  }
  return value.length > 5 ? value.slice(-5) : value
}

function formatGeneratedAt(value: string): string {
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'atualizacao recente'
  return new Intl.DateTimeFormat('pt-BR', { hour: '2-digit', minute: '2-digit' }).format(parsed)
}

function TrendBars({ points }: { points: AnalyticsTrendPoint[] }) {
  const maxEvents = Math.max(1, ...points.map((point) => point.events))

  if (!points.length) {
    return <div className="analytics-empty">Nenhum ponto historico foi processado nesta janela.</div>
  }

  return (
    <div className="analytics-chart" role="img" aria-label="Eventos por hora nas ultimas 24 horas">
      <div className="analytics-chart-bars">
        {points.map((point) => {
          const height = Math.max(4, Math.round((point.events / maxEvents) * 100))
          return (
            <div className="analytics-bar-column" key={point.hour} title={`${formatHour(point.hour)}: ${numberFormatter.format(point.events)} eventos`}>
              <div className="analytics-bar-stage"><span className="analytics-bar-value">{numberFormatter.format(point.events)}</span><i className="analytics-bar" style={{ height: `${height}%` }} /></div>
              <span className="analytics-bar-label">{formatHour(point.hour)}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function TypeBreakdown({ rows }: { rows: AnalyticsTypeBreakdown[] }) {
  const maxEvents = Math.max(1, ...rows.map((row) => row.events))

  if (!rows.length) {
    return <div className="analytics-empty compact-empty">Nenhuma classificacao historica disponivel.</div>
  }

  return (
    <div className="analytics-breakdown-list">
      {rows.map((row) => (
        <div className="analytics-breakdown-row" key={row.event_type}>
          <div><strong>{row.event_type}</strong><span>{numberFormatter.format(row.events)} eventos</span></div>
          <div className="analytics-breakdown-meter" aria-label={`${row.event_type}: ${numberFormatter.format(row.events)} eventos`}><i style={{ width: `${Math.max(3, Math.round((row.events / maxEvents) * 100))}%` }} /></div>
        </div>
      ))}
    </div>
  )
}

export function AnalyticsPanel() {
  const [status, setStatus] = useState<AnalyticsStatus>('loading')
  const [overview, setOverview] = useState<AnalyticsOverview>()

  const refresh = useCallback(async () => {
    setStatus((current) => current === 'available' ? current : 'loading')
    try {
      const nextOverview = await cortexApi.analyticsOverview()
      setOverview(nextOverview)
      setStatus(nextOverview.available ? 'available' : 'unavailable')
    } catch {
      setOverview(undefined)
      setStatus('unavailable')
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const trend = overview?.trend ?? []
  const types = useMemo(() => [...(overview?.by_type ?? [])].sort((left, right) => right.events - left.events), [overview?.by_type])
  const isAvailable = status === 'available' && overview?.available === true

  return (
    <section className="analytics-panel" id="analytics" aria-labelledby="analytics-title">
      <div className="section-heading analytics-heading">
        <div><span>HISTORICAL INTELLIGENCE</span><h2 id="analytics-title">Analytics operacionais</h2></div>
        <div className="analytics-actions">
          {isAvailable && overview && <span className="analytics-generated"><Activity size={13} /> Atualizado {formatGeneratedAt(overview.generated_at)}</span>}
          <button className="icon-button compact" type="button" onClick={() => void refresh()} title="Atualizar analytics" aria-label="Atualizar analytics"><Activity size={16} className={status === 'loading' ? 'spin' : undefined} /></button>
        </div>
      </div>

      {isAvailable && overview ? (
        <>
          <div className="analytics-summary" aria-label="Resumo analitico das ultimas 24 horas">
            <div className="analytics-metric"><span className="analytics-metric-icon blue"><Activity size={17} /></span><div><span>Eventos</span><strong>{numberFormatter.format(overview.events_24h)}</strong><small>ultimas 24 horas</small></div></div>
            <div className="analytics-metric"><span className="analytics-metric-icon green"><ScanLine size={17} /></span><div><span>Deteccoes</span><strong>{numberFormatter.format(overview.detections_24h)}</strong><small>ultimas 24 horas</small></div></div>
            <div className="analytics-metric"><span className="analytics-metric-icon orange"><BellRing size={17} /></span><div><span>Incidentes</span><strong>{numberFormatter.format(overview.incidents_24h)}</strong><small>ultimas 24 horas</small></div></div>
          </div>

          <div className="analytics-content">
            <div className="analytics-trend"><div className="analytics-subheading"><div><span>VOLUME</span><h3>Eventos por hora</h3></div><span>24H</span></div><TrendBars points={trend} /></div>
            <div className="analytics-types"><div className="analytics-subheading"><div><span>CLASSIFICACAO</span><h3>Por tipo de evento</h3></div><Activity size={17} /></div><TypeBreakdown rows={types} /></div>
          </div>
        </>
      ) : (
        <div className="analytics-unavailable" role="status" aria-live="polite">
          <ScanLine size={22} />
          <div><strong>{status === 'loading' ? 'Consultando armazenamento analitico' : 'Analytics historico indisponivel'}</strong><span>{status === 'loading' ? 'Carregando metricas das ultimas 24 horas.' : 'O pipeline analitico ainda nao retornou uma janela historica. O monitoramento em tempo real continua ativo.'}</span></div>
          {status === 'unavailable' && <button className="analytics-retry" type="button" onClick={() => void refresh()}>Tentar novamente</button>}
        </div>
      )}
    </section>
  )
}
