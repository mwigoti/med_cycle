import { facilities, inventoryRows, trendData, type CountryCode, type Facility } from './data'
import type * as GeoJSON from 'geojson'

export type ApiMode = 'mock' | 'live'
export const apiMode: ApiMode = import.meta.env.VITE_API_MODE === 'live' ? 'live' : 'mock'

export type Metadata = {
  countryCode: string
  administrativeAreaId?: string | null
  provenance: string
  lastUpdated: string | null
  illustrativeEstimates?: boolean
  [key: string]: unknown
}

export type DashboardData = {
  facilitiesMonitored: number
  criticalShortageFacilities: number
  expiryRiskBatches: number
  expiryRiskQuantity: number
  eligibleRedistributionOpportunities: number
  completedTransfers: number
  priorityFacilities: number
  inventoryTrend: Array<{ period: string; quantity: number; unit: string; observations?: number }>
  diseaseTrend: Array<{ period: string; signals: number; reportedCases: number }>
  sustainability: Record<string, number | string | null>
  recentActivity: Array<{ id: string; type: string; action: string; description: string; timestamp: string; provenance: string }>
}

export type DashboardResponse = { data: DashboardData; metadata: Metadata }
export type GeoFeature = {
  type: 'Feature'
  geometry: GeoJSON.Geometry | null
  properties: Record<string, string | number | boolean | null | undefined>
}
export type GeoJSONResponse = {
  type: 'FeatureCollection'
  features: GeoFeature[]
  pagination?: { page: number; pageSize: number; total: number; pages: number }
  metadata: Metadata
}
export type InventoryRecord = {
  id: string
  facilityId?: string
  facilityName: string
  administrativeAreaName: string
  commodity: { id?: string; code?: string; name: string; categoryName?: string; unitOfMeasure: string }
  unit?: string
  quantityAvailable: string | number
  daysOfStock: number | null
  stockStatus: string
  expiryDate: string | null
  provenance?: { origin: string; observedAt: string | null; quality: string }
}
export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[]; asOf?: string }

export type SurveillanceSignal = {
  id: string | number
  disease: { name: string; code?: string } | string
  countryCode: string
  administrativeAreaName?: string | null
  reportingPeriod?: { startDate?: string; endDate?: string; label?: string } | null
  casesReported?: number | null
  casesConfirmed?: number | null
  hospitalisations?: number | null
  deaths?: number | null
  signalClassification?: string
  verificationStatus?: string
  sourceName?: string | null
  provenance?: string | null
}

export class ApiError extends Error {
  status: number
  permissionDenied: boolean
  constructor(message: string, status: number) {
    super(message)
    this.status = status
    this.permissionDenied = status === 401 || status === 403
  }
}

const baseUrl = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
const accessToken = () => typeof sessionStorage === 'undefined' ? '' : sessionStorage.getItem('medcycle.accessToken') || ''
export const hasAccessToken = () => Boolean(accessToken())

export async function signIn(username: string, password: string) {
  let response: Response
  try {
    response = await fetch(`${baseUrl}/auth/token/`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }) })
  } catch {
    throw new ApiError('The MedCycle API could not be reached.', 0)
  }
  if (!response.ok) throw new ApiError(response.status === 401 ? 'Username or password is incorrect.' : 'Sign-in could not be completed.', response.status)
  const tokens = await response.json() as { access: string; refresh: string }
  sessionStorage.setItem('medcycle.accessToken', tokens.access)
  sessionStorage.setItem('medcycle.refreshToken', tokens.refresh)
}

export function signOut() {
  sessionStorage.removeItem('medcycle.accessToken')
  sessionStorage.removeItem('medcycle.refreshToken')
}

async function refreshAccessToken() {
  const refresh = sessionStorage.getItem('medcycle.refreshToken')
  if (!refresh) return false
  try {
    const response = await fetch(`${baseUrl}/auth/token/refresh/`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ refresh }) })
    if (!response.ok) { signOut(); return false }
    const tokens = await response.json() as { access: string; refresh?: string }
    sessionStorage.setItem('medcycle.accessToken', tokens.access)
    if (tokens.refresh) sessionStorage.setItem('medcycle.refreshToken', tokens.refresh)
    return true
  } catch { return false }
}

