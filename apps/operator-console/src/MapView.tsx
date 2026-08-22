import { useEffect, useRef } from 'react'
import maplibregl, { type GeoJSONSource, type MapLayerMouseEvent } from 'maplibre-gl'
import type { Sensor, Track } from './types'

interface MapViewProps {
  tracks: Track[]
  sensors: Sensor[]
  selectedTrackId?: string
  onTrackSelect: (trackId: string) => void
}

function featureCollection(features: GeoJSON.Feature[]): GeoJSON.FeatureCollection {
  return { type: 'FeatureCollection', features }
}

export function MapView({ tracks, sensors, selectedTrackId, onTrackSelect }: MapViewProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const tracksRef = useRef(tracks)
  const sensorsRef = useRef(sensors)
  const selectedTrackIdRef = useRef(selectedTrackId)

  tracksRef.current = tracks
  sensorsRef.current = sensors
  selectedTrackIdRef.current = selectedTrackId

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
      center: [-43.1792, -22.9058],
      zoom: 14.1,
      attributionControl: false,
    })
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
    map.on('load', () => {
      map.addSource('cortex-tracks', { type: 'geojson', data: featureCollection([]) })
      map.addLayer({
        id: 'track-halo',
        type: 'circle',
        source: 'cortex-tracks',
        paint: { 'circle-radius': 15, 'circle-color': '#2de2a6', 'circle-opacity': 0.1 },
      })
      map.addLayer({
        id: 'tracks',
        type: 'circle',
        source: 'cortex-tracks',
        paint: {
          'circle-radius': ['case', ['==', ['get', 'selected'], true], 8, 6],
          'circle-color': ['match', ['get', 'objectType'], 'VEHICLE', '#ffbf5b', 'PERSON', '#2de2a6', '#52b7ff'],
          'circle-stroke-width': 2,
          'circle-stroke-color': '#121916',
        },
      })
      map.addSource('cortex-sensors', { type: 'geojson', data: featureCollection([]) })
      map.addLayer({
        id: 'sensors',
        type: 'circle',
        source: 'cortex-sensors',
        paint: {
          'circle-radius': 5,
          'circle-color': '#72a7ff',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#e7f0ff',
        },
      })
      map.on('click', 'tracks', (event: MapLayerMouseEvent) => {
        const id = event.features?.[0]?.properties?.trackId
        if (typeof id === 'string') onTrackSelect(id)
      })
      map.on('mouseenter', 'tracks', () => { map.getCanvas().style.cursor = 'pointer' })
      map.on('mouseleave', 'tracks', () => { map.getCanvas().style.cursor = '' })
      const tracksSource = map.getSource('cortex-tracks') as GeoJSONSource
      tracksSource.setData(featureCollection(tracksRef.current.map((track) => ({
        type: 'Feature',
        properties: { trackId: track.track_id, objectType: track.object_type, selected: track.track_id === selectedTrackIdRef.current },
        geometry: { type: 'Point', coordinates: [track.longitude, track.latitude] },
      }))))
      const sensorsSource = map.getSource('cortex-sensors') as GeoJSONSource
      sensorsSource.setData(featureCollection(sensorsRef.current.map((sensor) => ({
        type: 'Feature',
        properties: { sensorId: sensor.sensor_id, name: sensor.name },
        geometry: { type: 'Point', coordinates: [sensor.longitude, sensor.latitude] },
      }))))
    })
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [onTrackSelect])

  useEffect(() => {
    const map = mapRef.current
    if (!map?.isStyleLoaded()) return
    const source = map.getSource('cortex-tracks') as GeoJSONSource | undefined
    source?.setData(featureCollection(tracks.map((track) => ({
      type: 'Feature',
      properties: { trackId: track.track_id, objectType: track.object_type, selected: track.track_id === selectedTrackId },
      geometry: { type: 'Point', coordinates: [track.longitude, track.latitude] },
    }))))
  }, [tracks, selectedTrackId])

  useEffect(() => {
    const map = mapRef.current
    if (!map?.isStyleLoaded()) return
    const source = map.getSource('cortex-sensors') as GeoJSONSource | undefined
    source?.setData(featureCollection(sensors.map((sensor) => ({
      type: 'Feature',
      properties: { sensorId: sensor.sensor_id, name: sensor.name },
      geometry: { type: 'Point', coordinates: [sensor.longitude, sensor.latitude] },
    }))))
  }, [sensors])

  return <div className="map-canvas" ref={containerRef} aria-label="Live operational map" />
}
