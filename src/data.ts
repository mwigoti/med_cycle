export type CountryCode = 'KE' | 'NG'

export type Facility = {
  id: string
  name: string
  type: string
  area: string
  city: string
  coordinates: [number, number]
  status: 'critical' | 'watch' | 'healthy'
  stock: string
  days: number
  provenance: 'SIMULATED'
}

export const countryConfig = {
  KE: { name: 'Kenya', currency: 'KES', admin: 'County', center: [37.8, 0.1] as [number, number], zoom: 5.1, areas: ['All counties', 'Nairobi', 'Kisumu', 'Turkana', 'Mombasa'] },
  NG: { name: 'Nigeria', currency: 'NGN', admin: 'State', center: [8.7, 9.1] as [number, number], zoom: 5.3, areas: ['All states', 'Lagos', 'Kano', 'Borno', 'Rivers'] },
}

export const facilities: Record<CountryCode, Facility[]> = {
  KE: [
    { id: 'KE-001', name: 'Kenyatta National Hospital', type: 'National referral', area: 'Nairobi', city: 'Nairobi', coordinates: [36.807, -1.301], status: 'healthy', stock: 'Amoxicillin', days: 38, provenance: 'SIMULATED' },
    { id: 'KE-014', name: 'Kisumu County Referral Hospital', type: 'County hospital', area: 'Kisumu', city: 'Kisumu', coordinates: [34.762, -0.091], status: 'critical', stock: 'ORS sachets', days: 3, provenance: 'SIMULATED' },
    { id: 'KE-028', name: 'Lodwar County Referral Hospital', type: 'County hospital', area: 'Turkana', city: 'Lodwar', coordinates: [35.608, 3.119], status: 'watch', stock: 'Zinc tablets', days: 9, provenance: 'SIMULATED' },
    { id: 'KE-035', name: 'Mombasa County Hospital', type: 'County hospital', area: 'Mombasa', city: 'Mombasa', coordinates: [39.668, -4.043], status: 'critical', stock: 'Malaria RDTs', days: 4, provenance: 'SIMULATED' },
    { id: 'KE-042', name: 'Nakuru County Referral Hospital', type: 'County hospital', area: 'Nakuru', city: 'Nakuru', coordinates: [36.066, -0.303], status: 'healthy', stock: 'Oxytocin', days: 31, provenance: 'SIMULATED' },
    { id: 'KE-053', name: 'Garissa County Referral Hospital', type: 'County hospital', area: 'Garissa', city: 'Garissa', coordinates: [39.646, -0.453], status: 'watch', stock: 'IV fluids', days: 12, provenance: 'SIMULATED' },
    { id: 'KE-061', name: 'Eldoret Teaching & Referral Hospital', type: 'Teaching hospital', area: 'Uasin Gishu', city: 'Eldoret', coordinates: [35.269, 0.514], status: 'healthy', stock: 'Insulin', days: 26, provenance: 'SIMULATED' },
    { id: 'KE-074', name: 'Kakamega County General Hospital', type: 'County hospital', area: 'Kakamega', city: 'Kakamega', coordinates: [34.752, 0.282], status: 'watch', stock: 'Amoxicillin', days: 8, provenance: 'SIMULATED' },
    { id: 'KE-080', name: 'Machakos Level 5 Hospital', type: 'County hospital', area: 'Machakos', city: 'Machakos', coordinates: [37.263, -1.517], status: 'healthy', stock: 'ORS sachets', days: 22, provenance: 'SIMULATED' },
  ],
  NG: [
    { id: 'NG-001', name: 'Lagos University Teaching Hospital', type: 'Teaching hospital', area: 'Lagos', city: 'Lagos', coordinates: [3.359, 6.516], status: 'healthy', stock: 'Amoxicillin', days: 35, provenance: 'SIMULATED' },
    { id: 'NG-013', name: 'Aminu Kano Teaching Hospital', type: 'Teaching hospital', area: 'Kano', city: 'Kano', coordinates: [8.516, 12.003], status: 'critical', stock: 'Malaria RDTs', days: 4, provenance: 'SIMULATED' },
    { id: 'NG-025', name: 'Maiduguri Teaching Hospital', type: 'Teaching hospital', area: 'Borno', city: 'Maiduguri', coordinates: [13.15, 11.835], status: 'watch', stock: 'ORS sachets', days: 10, provenance: 'SIMULATED' },
    { id: 'NG-031', name: 'Rivers State University Teaching Hospital', type: 'Teaching hospital', area: 'Rivers', city: 'Port Harcourt', coordinates: [7.013, 4.815], status: 'critical', stock: 'Oxytocin', days: 3, provenance: 'SIMULATED' },
    { id: 'NG-044', name: 'University College Hospital Ibadan', type: 'Teaching hospital', area: 'Oyo', city: 'Ibadan', coordinates: [3.897, 7.402], status: 'healthy', stock: 'Zinc tablets', days: 29, provenance: 'SIMULATED' },
    { id: 'NG-057', name: 'Federal Medical Centre Jabi', type: 'Federal hospital', area: 'FCT', city: 'Abuja', coordinates: [7.408, 9.076], status: 'watch', stock: 'IV fluids', days: 11, provenance: 'SIMULATED' },
    { id: 'NG-064', name: 'University of Benin Teaching Hospital', type: 'Teaching hospital', area: 'Edo', city: 'Benin City', coordinates: [5.612, 6.39], status: 'healthy', stock: 'Insulin', days: 32, provenance: 'SIMULATED' },
  ],
}