async function get<T>(path: string): Promise<T> {
  const headers: HeadersInit = { Accept: 'application/json' }
  const token = accessToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, { headers })
  } catch {
    throw new ApiError('The MedCycle API could not be reached. Check the API connection and try again.', 0)
  }
  if (response.status === 401 && await refreshAccessToken()) {
    headers.Authorization = `Bearer ${accessToken()}`
    response = await fetch(`${baseUrl}${path}`, { headers })
  }
  if (!response.ok) {
    const message = response.status === 401 ? 'Sign in to view authorised data.'
      : response.status === 403 ? 'Your account does not have permission to view this data.'
        : response.status >= 500 ? 'The service is temporarily unavailable.' : 'The request could not be completed.'
    throw new ApiError(message, response.status)
  }
  return response.json() as Promise<T>
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const headers: HeadersInit = { Accept: 'application/json', 'Content-Type': 'application/json' }
  const token = accessToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, { method: 'POST', headers, body: JSON.stringify(body) })
  } catch {
    throw new ApiError('The MedCycle API could not be reached. Check the API connection and try again.', 0)
  }
  if (!response.ok) {
    const message = response.status === 401 ? 'Sign in to run a route assessment.'
      : response.status === 403 ? 'Your account is not authorised to run route assessments.'
        : response.status >= 500 ? 'The service is temporarily unavailable.' : 'The request could not be completed.'
    throw new ApiError(message, response.status)
  }
  return response.json() as Promise<T>
}

const recent = (hours: number) => new Date(Date.now() - hours * 3600000).toISOString()

function mockDashboard(country: CountryCode): DashboardResponse {
  const rows = facilities[country]
  return {
    data: {
      facilitiesMonitored: country === 'KE' ? 248 : 316,
      criticalShortageFacilities: country === 'KE' ? 18 : 24,
      expiryRiskBatches: 32,
      expiryRiskQuantity: 2480,
      eligibleRedistributionOpportunities: 32,
      completedTransfers: 14,
      priorityFacilities: rows.filter((row) => row.status === 'critical').length + 4,
      inventoryTrend: trendData.map((row) => ({ period: row.week, quantity: row.shortage, unit: 'facilities' })),
      diseaseTrend: [],
      sustainability: { completed_transfer_quantity: 2480, estimated_transport_emissions_kg_co2e: 84 },
      recentActivity: [
        { id: 'demo-1', type: 'inventory', action: 'Stock signal updated', description: `${rows[1]?.name ?? rows[0].name} · ${rows[1]?.stock ?? rows[0].stock}`, timestamp: recent(0.3), provenance: 'SIMULATED' },
        { id: 'demo-2', type: 'expiry', action: 'Expiry risk identified', description: 'Illustrative batch monitoring signal', timestamp: recent(0.7), provenance: 'SIMULATED' },
      ],
    },
    metadata: { countryCode: country, provenance: 'Synthetic demonstration dataset.', lastUpdated: recent(2), illustrativeEstimates: true },
  }
}

function mockGeoJSON(country: CountryCode): GeoJSONResponse {
  const features = facilities[country].map((facility: Facility) => ({
    type: 'Feature' as const,
    geometry: { type: 'Point' as const, coordinates: facility.coordinates },
    properties: { id: facility.id, name: facility.name, status: facility.status.toUpperCase(),
      area: facility.area, commodity: facility.stock, daysOfStock: facility.days, clusterGroup: facility.area },
  }))
  return { type: 'FeatureCollection', features, pagination: { page: 1, pageSize: 500, total: features.length, pages: 1 },
    metadata: { countryCode: country, provenance: 'Synthetic demonstration facility records.', lastUpdated: recent(2), illustrativeEstimates: true } }
}

export async function dashboard(country: CountryCode): Promise<DashboardResponse> {
  if (apiMode === 'mock') return mockDashboard(country)
  return get(`/analytics/dashboard/?countryCode=${country}`)
}

export type GeoFilters = { bbox?: string; startDate?: string; endDate?: string; commodityId?: string; status?: string; page?: number; limit?: number }

export async function geographicLayer(country: CountryCode, layer: string, filters: GeoFilters = {}): Promise<GeoJSONResponse> {
  if (apiMode === 'mock') return mockGeoJSON(country)
  const query = new URLSearchParams({ countryCode: country, limit: String(filters.limit ?? 500) })
  for (const [key, value] of Object.entries(filters)) if (value !== undefined && value !== '') query.set(key, String(value))
  return get(`/analytics/geography/${encodeURIComponent(layer)}/?${query}`)
}

