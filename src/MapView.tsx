import { useEffect, useRef, useState } from 'react'
import { Map as MapLibreMap, NavigationControl, type ExpressionSpecification, type GeoJSONSource, type Map as MapInstance } from 'maplibre-gl'
import { ApiError, geographicLayer, type GeoJSONResponse } from './api'
import { type CountryCode } from './data'

type Props = { country: CountryCode; compact?: boolean; activeLayer?: string; onFacility?: (name: string) => void }

const layerFor = (activeLayer: string, compact: boolean) => compact ? 'facilities'
  : activeLayer === 'Shortage risk' ? 'shortage-clusters'
    : activeLayer === 'Surplus available' ? 'surplus' : 'facilities'

const emptyCollection: GeoJSONResponse = {
  type: 'FeatureCollection', features: [], metadata: { countryCode: '', provenance: '', lastUpdated: null },
}

export default function MapView({ country, compact = false, activeLayer = 'Facility status', onFacility }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MapInstance | null>(null)
  const dataRef = useRef<GeoJSONResponse>(emptyCollection)
  const [mapReady, setMapReady] = useState(false)
  const [geo, setGeo] = useState<GeoJSONResponse>(emptyCollection)
  const [bbox, setBbox] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const layer = layerFor(activeLayer, compact)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    geographicLayer(country, layer, { bbox, limit: 500 }).then((data) => {
      if (!alive) return
      dataRef.current = data
      setGeo(data)
    }).catch((reason: unknown) => {
      if (alive) setError(reason instanceof ApiError ? reason : new ApiError('Could not load map data.', 0))
    }).finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [country, layer, bbox])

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
      map.addSource('facilities', { type: 'geojson', data: dataRef.current as GeoJSON.FeatureCollection,
        cluster: true, clusterMaxZoom: 9, clusterRadius: 45 })
      map.addLayer({ id: 'clusters', type: 'circle', source: 'facilities', filter: ['has', 'point_count'], paint: { 'circle-color': '#087f8c', 'circle-radius': ['step', ['get', 'point_count'], 17, 5, 22, 10, 27], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-opacity': 0.91 } })
      map.addLayer({ id: 'cluster-label', type: 'symbol', source: 'facilities', filter: ['has', 'point_count'], layout: { 'text-field': '{point_count_abbreviated}', 'text-size': 11, 'text-font': ['Open Sans Semibold', 'Arial Unicode MS Bold'] }, paint: { 'text-color': '#fff' } })
      map.addLayer({ id: 'facility-points', type: 'circle', source: 'facilities', filter: ['all', ['!', ['has', 'point_count']], ['==', ['geometry-type'], 'Point']], paint: { 'circle-radius': compact ? 6 : 7, 'circle-color': ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'OUT_OF_STOCK', '#cf5751', 'WATCH', '#d39228', 'EXPIRING', '#d39228', 'HEALTHY', '#16856b', '#84919a'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-opacity': 0.96 } })
      map.addLayer({ id: 'facility-halo', type: 'circle', source: 'facilities', filter: ['all', ['!', ['has', 'point_count']], ['==', ['geometry-type'], 'Point']], paint: { 'circle-radius': 13, 'circle-color': ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'WATCH', '#d39228', '#16856b'], 'circle-opacity': 0.12 } }, 'facility-points')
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
        if (properties) onFacility?.(String(properties.name ?? properties.facility ?? 'Facility'))
      })
      map.on('mouseenter', 'facility-points', () => { map.getCanvas().style.cursor = 'pointer' })
      map.on('mouseleave', 'facility-points', () => { map.getCanvas().style.cursor = '' })
      const updateBounds = () => {
        const bounds = map.getBounds()
        const next = [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()]
          .map((value) => value.toFixed(3)).join(',')
        setBbox((current) => current === next ? current : next)
      }
      map.on('moveend', updateBounds)
      updateBounds()
    })
    mapRef.current = map
    return () => { map.remove(); mapRef.current = null; setMapReady(false) }
  }, [country, compact, onFacility])

  useEffect(() => {
    dataRef.current = geo
    const source = mapRef.current?.getSource('facilities') as GeoJSONSource | undefined
    source?.setData(geo as GeoJSON.FeatureCollection)
  }, [geo, mapReady])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady || !map.getLayer('facility-points')) return
    const color: ExpressionSpecification = activeLayer === 'Shortage risk'
      ? ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'OUT_OF_STOCK', '#cf5751', '#d8dedf']
      : activeLayer === 'Surplus available'
        ? ['match', ['upcase', ['to-string', ['get', 'status']]], 'SURPLUS', '#16856b', '#d8dedf']
        : ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'OUT_OF_STOCK', '#cf5751', 'WATCH', '#d39228', 'EXPIRING', '#d39228', '#16856b']
    map.setPaintProperty('facility-points', 'circle-color', color)
    map.setPaintProperty('facility-halo', 'circle-color', color)
  }, [activeLayer, mapReady])

  return <div className={`map-frame ${compact ? 'map-frame-compact' : ''}`}><div ref={host} className="map-canvas" aria-label={`${country === 'KE' ? 'Kenya' : 'Nigeria'} healthcare facility map`} />
    {!mapReady && <div className="map-loading">Loading map…</div>}
    {error && <div className="map-loading map-error" role="status">{error.permissionDenied ? 'Sign in with an authorised account to view map data.' : error.message}</div>}
    {mapReady && !loading && geo.features.length === 0 && !error && <div className="map-loading" role="status">No mapped records for this country and layer.</div>}
  </div>
}
