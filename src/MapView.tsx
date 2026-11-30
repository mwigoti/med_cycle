import { useEffect, useRef, useState } from 'react'
import { Map as MapLibreMap, NavigationControl, type ExpressionSpecification, type GeoJSONSource, type Map as MapInstance } from 'maplibre-gl'
import type * as GeoJSON from 'geojson'
import { ApiError, geographicLayer, hasAccessToken, type GeoFeature, type GeoJSONResponse } from './api'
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
  const [roadsVisible, setRoadsVisible] = useState(true)
  const [hospitalsVisible, setHospitalsVisible] = useState(true)
  const roadStyleLayers = useRef<string[]>([])
  const layer = layerFor(activeLayer, compact)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    const filters = { bbox, limit: 500 }
    const load = async () => {
      try {
        const facilities = await geographicLayer(country, 'facilities', filters)
        if (!alive) return
        dataRef.current = facilities
        setGeo(facilities)
        if (layer === 'facilities') {
          return
        }
        // Stock overlays are permission scoped. Keep public facility points visible
        // without surfacing an auth banner when an anonymous visitor selects one.
        if (!hasAccessToken()) return
        try {
          const signals = await geographicLayer(country, layer, filters)
          if (!alive) return
          const byFacility = new Map<string, GeoFeature['properties']>()
          for (const feature of signals.features) {
            const properties = feature.properties
            const id = String(properties.facilityId ?? properties.id ?? '')
            if (id) byFacility.set(id, properties)
          }
          const merged = { ...facilities, features: facilities.features.map((feature) => {
            const signal = byFacility.get(String(feature.properties.id ?? ''))
            return signal ? { ...feature, properties: { ...feature.properties, ...signal,
              id: feature.properties.id, name: feature.properties.name,
              facilityType: feature.properties.facilityType } } : feature
          }), metadata: signals.metadata }
          dataRef.current = merged
          setGeo(merged)
        } catch (reason) {
          if (!alive) return
          const apiError = reason instanceof ApiError ? reason : new ApiError('Could not load the selected map layer.', 0)
          if (!apiError.permissionDenied) setError(apiError)
          dataRef.current = facilities
          setGeo(facilities)
        }
      } catch (reason) {
        if (!alive) return
        const apiError = reason instanceof ApiError ? reason : new ApiError('Could not load map data.', 0)
        setError(apiError)
      } finally { if (alive) setLoading(false) }
    }
    void load()
    return () => { alive = false }
  }, [country, layer, bbox])

  useEffect(() => {
    if (!host.current) return
    const center = country === 'KE' ? [37.8, 0.1] : [8.7, 9.1]
    const styleUrl = import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/liberty'
    const map = new MapLibreMap({
      container: host.current, style: styleUrl,
      center: center as [number, number], zoom: compact ? 4.7 : 5.2,
    })
    map.addControl(new NavigationControl({ showCompass: false }), 'bottom-right')
    const resizeObserver = new ResizeObserver(() => map.resize())
    resizeObserver.observe(host.current)
    let overlaysInstalled = false
    // `load` may wait for every basemap tile. Mark the map usable as soon as
    // its style is ready so facility overlays render while tiles continue loading.
    const installOverlays = () => {
      if (overlaysInstalled) return
      overlaysInstalled = true
      setMapReady(true)
      roadStyleLayers.current = (map.getStyle().layers ?? [])
        .filter((styleLayer) => /road|street|highway|motorway|transportation|bridge|tunnel/i.test(styleLayer.id))
        .map((styleLayer) => styleLayer.id)
      map.addSource('facilities', { type: 'geojson', data: dataRef.current as GeoJSON.FeatureCollection,
        cluster: true, clusterMaxZoom: 4, clusterRadius: 45 })
      map.addLayer({ id: 'clusters', type: 'circle', source: 'facilities', filter: ['has', 'point_count'], paint: { 'circle-color': '#f05a24', 'circle-radius': ['step', ['get', 'point_count'], 19, 5, 25, 10, 31], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-opacity': 0.96 } })
      map.addLayer({ id: 'cluster-label', type: 'symbol', source: 'facilities', filter: ['has', 'point_count'], layout: { 'text-field': '{point_count_abbreviated}', 'text-size': 13, 'text-font': ['Open Sans Semibold', 'Arial Unicode MS Bold'] }, paint: { 'text-color': '#fff' } })
      map.addLayer({ id: 'facility-points', type: 'circle', source: 'facilities', filter: ['all', ['!', ['has', 'point_count']], ['==', ['geometry-type'], 'Point'], ['!=', ['downcase', ['to-string', ['get', 'facilityType']]], 'hospital']], paint: { 'circle-radius': compact ? 6 : 7, 'circle-color': ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'OUT_OF_STOCK', '#cf5751', 'WATCH', '#d39228', 'EXPIRING', '#d39228', 'HEALTHY', '#16856b', '#84919a'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-opacity': 0.96 } })
      map.addLayer({ id: 'facility-halo', type: 'circle', source: 'facilities', filter: ['all', ['!', ['has', 'point_count']], ['==', ['geometry-type'], 'Point'], ['!=', ['downcase', ['to-string', ['get', 'facilityType']]], 'hospital']], paint: { 'circle-radius': 13, 'circle-color': ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'WATCH', '#d39228', '#16856b'], 'circle-opacity': 0.12 } }, 'facility-points')
      map.addLayer({ id: 'hospital-points', type: 'circle', source: 'facilities',
        filter: ['all', ['!', ['has', 'point_count']], ['==', ['geometry-type'], 'Point'],
          ['==', ['downcase', ['to-string', ['get', 'facilityType']]], 'hospital']],
        paint: { 'circle-radius': compact ? 7 : 9,
          'circle-color': ['match', ['downcase', ['to-string', ['get', 'facilityType']]],
            'hospital', '#f05a24', 'clinic', '#2563eb', 'pharmacy', '#7c3aed', 'doctors', '#0891b2', '#30343a'],
          'circle-stroke-color': '#fff', 'circle-stroke-width': 2.5, 'circle-opacity': 1 } })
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
      map.on('click', 'hospital-points', (event) => {
        const properties = event.features?.[0]?.properties
        if (properties) onFacility?.(String(properties.name ?? 'Hospital'))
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
    }
    map.on('style.load', installOverlays)
    map.on('load', installOverlays)
    mapRef.current = map
    return () => { resizeObserver.disconnect(); map.remove(); mapRef.current = null; setMapReady(false) }
  }, [country, compact, onFacility])

  useEffect(() => {
    dataRef.current = geo
    const source = mapRef.current?.getSource('facilities') as GeoJSONSource | undefined
    source?.setData(geo as GeoJSON.FeatureCollection)
  }, [geo, mapReady])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady) return
    for (const id of roadStyleLayers.current) {
      if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', roadsVisible ? 'visible' : 'none')
    }
    if (map.getLayer('hospital-points')) {
      map.setLayoutProperty('hospital-points', 'visibility', hospitalsVisible ? 'visible' : 'none')
    }
  }, [mapReady, roadsVisible, hospitalsVisible])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady || !map.getLayer('facility-points')) return
    const color: ExpressionSpecification = activeLayer === 'Shortage risk'
      ? ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'OUT_OF_STOCK', '#cf5751', '#d8dedf']
      : activeLayer === 'Surplus available'
        ? ['match', ['upcase', ['to-string', ['get', 'status']]], 'SURPLUS', '#16856b', '#d8dedf']
        : ['match', ['upcase', ['to-string', ['get', 'status']]], 'CRITICAL', '#cf5751', 'OUT_OF_STOCK', '#cf5751', 'WATCH', '#d39228', 'EXPIRING', '#d39228', '#16856b']
    const hospitalColor: ExpressionSpecification = activeLayer === 'Facility status'
      ? ['match', ['downcase', ['to-string', ['get', 'facilityType']]], 'hospital', '#f05a24', 'clinic', '#2563eb', 'pharmacy', '#7c3aed', 'doctors', '#0891b2', '#30343a']
      : color
    map.setPaintProperty('facility-points', 'circle-color', color)
    map.setPaintProperty('facility-halo', 'circle-color', color)
    map.setPaintProperty('hospital-points', 'circle-color', hospitalColor)
  }, [activeLayer, mapReady])

  return <div className={`map-frame ${compact ? 'map-frame-compact' : ''}`}><div ref={host} className="map-canvas" aria-label={`${country === 'KE' ? 'Kenya' : 'Nigeria'} healthcare facility map`} />
    {!compact && <div className="map-overlay-controls" aria-label="Map overlays">
      <button type="button" aria-pressed={hospitalsVisible} onClick={() => setHospitalsVisible((visible) => !visible)}>
        <span className="overlay-key hospital-key" /> Hospital points <b>{hospitalsVisible ? 'On' : 'Off'}</b>
      </button>
      <button type="button" aria-pressed={roadsVisible} onClick={() => setRoadsVisible((visible) => !visible)}>
        <span className="overlay-key roads-key" /> Road network <b>{roadsVisible ? 'On' : 'Off'}</b>
      </button>
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
      <div className="map-class-legend" aria-label="Point class colors">
        {activeLayer === 'Facility status' ? <>
          <span><i className="class-dot hospital-key" /> Hospital</span>
          <span><i className="class-dot clinic-key" /> Clinic</span>
          <span><i className="class-dot pharmacy-key" /> Pharmacy</span>
          <span><i className="class-dot doctor-key" /> Doctor</span>
        </> : activeLayer === 'Surplus available' ? <span><i className="dot healthy" /> Surplus stock</span> : <>
          <span><i className="dot critical" /> Critical shortage</span>
          <span><i className="dot watch" /> Other facilities</span>
        </>}
        <span><i className="class-road" /> Roads</span>
      </div>
    </div>}
    {!mapReady && <div className="map-loading">Loading map…</div>}
    {error && <div className="map-status" role="status">{error.message}</div>}
    {mapReady && !loading && geo.features.length === 0 && !error && <div className="map-status" role="status">No mapped records for this country and layer.</div>}
  </div>
}