export async function inventory(country: CountryCode, expiryRisk = false, page = 1): Promise<Page<InventoryRecord>> {
  if (apiMode === 'mock') {
    const rows = inventoryRows
    return { count: rows.length, next: null, previous: null, asOf: recent(2), results: rows.map((row, index) => ({
      id: `demo-${index}`, facilityName: row.facility, administrativeAreaName: row.area,
      commodity: { name: row.commodity, categoryName: row.category, unitOfMeasure: 'units' },
      quantityAvailable: row.stock, daysOfStock: row.days, stockStatus: row.status.toUpperCase(),
      expiryDate: new Date(row.expiry).toISOString().slice(0, 10), provenance: { origin: 'SIMULATED', observedAt: recent(2), quality: 'synthetic' },
    })) }
  }
  const params = new URLSearchParams({ countryCode: country, pageSize: '200', page: String(page) })
  if (expiryRisk) params.set('expiryPeriodDays', '90')
  return get(`/inventory/batches/?${params}`)
}

export type ForecastPoint = { targetDate: string; forecastQuantity: string | number | null; lowerBound: string | number | null; upperBound: string | number | null; unit: string; uncertaintyMethod: string }
export type ForecastRun = {
  id: string; status: string; countryCode: string; facilityId: string; facilityName: string
  commodityId: string; commodityCode: string; commodityName: string; horizonDays: number
  requestedMethod: string; method: string; modelVersion: string; inputStartDate: string | null
  inputEndDate: string | null; generatedAt: string | null; completedAt: string | null
  createdAt: string
  inputSummary: Record<string, unknown>; qualityWarnings: string[]; errorCode: string
  errorMessage: string; values: ForecastPoint[]
}

export async function demandForecast(country: CountryCode, facilityId: string, commodityId: string) {
  const query = new URLSearchParams({ countryCode: country, facilityId, commodityId, pageSize: '200' })
  return get<Page<ForecastPoint> & { asOf?: string }>(`/forecasting/demand/?${query}`)
}

export async function createDemandForecast(country: CountryCode, facilityId: string, commodityId: string, horizonDays: number) {
  return post<ForecastRun>('/forecasting/runs/', { countryCode: country, facilityId, commodityId, horizonDays, method: 'AUTO' })
}

export async function demandForecastRun(id: string) {
  return get<ForecastRun>(`/forecasting/runs/${encodeURIComponent(id)}/`)
}

export async function surveillanceSignals(country: CountryCode): Promise<Page<SurveillanceSignal>> {
  const params = new URLSearchParams({ countryCode: country, pageSize: '50', page: '1' })
  return get(`/surveillance/signals/?${params}`)
}

export type SustainabilitySummary = {
  model_version: string
  illustrative_estimates: boolean
  methodology: Record<string, string>
  metrics: Record<string, number | string | null | Record<string, number>>
}

export type SustainabilityTrend = {
  period: string
  completed_recovery_quantity: number
  verified_waste_prevented_quantity: number
}

export async function sustainability(country: CountryCode) {
  if (apiMode === 'mock') {
    return { model_version: 'illustrative', illustrative_estimates: true, methodology: {}, metrics: {
      identified_opportunity_quantity: 0, modelled_estimate_quantity: 0, approved_transfer_quantity: 0,
      completed_transfer_quantity: 0, verified_waste_prevented_quantity: 0,
      estimated_procurement_potentially_avoided: null, planned_transport_burden_vehicle_km: 0,
      completed_transport_burden_vehicle_km: 0, estimated_transport_emissions_kg_co2e: 0,
      currency: country === 'KE' ? 'KES' : 'NGN',
    } }
  }
  return get<SustainabilitySummary>(`/sustainability/metrics/?countryCode=${country}`)
}

export async function sustainabilityTrends(country: CountryCode) {
  if (apiMode === 'mock') return { trends: [] as SustainabilityTrend[], illustrative_estimates: true }
  return get<{ trends: SustainabilityTrend[]; illustrative_estimates: boolean }>(`/sustainability/trends/?countryCode=${country}`)
}

export type RouteOption = {
  id: string
  rank: number
  geometry: GeoJSON.LineString | null
  distance_km: string | number | null
  estimated_travel_time_minutes: string | number | null
  method: string
  accessibility: string
  is_selected: boolean
  isApproximate: boolean
}

export type RouteAssessment = {
  id: string
  status: string
  method: string
  isolationRisk: string
  error_message?: string
  error_code?: string
  alternativeRoutes: RouteOption[]
}

export async function createRouteAssessment(originFacilityId: string, destinationFacilityId: string) {
  return post<RouteAssessment>('/logistics/route-assessments/', {
    originFacilityId, destinationFacilityId, profile: 'driving', alternatives: 2, allowApproximation: false,
  })
}

export async function routeAssessment(id: string) {
  return get<RouteAssessment>(`/logistics/route-assessments/${encodeURIComponent(id)}/`)
}
