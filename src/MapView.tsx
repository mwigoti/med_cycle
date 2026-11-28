import { useEffect, useRef, useState } from 'react'
import { Map as MapLibreMap, NavigationControl, type ExpressionSpecification, type GeoJSONSource, type Map as MapInstance } from 'maplibre-gl'
import { facilities, type CountryCode } from './data'

type Props = { country: CountryCode; compact?: boolean; activeLayer?: string; onFacility?: (name: string) => void }

export default function MapView({ country, compact = false, activeLayer = 'Facility status', onFacility }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapInstance | null>(null)
  const [mapReady, setMapReady] = useState(false)
  const points = facilities[country]

  useEffect(() => {
    if (!host.current) return
    const center = country === 'KE' ? [37.8, 0.1] : [8.7, 9.1]
    const map = new MapLibreMap({
      container: host.current,
      style: import.meta.env.VITE_MAP_STYLE_URL || 'https://basemaps.cartocdn.com/gl/positron-gl-style/style.json',
      center: center as [number, number], zoom: compact ? 4.7 : 5.2,
    })
    map.addControl(new NavigationControl({ showCompass: false }), 'bottom-right')
    map.on('load', () => {
      setMapReady(true)
      map.addSource('facilities', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: points.map((f) => ({ type: 'Feature' as const, geometry: { type: 'Point' as const, coordinates: f.coordinates }, properties: { id: f.id, name: f.name, status: f.status, stock: f.stock, days: f.days } })) },
        cluster: true, clusterMaxZoom: 9, clusterRadius: 45,
      })
      map.addLayer({ id: 'clusters', type: 'circle', source: 'facilities', filter: ['has', 'point_count'], paint: { 'circle-color': '#087f8c', 'circle-radius': ['step', ['get', 'point_count'], 17, 5, 22, 10, 27], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-opacity': 0.91 } })
      map.addLayer({ id: 'cluster-label', type: 'symbol', source: 'facilities', filter: ['has', 'point_count'], layout: { 'text-field': '{point_count_abbreviated}', 'text-size': 11, 'text-font': ['Open Sans Semibold', 'Arial Unicode MS Bold'] }, paint: { 'text-color': '#fff' } })
      map.addLayer({ id: 'facility-points', type: 'circle', source: 'facilities', filter: ['!', ['has', 'point_count']], paint: { 'circle-radius': compact ? 6 : 7, 'circle-color': ['match', ['get', 'status'], 'critical', '#cf5751', 'watch', '#d39228', '#16856b'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-opacity': 0.96 } })
      map.addLayer({ id: 'facility-halo', type: 'circle', source: 'facilities', filter: ['!', ['has', 'point_count']], paint: { 'circle-radius': 13, 'circle-color': ['match', ['get', 'status'], 'critical', '#cf5751', 'watch', '#d39228', '#16856b'], 'circle-opacity': 0.12 } }, 'facility-points')
      map.on('click', 'clusters', async (event) => {
        const feature = event.features?.[0]
        if (!feature) return
        const source = map.getSource('facilities') as GeoJSONSource
        const zoom = await source.getClusterExpansionZoom(Number(feature.properties?.cluster_id))
        const coordinates = (feature.geometry as GeoJSON.Point).coordinates as [number, number]
        map.easeTo({ center: coordinates, zoom })
      })
      map.on('click', 'facility-points', (event) => {
        const properties = event.features?.[0]?.properties
        if (properties) onFacility?.(String(properties.name))
      })
      map.on('mouseenter', 'facility-points', () => { map.getCanvas().style.cursor = 'pointer' })
      map.on('mouseleave', 'facility-points', () => { map.getCanvas().style.cursor = '' })
    })
    mapRef.current = map
    return () => { map.remove(); mapRef.current = null; setMapReady(false) }
  }, [country, compact])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady || !map.getLayer('facility-points')) return
    const color: ExpressionSpecification = activeLayer === 'Shortage risk'
      ? ['match', ['get', 'status'], 'critical', '#cf5751', 'watch', '#cf5751', '#d8dedf']
      : activeLayer === 'Surplus available'
        ? ['match', ['get', 'status'], 'healthy', '#16856b', 'watch', '#d8dedf', '#d8dedf']
        : ['match', ['get', 'status'], 'critical', '#cf5751', 'watch', '#d39228', '#16856b']
    map.setPaintProperty('facility-points', 'circle-color', color)
    map.setPaintProperty('facility-halo', 'circle-color', color)
  }, [activeLayer, mapReady])

  return <div className={`map-frame ${compact ? 'map-frame-compact' : ''}`}><div ref={host} className="map-canvas" aria-label={`${country === 'KE' ? 'Kenya' : 'Nigeria'} healthcare facility map`} />
    {!mapReady && <div className="map-loading">Loading map…</div>}
  </div>
}