export const trendData = [
  { week: '03 Jun', shortage: 21, expiry: 8 }, { week: '10 Jun', shortage: 19, expiry: 10 },
  { week: '17 Jun', shortage: 24, expiry: 7 }, { week: '24 Jun', shortage: 16, expiry: 12 },
  { week: '01 Jul', shortage: 18, expiry: 9 }, { week: '08 Jul', shortage: 13, expiry: 6 },
  { week: '15 Jul', shortage: 11, expiry: 5 },
]

export const inventoryRows = [
  { commodity: 'Amoxicillin 500mg', category: 'Antibiotic', facility: 'Kisumu County Referral', area: 'Kisumu', stock: 1240, days: 3, status: 'Critical', expiry: '18 Aug 2025' },
  { commodity: 'ORS sachets', category: 'Essential medicine', facility: 'Lodwar County Referral', area: 'Turkana', stock: 2860, days: 9, status: 'Watch', expiry: '02 Sep 2025' },
  { commodity: 'Malaria RDTs', category: 'Diagnostics', facility: 'Mombasa County Hospital', area: 'Mombasa', stock: 420, days: 4, status: 'Critical', expiry: '12 Dec 2025' },
  { commodity: 'Oxytocin 10 IU', category: 'Maternal health', facility: 'Nakuru County Referral', area: 'Nakuru', stock: 930, days: 31, status: 'Healthy', expiry: '21 Jan 2026' },
  { commodity: 'Zinc tablets 20mg', category: 'Essential medicine', facility: 'Garissa County Referral', area: 'Garissa', stock: 560, days: 12, status: 'Watch', expiry: '09 Nov 2025' },
  { commodity: 'Insulin 100 IU/ml', category: 'Chronic care', facility: 'Eldoret Teaching Hospital', area: 'Uasin Gishu', stock: 184, days: 26, status: 'Healthy', expiry: '03 Mar 2026' },
]

export const forecastCommoditySamples = [
  { code: 'RDT', name: 'Rapid diagnostic kits', unit: 'kits', quantity: 428, dailyDemand: 15, growth: 0.18, uncertainty: 0.24 },
  { code: 'ORS', name: 'Oral rehydration sachets', unit: 'sachets', quantity: 2190, dailyDemand: 64, growth: 0.11, uncertainty: 0.19 },
  { code: 'GLOVES', name: 'Examination gloves', unit: 'pairs', quantity: 3240, dailyDemand: 108, growth: 0.04, uncertainty: 0.14 },
  { code: 'DRESSING', name: 'Wound dressing packs', unit: 'packs', quantity: 390, dailyDemand: 12, growth: 0.08, uncertainty: 0.21 },
  { code: 'AMOX', name: 'Amoxicillin 500 mg capsules', unit: 'capsules', quantity: 2860, dailyDemand: 82, growth: 0.13, uncertainty: 0.17 },
  { code: 'ZINC', name: 'Zinc sulfate 20 mg tablets', unit: 'tablets', quantity: 980, dailyDemand: 31, growth: 0.05, uncertainty: 0.16 },
  { code: 'PARA', name: 'Paracetamol 500 mg tablets', unit: 'tablets', quantity: 4620, dailyDemand: 148, growth: 0.03, uncertainty: 0.13 },
  { code: 'IVF', name: 'Sodium chloride 0.9% 500 ml', unit: 'bags', quantity: 510, dailyDemand: 17, growth: 0.1, uncertainty: 0.2 },
  { code: 'OXY', name: 'Oxytocin 10 IU injection', unit: 'vials', quantity: 216, dailyDemand: 7, growth: 0.02, uncertainty: 0.22 },
]
