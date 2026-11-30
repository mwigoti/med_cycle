import { useEffect, useMemo, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Activity, AlertTriangle, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, Boxes, Building2, Check, ChevronDown, ChevronLeft, ChevronRight, CircleHelp, Clock3, Download, FileChartColumn, Filter, Globe2, Layers3, Leaf, Map, Menu, MoreHorizontal, PackageCheck, Search, Settings2, ShieldAlert, SlidersHorizontal, Sparkles, Truck, X } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import MapView from './MapView'
import { countryConfig, facilities, forecastCommoditySamples, inventoryRows, trendData, type CountryCode } from './data'
import { apiMode, ApiError, createDemandForecast, createRouteAssessment, dashboard, demandForecast, demandForecastRun, geographicLayer, hasAccessToken, inventory, routeAssessment, signIn, signOut, sustainability, sustainabilityTrends, surveillanceSignals, type DashboardResponse, type ForecastPoint, type ForecastRun, type GeoJSONResponse, type InventoryRecord, type RouteAssessment, type SustainabilitySummary, type SustainabilityTrend, type SurveillanceSignal } from './api'

function downloadCsv(filename: string, records: object[]) {
  const rows = records as Record<string, string | number>[]
  const columns = [...new Set(rows.flatMap((record) => Object.keys(record)))]
  const csv = [columns.join(','), ...rows.map((record) => columns.map((column) => `"${String(record[column] ?? '').replaceAll('"', '""')}"`).join(','))].join('\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}

const navGroups = [
  { title: 'OVERVIEW', items: [{ label: 'Executive overview', path: '/app/overview', icon: Activity }, { label: 'Geospatial intelligence', path: '/app/geospatial', icon: Map }, { label: 'Alerts', path: '/app/alerts', icon: Bell }] },
  { title: 'RESOURCE INTELLIGENCE', items: [{ label: 'Inventory monitoring', path: '/app/inventory', icon: Boxes }, { label: 'Expiry & waste', path: '/app/expiry', icon: Clock3 }, { label: 'Demand forecasting', path: '/app/forecasting', icon: FileChartColumn }, { label: 'Facility prioritisation', path: '/app/prioritisation', icon: ShieldAlert }] },
  { title: 'OPERATIONS', items: [{ label: 'Resource optimisation', path: '/app/optimisation', icon: Sparkles }, { label: 'Redistribution planning', path: '/app/transfers', icon: Truck }, { label: 'Climate & logistics', path: '/app/logistics', icon: Globe2 }] },
  { title: 'ANALYTICS', items: [{ label: 'Outbreak intelligence', path: '/app/outbreaks', icon: Activity }, { label: 'What-if simulation', path: '/app/simulation', icon: SlidersHorizontal }, { label: 'Sustainability & impact', path: '/app/sustainability', icon: Leaf }] },
  { title: 'ADMINISTRATION', items: [{ label: 'Healthcare facilities', path: '/app/facilities', icon: Building2 }, { label: 'Data quality', path: '/app/data-quality', icon: Check }, { label: 'Settings', path: '/app/settings', icon: Settings2 }] },
]

function Brand({ light = false }: { light?: boolean }) {
  return <div className={`brand ${light ? 'brand-light' : ''}`}><span className="brand-mark"><span /><span /><span /><span /></span><span>medcycle</span></div>
}

function DemoAssistant() {
  const [open, setOpen] = useState(false)
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const reply = (prompt: string) => {
    const lower = prompt.toLowerCase()
    if (lower.includes('priorit')) return 'Priority combines shortage severity, demand signals and reporting freshness. Review the evidence quality before acting.'
    if (lower.includes('expir')) return 'Batches inside the selected expiry window need review. Check remaining shelf life, traceability, storage compatibility and receiving facility demand before considering redistribution.'
    if (lower.includes('flood') || lower.includes('road')) return 'A route disruption can extend travel time and change the feasible receiving area. Route and flood assessments depend on configured network data.'
    if (lower.includes('shortage')) return 'Critical shortage signals use the current stock and demand inputs. Check them against the latest facility report.'
    return 'I can explain the signals and assumptions shown here. Ask about critical shortages, priority factors, expiry risk or road disruption.'
  }
  const ask = (text = question) => {
    if (!text.trim()) return
    setAnswer(reply(text))
    setQuestion('')
  }
  return <div className="assistant-widget"><button className="assistant-launcher" onClick={() => setOpen(!open)} aria-label={open ? 'Close assistant' : 'Open assistant'}>{open ? <X size={17} /> : <Sparkles size={17} />}<span>{open ? 'Close' : 'Ask MedCycle'}</span></button>{open && <section className="assistant-panel" aria-label="MedCycle assistant"><div className="assistant-head"><span className="assistant-avatar"><Sparkles size={15} /></span><div><b>MedCycle assistant</b><small>EXPLANATORY ONLY</small></div><button onClick={() => setOpen(false)} aria-label="Close assistant"><X size={15} /></button></div><div className="assistant-body"><div className="assistant-intro">I can help explain the signals and assumptions in this workspace. I do not approve or execute transfers.</div>{answer && <div className="assistant-answer"><b>EXPLANATION</b><p>{answer}</p></div>}<div className="assistant-prompts">{['Which facilities have critical shortages?', 'Why is a facility prioritised?', 'Which commodities may expire soon?', 'What if the access road floods?'].map((prompt) => <button key={prompt} onClick={() => ask(prompt)}>{prompt}<ArrowRight size={12} /></button>)}</div></div><form className="assistant-input" onSubmit={(event) => { event.preventDefault(); ask() }}><input value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about a signal…" aria-label="Ask the MedCycle assistant" /><button aria-label="Send question"><ArrowRight size={15} /></button></form></section>}</div>
}

function Landing() {
  const [country, setCountry] = useState<CountryCode>('KE')
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)
  const goApp = () => navigate('/app/overview')
  return <div className="landing">
    <header className="public-nav"><Link to="/" aria-label="MedCycle home"><Brand /></Link><button className="mobile-menu" onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle navigation">{menuOpen ? <X size={20} /> : <Menu size={20} />}</button><nav className={menuOpen ? 'nav-links open' : 'nav-links'}><a href="#platform">Platform</a><a href="#how">How it works</a><a href="#impact">Impact</a><a href="#countries">Countries</a></nav><div className="nav-actions"><button className="text-button" onClick={goApp}>Sign in</button><button className="button button-dark button-sm" onClick={goApp}>Explore platform <ArrowRight size={15} /></button></div></header>
    <main>
      <section className="hero-section">
        <div className="hero-copy"><div className="eyebrow"><span className="eyebrow-dot" /> HEALTH RESOURCE INTELLIGENCE</div><h1>The right resource.<br /><em>The right place.</em><br />The right time.</h1><p>Healthcare resources are limited. Their movement should be intelligent. Connect supply, demand and geography so every resource can go further.</p><div className="hero-actions"><button className="button button-primary" onClick={goApp}>Explore MedCycle <ArrowRight size={16} /></button><a className="button button-outline" href="#how">See how it works <ArrowRight size={15} /></a></div><div className="hero-promise"><span><Check size={14} /> Less waste</span><i /><span><Check size={14} /> Better access</span><i /><span><Check size={14} /> Stronger systems</span></div></div>
        <div className="hero-visual"><div className="hero-map-wrap"><MapView country={country} compact activeLayer="Facility status" /><div className="map-topline"><div><span className="live-indicator" /> Resource overview</div><button className="map-control" onClick={() => setCountry(country === 'KE' ? 'NG' : 'KE')}>{countryConfig[country].name}<ChevronDown size={13} /></button></div><div className="map-callout"><div className="callout-icon"><PackageCheck size={17} /></div><div><strong>Redistribution opportunity</strong><small>Surplus within 48 km of need</small></div><span className="callout-arrow"><ArrowUpRight size={14} /></span></div><div className="map-legend"><span><i className="dot critical" /> Critical</span><span><i className="dot watch" /> Watch</span><span><i className="dot healthy" /> Healthy</span></div><div className="map-credit">Facility locations · OpenStreetMap</div></div><div className="hero-note"><span className="note-line" /><span>One connected view of need and supply</span></div></div>
      </section>
      <section className="trust-strip"><div className="trust-label">DESIGNED FOR HEALTH SYSTEMS</div><div className="trust-item"><Globe2 size={16} /> National planning</div><div className="trust-item"><Boxes size={16} /> Supply operations</div><div className="trust-item"><Activity size={16} /> Public health response</div><div className="trust-item"><Leaf size={16} /> Sustainable impact</div></section>
      <section className="problem-section section-pad" id="platform"><div className="section-kicker">THE CHALLENGE</div><div className="problem-head"><h2>Somewhere, there is a shortage.<br /><span>Somewhere else, there is surplus.</span></h2><p>When information sits in silos, good resources can expire while patients wait. The distance between those two realities is where MedCycle works.</p></div><div className="problem-grid"><article><div className="problem-index">01 / WASTE</div><div className="problem-symbol"><Clock3 size={22} /></div><h3>Time runs out</h3><p>Resources expire before they reach the people who need them.</p></article><article><div className="problem-index">02 / DEMAND</div><div className="problem-symbol"><Activity size={22} /></div><h3>Needs keep moving</h3><p>Demand can shift faster than supply plans can respond.</p></article><article><div className="problem-index">03 / DISTANCE</div><div className="problem-symbol"><Map size={22} /></div><h3>Distance adds risk</h3><p>Roads, weather and geography shape every delivery.</p></article></div><div className="problem-close"><span className="short-rule" />These are connected problems. They need a connected view.</div></section>
      <section className="solution-section section-pad" id="how"><div className="section-kicker">THE MEDCYCLE APPROACH</div><div className="solution-header"><h2>From scattered information<br />to <span>smarter movement.</span></h2><p>One decision workspace for the full resource journey, from seeing need to measuring what changed.</p></div><div className="steps"><div className="step"><div className="step-top"><span>01</span><span className="step-symbol"><Layers3 size={18} /></span></div><h3>Connect</h3><p>Bring facility, stock and geographic data into view.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>02</span><span className="step-symbol"><Search size={18} /></span></div><h3>Understand</h3><p>See shortage, surplus, expiry and changing demand.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>03</span><span className="step-symbol"><ShieldAlert size={18} /></span></div><h3>Prioritise</h3><p>Make urgency and evidence easier to compare.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>04</span><span className="step-symbol"><Truck size={18} /></span></div><h3>Optimise</h3><p>Explore safe, feasible redistribution options.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>05</span><span className="step-symbol"><Leaf size={18} /></span></div><h3>Measure</h3><p>Track recovery, waste prevention and impact.</p></div></div></section>
      <section className="geo-section section-pad"><div className="geo-copy"><div className="section-kicker">GEOGRAPHIC INTELLIGENCE</div><h2>Healthcare need<br />has a <span>geography.</span></h2><p>A shortage is never just a number. It is a facility, a route, a community and a window of time. See them together to make the next move clearer.</p><ul><li><Check size={15} /> Facility status, at a glance</li><li><Check size={15} /> Surplus and shortage in context</li><li><Check size={15} /> Routes shaped by access and distance</li></ul><button className="button button-outline" onClick={goApp}>Explore the map <ArrowRight size={15} /></button></div><div className="geo-map"><MapView country={country} activeLayer="Shortage risk" /><div className="geo-map-tag"><span className="eyebrow-dot" /> FACILITY COVERAGE · {countryConfig[country].name.toUpperCase()}</div><div className="geo-map-data">Facility locations <span>OpenStreetMap</span></div></div></section>
      <section className="country-section section-pad" id="countries"><div className="section-kicker">STARTING WITH TWO CONTEXTS</div><div className="country-head"><h2>Different health systems.<br /><span>One shared purpose.</span></h2><p>Local structures matter. MedCycle is designed to respect how each system is organised, while bringing a consistent view of resource movement.</p></div><div className="country-cards"><article className="country-card"><div className="country-meta"><span>01 — EAST AFRICA</span><span className="country-code">KE</span></div><h3>Kenya</h3><div className="country-details"><span><b>Administrative view</b>County → sub-county → ward</span><span><b>Currency</b>Kenyan Shilling (KES)</span><span><b>Data context</b>Facility registry records</span></div><button className="country-link" onClick={() => { setCountry('KE'); goApp() }}>Explore Kenya view <ArrowRight size={15} /></button><span className="country-contour contour-ke">KE</span></article><article className="country-card country-card-ng"><div className="country-meta"><span>02 — WEST AFRICA</span><span className="country-code">NG</span></div><h3>Nigeria</h3><div className="country-details"><span><b>Administrative view</b>State → LGA → ward</span><span><b>Currency</b>Nigerian Naira (NGN)</span><span><b>Data context</b>Facility registry records</span></div><button className="country-link" onClick={() => { setCountry('NG'); goApp() }}>Explore Nigeria view <ArrowRight size={15} /></button><span className="country-contour contour-ng">NG</span></article></div><p className="disclaimer-line">Administrative and source information is provided for context.</p></section>
      <section className="impact-section section-pad" id="impact"><div className="impact-left"><div className="section-kicker">POTENTIAL, MADE VISIBLE</div><h2>Make every<br />resource <span>count.</span></h2><p>Better information can make better movement possible. Track the signals that matter to operations and communities.</p><button className="button button-light" onClick={goApp}>See the platform <ArrowRight size={15} /></button></div><div className="impact-grid"><div className="impact-stat"><span>01 / RECOVERY</span><strong>2,480</strong><small>units potentially reallocated</small></div><div className="impact-stat"><span>02 / EXPIRY RISK</span><strong>−18%</strong><small>modelled risk reduction</small></div><div className="impact-stat"><span>03 / RESPONSE</span><strong>4.2 <i>days</i></strong><small>median response window</small></div><div className="impact-stat"><span>04 / TRANSPORT</span><strong>−12%</strong><small>estimated route burden</small></div><div className="impact-note">Modelled estimates · Confirm outcomes from completed records</div></div></section>
      <section className="closing-cta"><div className="cta-mark"><Brand /></div><div><div className="section-kicker">A BETTER WAY TO MOVE WHAT MATTERS</div><h2>Resources should not go to waste<br />while needs go unmet.</h2></div><button className="button button-dark" onClick={goApp}>Explore the platform <ArrowRight size={16} /></button></section>
    </main>
    <footer className="footer"><Brand /><div className="footer-links"><a href="#platform">Platform</a><a href="#countries">Countries</a><a href="#how">How it works</a><a href="#impact">Impact</a><a href="mailto:hello@medcycle.example">Contact</a></div><div className="footer-bottom"><span>© 2025 MedCycle · A demonstration platform</span><span>Designed for better resource movement</span></div></footer>
  </div>
}

function AppShell({ country, setCountry, children }: { country: CountryCode; setCountry: (country: CountryCode) => void; children: React.ReactNode }) {
  const location = useLocation()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [loginOpen, setLoginOpen] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loginError, setLoginError] = useState('')
  const [loginBusy, setLoginBusy] = useState(false)
  const current = navGroups.flatMap((g) => g.items).find((item) => item.path === location.pathname)
  useEffect(() => {
    const openLogin = () => setLoginOpen(true)
    window.addEventListener('medcycle:auth-required', openLogin)
    return () => window.removeEventListener('medcycle:auth-required', openLogin)
  }, [])
  return <div className="app-shell">
    <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}><Link to="/" className="sidebar-brand"><Brand /></Link><div className="workspace-switch"><span className="workspace-avatar">MC</span><span><b>MedCycle workspace</b><small>Country operations</small></span><ChevronDown size={14} /></div><nav className="side-navigation">{navGroups.map((group) => <div key={group.title} className="nav-group"><div className="nav-group-title">{group.title}</div>{group.items.map((item) => <NavLink key={item.path} to={item.path} onClick={() => setSidebarOpen(false)} className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}><item.icon size={16} strokeWidth={1.8} /><span>{item.label}</span></NavLink>)}</div>)}</nav><div className="sidebar-bottom"><div className="data-health"><span className="data-health-icon"><Activity size={15} /></span><div><b>Data health</b><small>Updated 2h ago</small></div><span className="health-dot" /></div><button className="side-link"><CircleHelp size={16} /><span>Help & guidance</span></button><button className="side-profile"><span className="profile-avatar">AM</span><span><b>Alex Morgan</b><small>System planner</small></span><MoreHorizontal size={18} /></button></div></aside>
    {sidebarOpen && <button className="mobile-scrim" onClick={() => setSidebarOpen(false)} aria-label="Close menu" />}
    <div className="app-main"><header className="app-topbar"><button className="sidebar-toggle" onClick={() => setSidebarOpen(true)} aria-label="Open navigation"><Menu size={19} /></button><div className="breadcrumbs"><Link to="/">MedCycle</Link><ChevronRight size={13} /><span>{current?.label ?? 'Executive overview'}</span></div><div className="topbar-actions"><button className="top-search" onClick={() => setSearchOpen(!searchOpen)}><Search size={15} /><span>Search anything</span><kbd>⌘ K</kbd></button><label className="select-wrap country-select"><Globe2 size={15} /><select value={country} onChange={(e) => setCountry(e.target.value as CountryCode)} aria-label="Country selection"><option value="KE">Kenya</option><option value="NG">Nigeria</option></select><ChevronDown size={13} /></label>{apiMode === 'live' && <button className="button button-outline button-sm" onClick={() => { if (hasAccessToken()) { signOut(); window.location.reload() } else setLoginOpen(true) }}>{hasAccessToken() ? 'Sign out' : 'Sign in'}</button>}<button className="icon-button notification-button" aria-label="Notifications"><Bell size={17} /><i /></button></div></header>{searchOpen && <div className="search-overlay"><Search size={17} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search facilities, commodities, or modules" autoFocus /><button onClick={() => setSearchOpen(false)}><X size={17} /></button><div className="search-hint">Search across facilities, commodities, and modules.</div></div>}<div className="app-content">{children}</div><DemoAssistant />{loginOpen && <div className="login-scrim" role="presentation" onClick={() => setLoginOpen(false)}><section className="login-panel" role="dialog" aria-modal="true" aria-labelledby="login-title" onClick={(event) => event.stopPropagation()}><button className="login-close" aria-label="Close sign in" onClick={() => setLoginOpen(false)}><X size={17} /></button><div className="section-kicker">AUTHORISED WORKSPACE</div><h2 id="login-title">Sign in to MedCycle</h2><p>Your account permissions determine which country data you can access.</p><form onSubmit={async (event) => { event.preventDefault(); setLoginError(''); setLoginBusy(true); try { await signIn(username, password); window.location.reload() } catch (reason) { setLoginError(reason instanceof Error ? reason.message : 'Sign-in failed.') } finally { setLoginBusy(false) } }}><label>Username<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required /></label><label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>{loginError && <div className="request-state error-state" role="alert">{loginError}</div>}<button className="button button-primary" type="submit" disabled={loginBusy}>{loginBusy ? 'Signing in…' : 'Sign in'}</button></form></section></div>}</div>
  </div>
}

function PageHeader({ title, subtitle, country, action, updatedAt }: { title: string; subtitle: string; country: CountryCode; action?: React.ReactNode; updatedAt?: string | null }) {
  const stale = updatedAt ? Date.now() - new Date(updatedAt).getTime() > 24 * 60 * 60 * 1000 : false
  const updated = updatedAt ? new Date(updatedAt).toLocaleString() : apiMode === 'mock' ? 'Illustrative demo data' : 'Update time unavailable'
  return <div className="page-heading"><div><div className="page-eyebrow">{countryConfig[country].name.toUpperCase()} · {apiMode === 'mock' ? 'DEMO WORKSPACE' : 'LIVE API'}</div><h1>{title}</h1><p>{subtitle}</p></div><div className="page-heading-actions"><span className="freshness" title={updatedAt ?? undefined}><span className={`health-dot ${stale ? 'stale-dot' : ''}`} />{stale ? 'Stale data · ' : ''}{updated}</span>{action ?? <button className="button button-outline button-sm" onClick={() => downloadCsv('medcycle-facilities.csv', facilities[country].map((f) => ({ id: f.id, name: f.name, type: f.type, area: f.area, stock_signal: f.stock, days_of_stock: f.days, status: f.status, provenance: f.provenance })))}><Download size={14} /> Export report</button>}</div></div>
}

function Kpi({ label, value, detail, trend, icon: Icon, color = 'teal' }: { label: string; value: string; detail: string; trend?: string; icon: typeof Activity; color?: string }) {
  return <article className="kpi-card"><div className="kpi-top"><span>{label}<button className="tip" title="Review source and freshness details before operational decisions."><CircleHelp size={13} /></button></span><span className={`kpi-icon ${color}`}><Icon size={17} /></span></div><div className="kpi-value">{value}</div><div className="kpi-foot"><span className="kpi-detail">{detail}</span>{trend && <span className="kpi-trend"><ArrowDownRight size={13} /> {trend}</span>}</div></article>
}

function Overview({ country }: { country: CountryCode }) {
  const [layer, setLayer] = useState('Facility status')
  const [selected, setSelected] = useState<string | null>(null)
  const [summary, setSummary] = useState<DashboardResponse | null>(null)
  const [facilityData, setFacilityData] = useState<GeoJSONResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    Promise.allSettled([dashboard(country), geographicLayer(country, 'facilities')]).then((results) => {
      if (!active) return
      const [dashboardResult, mapResult] = results
      if (dashboardResult.status === 'fulfilled') setSummary(dashboardResult.value)
      else setError(dashboardResult.reason instanceof ApiError ? dashboardResult.reason : new ApiError('Dashboard data could not be loaded.', 0))
      if (mapResult.status === 'fulfilled') setFacilityData(mapResult.value)
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [country])
  const fallback = facilities[country]
  const rows = facilityData?.features.map((feature) => ({
    id: String(feature.properties.id ?? ''), name: String(feature.properties.name ?? feature.properties.facility ?? 'Facility'),
    area: String(feature.properties.area ?? ''), type: 'Healthcare facility', stock: String(feature.properties.commodity ?? 'Inventory'),
    days: Number(feature.properties.daysOfStock ?? 0), status: String(feature.properties.status ?? 'UNKNOWN').toLowerCase(),
  })) ?? fallback
  const critical = rows.filter((facility) => facility.status === 'critical' || facility.status === 'out_of_stock')
  const label = countryConfig[country].name
  const data = summary?.data
  const trend = data?.inventoryTrend.length ? data.inventoryTrend.map((point) => ({ week: point.period, shortage: point.observations ?? point.quantity, expiry: 0 })) : apiMode === 'mock' ? trendData : []
  const sustainabilityQuantity = data?.sustainability.completed_transfer_quantity ?? data?.sustainability.verified_waste_prevented_quantity
  const errorMessage = error?.permissionDenied ? 'Your account needs an authorised role grant to view this country’s dashboard.' : error?.message
  return <><PageHeader title="Healthcare resource overview" subtitle="A geographic view of supply, demand and operational priorities." country={country} updatedAt={summary?.metadata.lastUpdated} action={<div className="header-controls"><button className="button button-outline button-sm"><span className="date-range">Last 30 days</span><ChevronDown size={13} /></button><button className="button button-dark button-sm" onClick={() => downloadCsv(`medcycle-${country.toLowerCase()}-facilities.csv`, rows.map((f) => ({ id: f.id, name: f.name, area: f.area, stock_signal: f.stock, days_of_stock: f.days, status: f.status })))}><Download size={14} /> Export</button></div>} />
    {loading && <div className="request-state" role="status">Loading dashboard data…</div>}
    {errorMessage && <div className={`request-state ${error?.permissionDenied ? 'permission-state' : 'error-state'}`} role="alert">{errorMessage}</div>}
    {!loading && !error && data && data.facilitiesMonitored === 0 && <div className="request-state" role="status">No facility data is available for this country.</div>}
    <div className="kpi-grid"><Kpi label="Facilities monitored" value={loading ? '—' : (data?.facilitiesMonitored ?? facilityData?.pagination?.total ?? rows.length).toLocaleString()} detail="Across permitted reporting areas" icon={Building2} /><Kpi label="Critical shortages" value={loading || data?.criticalShortageFacilities == null ? '—' : data.criticalShortageFacilities.toLocaleString()} detail="Facilities with critical stock status" trend={apiMode === 'mock' ? '−12%' : undefined} icon={AlertTriangle} color="amber" /><Kpi label="Inventory at expiry risk" value={loading || data?.expiryRiskBatches == null ? '—' : data.expiryRiskBatches.toLocaleString()} detail="Batches within the next 90 days" icon={Clock3} color="red" /><Kpi label="Redistribution opportunities" value={loading || data?.eligibleRedistributionOpportunities == null ? '—' : data.eligibleRedistributionOpportunities.toLocaleString()} detail="Eligible model recommendations" icon={PackageCheck} color="blue" /><Kpi label="Resources recovered" value={loading || sustainabilityQuantity == null ? '—' : Number(sustainabilityQuantity).toLocaleString()} detail="Completed or verified quantity; see provenance" icon={Boxes} color="green" /></div>
    <div className="dashboard-grid"><section className="panel map-panel"><div className="panel-heading"><div><h2>Geographic overview</h2><p>{label} · Facility status and resource signals</p></div><div className="map-actions"><button className="icon-button" title="Map filters"><Filter size={15} /></button><button className="icon-button" title="Map options"><MoreHorizontal size={18} /></button></div></div><div className="map-layerbar">{['Facility status', 'Shortage risk', 'Surplus available'].map((item) => <button key={item} className={layer === item ? 'layer-chip active' : 'layer-chip'} onClick={() => setLayer(item)}>{item === 'Facility status' ? <Map size={13} /> : item === 'Shortage risk' ? <AlertTriangle size={13} /> : <PackageCheck size={13} />}{item}</button>)}<span className="layers-control"><Layers3 size={14} /> Facility layer</span></div><div className="dashboard-map"><MapView country={country} activeLayer={layer} onFacility={setSelected} />{selected && <div className="facility-popover"><button className="close-popover" onClick={() => setSelected(null)}><X size={13} /></button><small>FACILITY</small><b>{selected}</b><span>Open facility details</span></div>}</div><div className="map-footer"><span><i className="dot critical" /> {critical.length} critical</span><span><i className="dot watch" /> {rows.filter((f) => f.status === 'watch').length} watch</span><span><i className="dot healthy" /> {rows.filter((f) => f.status === 'healthy').length} healthy</span><Link to="/app/geospatial">Open geospatial view <ArrowRight size={13} /></Link></div></section>
      <section className="panel alerts-panel"><div className="panel-heading"><div><h2>Needs attention</h2><p>Recent operational activity</p></div><Link className="subtle-link" to="/app/alerts">View all <ArrowRight size={13} /></Link></div><div className="alert-list">{(data?.recentActivity ?? []).slice(0, 3).map((event, index) => <div className={`alert-item ${index === 0 ? 'alert-critical' : index === 1 ? 'alert-warn' : 'alert-info'}`} key={event.id}><span className="alert-icon">{event.type === 'transfer' ? <Truck size={15} /> : event.type === 'expiry' ? <Clock3 size={15} /> : <Activity size={15} />}</span><div><b>{event.action}</b><p>{event.description.replace(/^\[DEMO\]\s*/i, '')}</p><span className="alert-time">{new Date(event.timestamp).toLocaleString()}</span></div><ChevronRight size={16} /></div>)}{!loading && !error && !data?.recentActivity.length && <div className="empty-state">No recent operational activity.</div>}</div><Link className="alert-footer" to="/app/prioritisation">Review priority queue <ArrowRight size={14} /></Link></section></div>
    <div className="lower-grid"><section className="panel chart-panel"><div className="panel-heading"><div><h2>Inventory reporting trend</h2><p>Snapshot observations by date; quantities remain grouped by unit</p></div><button className="period-select">Last 7 periods <ChevronDown size={12} /></button></div><div className="chart-legend"><span><i className="legend-line teal-line" /> Stock snapshot records</span></div><div className="chart-area"><ResponsiveContainer width="100%" height="100%"><AreaChart data={trend} margin={{ top: 8, right: 8, left: -22, bottom: 0 }}><defs><linearGradient id="shortageFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#087f8c" stopOpacity={0.12} /><stop offset="100%" stopColor="#087f8c" stopOpacity={0} /></linearGradient></defs><CartesianGrid stroke="#e8edef" vertical={false} /><XAxis dataKey="week" tickLine={false} axisLine={false} tick={{ fill: '#84919a', fontSize: 10 }} dy={8} /><YAxis tickLine={false} axisLine={false} tick={{ fill: '#84919a', fontSize: 10 }} /><Tooltip contentStyle={{ border: '1px solid #e3e9e9', borderRadius: 6, fontSize: 12, boxShadow: 'none' }} /><Area type="monotone" dataKey="shortage" name="Snapshot records" stroke="#087f8c" strokeWidth={2} fill="url(#shortageFill)" /></AreaChart></ResponsiveContainer>{!loading && trend.length === 0 && <div className="empty-state">No trend data for the selected period.</div>}</div></section>
    <section className="panel facilities-panel"><div className="panel-heading"><div><h2>Facilities to review</h2><p>Ranked by current stock signals · {label}</p></div><Link className="subtle-link" to="/app/facilities">All facilities <ArrowRight size={13} /></Link></div><div className="compact-table"><div className="table-head"><span>FACILITY</span><span>STATUS</span><span>STOCK</span></div>{rows.slice(0, 4).map((f) => <div className="facility-row" key={f.id}><span className="facility-avatar"><Building2 size={14} /></span><span className="facility-name"><b>{f.name}</b><small>{f.area} · {f.type}</small></span><span className={`status-pill ${f.status.toLowerCase()}`}>{f.status.replaceAll('_', ' ')}</span><span className="stock-value">{Number.isFinite(f.days) ? `${f.days}d` : '—'}</span></div>)}{!loading && rows.length === 0 && <div className="empty-state">No facilities are available to review.</div>}</div></section></div>
    <div className="bottom-note"><span><ShieldAlert size={14} /> Review source data and local protocols before acting.</span><button onClick={() => window.alert(summary?.metadata.provenance ?? 'Data provenance is not available.')}>Data provenance <ArrowRight size={12} /></button></div>
  </>
}

const moduleContent: Record<string, { title: string; subtitle: string; section: string; description: string }> = {
  '/app/geospatial': { title: 'Geospatial intelligence', subtitle: 'Explore facility signals, areas of need and movement constraints.', section: 'Facility distribution', description: 'Select a facility to review its current simulated resource signals.' },
  '/app/alerts': { title: 'Alerts & priorities', subtitle: 'Review signals that may require operational attention.', section: 'Priority queue', description: 'Signals are simulated and should be reviewed against local reporting.' },
  '/app/inventory': { title: 'Inventory monitoring', subtitle: 'Track stock position, consumption and batch-level availability.', section: 'Commodity inventory', description: 'Search and review facility inventory records.' },
  '/app/expiry': { title: 'Expiry & waste prevention', subtitle: 'Identify at-risk batches early and explore FEFO-aware options.', section: 'Batches approaching expiry', description: 'Potential expiry is an estimate based on simulated batch records.' },
  '/app/forecasting': { title: 'Demand forecasting', subtitle: 'Compare recorded consumption with a modelled demand outlook.', section: 'Demand outlook', description: 'Forecast values include uncertainty and should be reviewed with their input quality.' },
  '/app/prioritisation': { title: 'Facility prioritisation', subtitle: 'Understand the factors behind urgency and operational readiness.', section: 'Facilities by priority', description: 'Illustrative GHRPI scores require expert validation.' },
  '/app/optimisation': { title: 'Resource optimisation', subtitle: 'Explore safe, explainable redistribution opportunities.', section: 'Potential matches', description: 'Recommendations are simulated and require authorised review.' },
  '/app/transfers': { title: 'Redistribution planning', subtitle: 'Track proposed, approved and completed resource movements.', section: 'Transfer activity', description: 'All transfer records shown are demonstration data.' },
  '/app/logistics': { title: 'Climate & logistics', subtitle: 'Understand route access, travel constraints and disruption exposure.', section: 'Route accessibility', description: 'Environmental and route signals are illustrative, not live alerts.' },
  '/app/outbreaks': { title: 'Outbreak intelligence', subtitle: 'Review verified reporting signals alongside contextual indicators.', section: 'Surveillance signals', description: 'Environmental conditions alone are not evidence of an outbreak.' },
  '/app/simulation': { title: 'What-if simulation', subtitle: 'Explore how operational disruptions could change resource needs.', section: 'Scenario workspace', description: 'Scenario outputs are simulated and should not be treated as predictions.' },
  '/app/sustainability': { title: 'Sustainability & impact', subtitle: 'Track potential resource recovery and modelled transport impact.', section: 'Impact signals', description: 'Estimates are modelled; verified outcomes require confirmed transfer records.' },
  '/app/facilities': { title: 'Healthcare facilities', subtitle: 'Browse facility records and reporting context.', section: 'Facility directory', description: 'Facility names and records are simulated for this demonstration.' },
  '/app/data-quality': { title: 'Data sources & quality', subtitle: 'Understand freshness, provenance and reporting completeness.', section: 'Data quality overview', description: 'No live source connections are configured.' },
  '/app/settings': { title: 'Workspace settings', subtitle: 'Review country context and demonstration preferences.', section: 'Country configuration', description: 'Country structures and settings are illustrative.' },
}

type TableRecord = { commodity: string; category: string; facility: string; area: string; stock: number; days: number; status: string; expiry: string }

function toTableStatus(value: string) {
  const normalized = value.toLowerCase().replaceAll('_', ' ')
  return normalized.replace(/\b\w/g, (character) => character.toUpperCase())
}

function displayCommodity(value: string) {
  return value.replace(/^\[DEMO\]\s*/i, '')
}

function DemandForecastSection({ country }: { country: CountryCode }) {
  const [facilitiesAvailable, setFacilitiesAvailable] = useState<Array<{ id: string; name: string; area: string }>>([])
  const [inventoryAvailable, setInventoryAvailable] = useState<InventoryRecord[]>([])
  const [selectedFacility, setSelectedFacility] = useState('')
  const [selectedCommodity, setSelectedCommodity] = useState('')
  const [horizonDays, setHorizonDays] = useState(30)
  const [points, setPoints] = useState<ForecastPoint[]>([])
  const [run, setRun] = useState<ForecastRun | null>(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  const mockMode = apiMode === 'mock'
  const mockFacility = facilities[country].find((facility) => facility.id === selectedFacility) ?? facilities[country][0]
  const selectedMockCatalog = forecastCommoditySamples.find((item) => item.code === selectedCommodity) ?? forecastCommoditySamples[0]
  const facilitySeed = (mockFacility?.id.split('').reduce((total, character) => total + character.charCodeAt(0), 0) ?? 0) % 37
  const commoditySeed = forecastCommoditySamples.findIndex((item) => item.code === selectedMockCatalog.code)
  const mockInput = {
    quantity: selectedMockCatalog.quantity + facilitySeed * 13 + commoditySeed * 29,
    dailyDemand: selectedMockCatalog.dailyDemand * (0.82 + ((facilitySeed + commoditySeed * 9) % 36) / 100),
    growth: selectedMockCatalog.growth + ((facilitySeed + commoditySeed * 3) % 7) / 100,
    uncertainty: selectedMockCatalog.uncertainty,
  }
  const optionsForFacility = inventoryAvailable.filter((row) => row.facilityId === selectedFacility && row.commodity.id)

  useEffect(() => {
    let active = true
    setFacilitiesAvailable([]); setInventoryAvailable([]); setPoints([]); setRun(null); setError(null); setUpdatedAt(null); setLoading(true)
    if (mockMode) {
      setFacilitiesAvailable(facilities[country].map((facility) => ({ id: facility.id, name: facility.name, area: facility.area })))
      setSelectedFacility(facilities[country][0]?.id ?? '')
      setSelectedCommodity(forecastCommoditySamples[0]?.code ?? '')
      setLoading(false)
      return () => { active = false }
    }
    setSelectedFacility(''); setSelectedCommodity('')
    if (!hasAccessToken()) { setLoading(false); return () => { active = false } }
    Promise.all([geographicLayer(country, 'facilities', { limit: 500 }), inventory(country, false, 1)]).then(([facilityData, batches]) => {
      if (!active) return
      setFacilitiesAvailable(facilityData.features.filter((feature) => feature.properties.id && feature.properties.name).map((feature) => ({
        id: String(feature.properties.id), name: String(feature.properties.name), area: String(feature.properties.area ?? ''),
      })))
      setInventoryAvailable(batches.results)
      setUpdatedAt(facilityData.metadata.lastUpdated ?? batches.asOf ?? null)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof ApiError ? reason : new ApiError('Forecast inputs could not be loaded.', 0))
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [country, mockMode])

  useEffect(() => {
    if (mockMode || !selectedFacility || !selectedCommodity || run || !hasAccessToken()) { setPoints([]); return }
    let active = true
    setPoints([])
    demandForecast(country, selectedFacility, selectedCommodity).then((result) => {
      if (!active) return
      setPoints(result.results)
      setUpdatedAt(result.asOf ?? updatedAt)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof ApiError ? reason : new ApiError('Saved forecast values could not be loaded.', 0))
    })
    return () => { active = false }
  }, [country, mockMode, selectedFacility, selectedCommodity, run, updatedAt])

  useEffect(() => {
    if (!run || !['PENDING', 'RUNNING'].includes(run.status)) return
    const timer = window.setTimeout(() => {
      demandForecastRun(run.id).then(setRun).catch((reason: unknown) => setError(reason instanceof ApiError ? reason : new ApiError('Forecast run could not be refreshed.', 0)))
    }, 1800)
    return () => window.clearTimeout(timer)
  }, [run])

  const startForecast = async () => {
    if (!selectedFacility || !selectedCommodity) return
    setRunning(true); setError(null); setRun(null)
    try {
      const created = await createDemandForecast(country, selectedFacility, selectedCommodity, horizonDays)
      setRun(created); setUpdatedAt(created.generatedAt ?? created.createdAt)
    } catch (reason) {
      setError(reason instanceof ApiError ? reason : new ApiError('Forecast could not be started.', 0))
    } finally { setRunning(false) }
  }

  const mockSeries = useMemo(() => {
    if (!mockMode || !mockInput) return []
    return Array.from({ length: 7 }, (_, index) => {
      const day = Math.max(1, Math.round((horizonDays / 7) * (index + 1)))
      const progress = (index + 1) / 7
      const quantity = Math.round(mockInput.dailyDemand * day * (1 + mockInput.growth * progress))
      const margin = mockInput.uncertainty * (0.75 + progress * 0.5)
      const targetDate = new Date(Date.now() + day * 86400000).toISOString().slice(0, 10)
      return { targetDate, forecastQuantity: quantity, lowerBound: Math.round(quantity * (1 - margin)), upperBound: Math.round(quantity * (1 + margin)), unit: selectedMockCatalog.unit, uncertaintyMethod: 'Illustrative range' }
    })
  }, [mockMode, mockInput, selectedMockCatalog.unit, horizonDays])
  const chartPoints = mockMode ? mockSeries : run?.values ?? points
  const chosenFacility = mockMode ? mockFacility?.name : facilitiesAvailable.find((facility) => facility.id === selectedFacility)?.name
  const chosenCommodity = mockMode ? selectedMockCatalog.name : optionsForFacility.find((item) => item.commodity.id === selectedCommodity)?.commodity.name
  const observationCount = Number(run?.inputSummary.consumptionObservationCount ?? 0)
  return <>
    <PageHeader title="Demand forecasting" subtitle="Explore modelled demand with a traceable input window and uncertainty range." country={country} updatedAt={updatedAt} />
    {mockMode && <div className="forecast-source-note">Illustrative forecast preview · quantities and demand curves vary by facility, commodity and selected horizon; no backend forecast model has been run.</div>}
    {!mockMode && !hasAccessToken() && <div className="request-state permission-state">Sign in to view forecasts and facility inputs permitted for your account.</div>}
    {error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`} role="alert">{error.message}</div>}
    <div className="forecast-workspace">
      <section className="panel forecast-controls"><div className="panel-heading"><div><h2>Forecast inputs</h2><p>Choose a facility, commodity and forecast horizon.</p></div><span className="layers-control">{countryConfig[country].name}</span></div>
        <div className="forecast-fields"><label>FACILITY<select value={mockMode ? mockFacility?.id ?? '' : selectedFacility} onChange={(event) => { setSelectedFacility(event.target.value); setSelectedCommodity(''); setRun(null); setError(null) }}><option value="">Select facility</option>{facilitiesAvailable.map((facility) => <option value={facility.id} key={facility.id}>{facility.name}{facility.area ? ` · ${facility.area}` : ''}</option>)}</select></label>
          <label>COMMODITY{mockMode ? <select value={selectedCommodity} onChange={(event) => setSelectedCommodity(event.target.value)}>{forecastCommoditySamples.map((item) => <option value={item.code} key={item.code}>{item.name}</option>)}</select> : <select value={selectedCommodity} onChange={(event) => { setSelectedCommodity(event.target.value); setRun(null); setError(null) }}><option value="">Select commodity</option>{optionsForFacility.map((item) => <option value={item.commodity.id} key={`${item.commodity.id}-${item.id}`}>{item.commodity.name} · {item.commodity.unitOfMeasure}</option>)}</select>}</label>
          <label>FORECAST HORIZON<select value={horizonDays} onChange={(event) => setHorizonDays(Number(event.target.value))}><option value={30}>30 days</option><option value={60}>60 days</option><option value={90}>90 days</option><option value={180}>180 days</option></select></label>
          {!mockMode && <button className="button button-primary" onClick={startForecast} disabled={running || loading || !selectedFacility || !selectedCommodity}>{running ? 'Starting…' : 'Run forecast'}</button>}
        </div>
        {!loading && !mockMode && selectedFacility && optionsForFacility.length === 0 && <div className="request-state">No inventory batches for this facility are available to select as a forecast input.</div>}
      </section>
      <div className="forecast-summary-grid"><article className="panel forecast-stat"><span>Facility</span><b>{chosenFacility ?? (loading ? 'Loading…' : 'Not selected')}</b><small>Selected forecast scope</small></article><article className="panel forecast-stat"><span>Commodity</span><b>{chosenCommodity ?? 'Not selected'}</b><small>Forecast unit follows commodity data</small></article><article className="panel forecast-stat"><span>Forecast horizon</span><b>{horizonDays} days</b><small>Requested projection window</small></article>{mockMode ? <article className="panel forecast-stat"><span>Starting inventory</span><b>{mockInput.quantity.toLocaleString()} {selectedMockCatalog.unit}</b><small>Estimated average demand: {mockInput.dailyDemand.toFixed(1)} {selectedMockCatalog.unit} / day</small></article> : <article className="panel forecast-stat"><span>Model status</span><b>{run?.status ?? (points.length ? 'Saved forecast' : 'Ready')}</b><small>{run?.modelVersion || run?.method || (points[0]?.uncertaintyMethod ?? 'No model run selected')}</small></article>}</div>
      <section className="panel forecast-chart-panel"><div className="panel-heading"><div><h2>{mockMode ? 'Illustrative demand outlook' : 'Forecast and uncertainty'}</h2><p>{chosenFacility && chosenCommodity ? `${chosenFacility} · ${chosenCommodity}` : 'Select inputs to view saved or generated forecast values'}</p></div>{mockMode ? <span className="layers-control">Illustrative demand curve</span> : run?.generatedAt && <span className="layers-control">Generated {new Date(run.generatedAt).toLocaleString()}</span>}</div>
        {run?.status === 'FAILED' && <div className="request-state error-state">{run.errorMessage || 'Forecast generation failed.'}</div>}
        {run && ['PENDING', 'RUNNING'].includes(run.status) && <div className="request-state" role="status">Forecast is running. This page will update when values are ready.</div>}
        {run?.qualityWarnings?.length ? <div className="forecast-warning-list">{run.qualityWarnings.map((warning) => <span key={warning}>{warning.replaceAll('_', ' ').toLowerCase()}</span>)}</div> : null}
        {run && <div className="forecast-metadata">{observationCount} consumption observations · input window {run.inputStartDate ?? 'unknown'} to {run.inputEndDate ?? 'unknown'} · {run.method || run.requestedMethod}</div>}
        {chartPoints.length ? <><div className="forecast-legend"><span><i className="forecast-legend-line" /> Expected demand</span><span><i className="forecast-legend-band" /> Uncertainty range</span></div><div className="forecast-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chartPoints} margin={{ top: 12, right: 16, left: -12, bottom: 0 }}><CartesianGrid stroke="#e8edef" vertical={false} /><XAxis dataKey="targetDate" tickLine={false} axisLine={false} tick={{ fill: '#778188', fontSize: 11 }} minTickGap={25} /><YAxis tickLine={false} axisLine={false} tick={{ fill: '#778188', fontSize: 11 }} /><Tooltip labelFormatter={(value) => `Target date: ${value}`} formatter={(value, name) => [value == null ? 'Unavailable' : `${Number(value).toLocaleString()} ${chartPoints[0]?.unit ?? ''}`, name]} /><Area type="monotone" dataKey="upperBound" name="Upper range" stroke="none" fill="#f05a24" fillOpacity={0.12} connectNulls /><Area type="monotone" dataKey="lowerBound" name="Lower range" stroke="none" fill="#fff" fillOpacity={1} connectNulls /><Area type="monotone" dataKey="forecastQuantity" name="Expected demand" stroke="#f05a24" strokeWidth={2.5} fill="#f05a24" fillOpacity={0.08} connectNulls /></AreaChart></ResponsiveContainer></div><div className="forecast-chart-footnote">Forecast values and bounds are model outputs, not confirmed future consumption. Review input quality and warnings before planning.</div></> : <div className="empty-state">{loading ? 'Loading forecasting inputs…' : run?.status === 'FAILED' ? 'No forecast values were produced.' : mockMode && !mockInput ? 'No matching illustrative inventory and coverage input is configured for this country.' : 'No saved forecast is available for these inputs yet. Run a forecast to generate a projection.'}</div>}
      </section>
      {!mockMode && run?.inputSummary.inventoryDataStatus != null && <div className="forecast-input-note">Inventory context: {String(run.inputSummary.inventoryDataStatus).replaceAll('_', ' ').toLowerCase()}. Stock context is recorded separately and is not treated as historical demand.</div>}
    </div>
  </>
}

type AlertItem = {
  id: string
  type: 'Shortage' | 'Expiry risk' | 'Priority' | 'Activity'
  severity: 'Critical' | 'High' | 'Watch' | 'Info'
  title: string
  facility: string
  area: string
  commodity: string
  detail: string
  updatedAt: string | null
  source: string
  href: string
}

const alertSeverityRank = { Critical: 0, High: 1, Watch: 2, Info: 3 }

function AlertsSection({ country }: { country: CountryCode }) {
  const [alerts, setAlerts] = useState<AlertItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<ApiError | null>(null)
  const [filter, setFilter] = useState('All alerts')
  const [severity, setSeverity] = useState('All severity')
  const [search, setSearch] = useState('')
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  useEffect(() => {
    let active = true
    setAlerts([]); setError(null); setUpdatedAt(null); setLoading(true)
    if (apiMode === 'live' && !hasAccessToken()) {
      setLoading(false)
      return () => { active = false }
    }
    const load = async () => {
      if (apiMode === 'mock') {
        const mockAlerts: AlertItem[] = facilities[country].filter((facility) => facility.status !== 'healthy').map((facility) => ({
          id: `illustration:${facility.id}`, type: 'Shortage', severity: facility.status === 'critical' ? 'Critical' : 'Watch',
          title: facility.status === 'critical' ? 'Critical stock level' : 'Stock level needs review', facility: facility.name,
          area: facility.area, commodity: facility.stock, detail: `${facility.days} days of stock · illustrative scenario`,
          updatedAt: null, source: 'Illustrative workspace data', href: '/app/inventory',
        }))
        if (!active) return
        setAlerts(mockAlerts.sort((a, b) => alertSeverityRank[a.severity] - alertSeverityRank[b.severity]))
        setLoading(false)
        return
      }
      const [shortages, expiry, priorities, overview] = await Promise.allSettled([
        geographicLayer(country, 'shortage-clusters', { limit: 500 }),
        geographicLayer(country, 'expiry-risk', { limit: 500 }),
        geographicLayer(country, 'priority', { limit: 500 }),
        dashboard(country),
      ])
      if (!active) return
      const items: AlertItem[] = []
      const timestamps: string[] = []
      const failed = [shortages, expiry, priorities, overview].filter((result) => result.status === 'rejected')
      const firstFailure = failed[0]
      if (firstFailure?.status === 'rejected' && firstFailure.reason instanceof ApiError && firstFailure.reason.permissionDenied) {
        setError(firstFailure.reason)
      } else if (firstFailure?.status === 'rejected') {
        setError(firstFailure.reason instanceof ApiError ? firstFailure.reason : new ApiError('Some alert sources could not be loaded.', 0))
      }
      if (shortages.status === 'fulfilled') {
        const result = shortages.value
        if (result.metadata.lastUpdated) timestamps.push(result.metadata.lastUpdated)
        for (const feature of result.features) {
          const status = String(feature.properties.status ?? '').toUpperCase()
          const days = Number(feature.properties.daysOfStock)
          items.push({ id: `shortage:${feature.properties.id}`, type: 'Shortage',
            severity: status === 'OUT_OF_STOCK' || days <= 3 ? 'Critical' : 'High',
            title: status === 'OUT_OF_STOCK' ? 'Reported stockout' : 'Critical stock level',
            facility: String(feature.properties.name ?? 'Facility'), area: String(feature.properties.area ?? ''),
            commodity: String(feature.properties.commodity ?? 'Commodity not specified'),
            detail: Number.isFinite(days) ? `${days} days of stock reported` : 'Critical shortage signal; stock duration unavailable',
            updatedAt: result.metadata.lastUpdated, source: result.metadata.provenance,
            href: '/app/inventory' })
        }
      }
      if (expiry.status === 'fulfilled') {
        const result = expiry.value
        if (result.metadata.lastUpdated) timestamps.push(result.metadata.lastUpdated)
        for (const feature of result.features) {
          const expiryDate = String(feature.properties.expiryDate ?? '')
          const days = expiryDate ? Math.ceil((new Date(`${expiryDate}T00:00:00`).getTime() - Date.now()) / 86400000) : null
          items.push({ id: `expiry:${feature.properties.id}`, type: 'Expiry risk', severity: days !== null && days <= 30 ? 'High' : 'Watch',
            title: 'Batch approaching expiry', facility: String(feature.properties.facility ?? feature.properties.name ?? 'Facility'),
            area: String(feature.properties.area ?? ''), commodity: String(feature.properties.commodity ?? 'Commodity not specified'),
            detail: `${feature.properties.quantity ?? 'Quantity unavailable'} ${feature.properties.unit ?? ''} · ${expiryDate ? `expires ${expiryDate}` : 'expiry date unavailable'}`.trim(),
            updatedAt: result.metadata.lastUpdated, source: result.metadata.provenance, href: '/app/expiry' })
        }
      }
      if (priorities.status === 'fulfilled') {
        const result = priorities.value
        if (result.metadata.lastUpdated) timestamps.push(result.metadata.lastUpdated)
        for (const feature of result.features) {
          const classification = String(feature.properties.classification ?? 'Priority review')
          items.push({ id: `priority:${feature.properties.facilityId ?? feature.properties.id}`, type: 'Priority',
            severity: /critical|urgent/i.test(classification) ? 'Critical' : 'Watch', title: 'Facility priority changed',
            facility: String(feature.properties.facility ?? feature.properties.name ?? 'Facility'), area: String(feature.properties.area ?? ''),
            commodity: 'Cross-commodity', detail: `${classification}${feature.properties.priorityScore == null ? '' : ` · score ${Number(feature.properties.priorityScore).toFixed(1)}`}`,
            updatedAt: result.metadata.lastUpdated, source: result.metadata.provenance, href: '/app/prioritisation' })
        }
      }
      if (overview.status === 'fulfilled') {
        for (const event of overview.value.data.recentActivity ?? []) items.push({ id: `activity:${event.id}`, type: 'Activity', severity: 'Info',
          title: event.action, facility: event.description.replace(/^\[DEMO\]\s*/i, ''), area: '', commodity: '',
          detail: 'Recent operational activity', updatedAt: event.timestamp, source: event.provenance, href: '/app/transfers' })
        if (overview.value.metadata.lastUpdated) timestamps.push(overview.value.metadata.lastUpdated)
      }
      const unique = Array.from(new globalThis.Map<string, AlertItem>(items.map((item) => [item.id, item])).values())
      setAlerts(unique.sort((a, b) => alertSeverityRank[a.severity] - alertSeverityRank[b.severity] ||
        (a.updatedAt && b.updatedAt ? b.updatedAt.localeCompare(a.updatedAt) : 0)))
      setUpdatedAt(timestamps.sort().at(-1) ?? null)
      setLoading(false)
    }
    void load().catch((reason: unknown) => {
      if (active) { setError(reason instanceof ApiError ? reason : new ApiError('Alerts could not be loaded.', 0)); setLoading(false) }
    })
    return () => { active = false }
  }, [country])
  const visible = alerts.filter((item) => (filter === 'All alerts' || item.type === filter) &&
    (severity === 'All severity' || item.severity === severity) &&
    `${item.title} ${item.facility} ${item.area} ${item.commodity} ${item.detail}`.toLowerCase().includes(search.toLowerCase()))
  const criticalCount = alerts.filter((item) => item.severity === 'Critical').length
  const expiryCount = alerts.filter((item) => item.type === 'Expiry risk').length
  const facilityCount = new Set(alerts.filter((item) => item.type !== 'Activity').map((item) => item.facility)).size
  return <>
    <PageHeader title="Alerts & priorities" subtitle="Review stock, expiry and facility-priority signals that may need operational follow-up." country={country} updatedAt={updatedAt} />
    {apiMode === 'mock' && <div className="alert-source-note">Illustrative workspace signals · no operational actions are triggered from this page.</div>}
    {apiMode === 'live' && !hasAccessToken() && <div className="request-state permission-state">Sign in to view alerts permitted for your country and administrative scope.</div>}
    {error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`} role="alert">{error.message}{alerts.length > 0 ? ' Showing the alert sources that did load.' : ''}</div>}
    <div className="alert-center">
      <div className="alert-summary-grid"><article className="panel alert-summary"><span>Open signals</span><b>{loading ? '—' : alerts.length}</b><small>Across available sources</small></article><article className="panel alert-summary critical-summary"><span>Critical</span><b>{loading ? '—' : criticalCount}</b><small>Stockout or urgent signals</small></article><article className="panel alert-summary"><span>Expiry risks</span><b>{loading ? '—' : expiryCount}</b><small>Batch review required</small></article><article className="panel alert-summary"><span>Facilities to review</span><b>{loading ? '—' : facilityCount}</b><small>Distinct facilities with signals</small></article></div>
      <section className="panel alert-queue"><div className="panel-heading"><div><h2>Alert queue</h2><p>{loading ? 'Collecting available country signals…' : `${visible.length} signals · ${countryConfig[country].name}`}</p></div><button className="button button-outline button-sm" onClick={() => downloadCsv(`medcycle-${country.toLowerCase()}-alerts.csv`, visible)} disabled={!visible.length}><Download size={14} /> Export</button></div>
        <div className="alert-filters"><label className="table-search"><Search size={15} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search facility, area or commodity" /></label><label className="alert-select">TYPE<select value={filter} onChange={(event) => setFilter(event.target.value)}><option>All alerts</option><option>Shortage</option><option>Expiry risk</option><option>Priority</option><option>Activity</option></select></label><label className="alert-select">SEVERITY<select value={severity} onChange={(event) => setSeverity(event.target.value)}><option>All severity</option><option>Critical</option><option>High</option><option>Watch</option><option>Info</option></select></label></div>
        <div className="alert-queue-list">{visible.map((item) => <article className="alert-queue-item" key={item.id}><span className={`alert-severity-mark severity-${item.severity.toLowerCase()}`}><AlertTriangle size={17} /></span><div className="alert-main"><div className="alert-title-line"><h3>{item.title}</h3><span className={`alert-severity-text severity-text-${item.severity.toLowerCase()}`}>{item.severity}</span><span className="alert-type-tag">{item.type}</span></div><b>{item.facility}</b><p>{[item.area, item.commodity, item.detail].filter(Boolean).join(' · ')}</p><small>{item.source}{item.updatedAt ? ` · ${new Date(item.updatedAt).toLocaleString()}` : ''}</small></div><Link className="alert-review-link" to={item.href}>Review <ArrowRight size={14} /></Link></article>)}
          {!loading && !error && visible.length === 0 && <div className="empty-state">{alerts.length ? 'No alerts match these filters.' : 'No alerts were returned for this country and access scope.'}</div>}
          {loading && <div className="empty-state">Loading alerts…</div>}
        </div>
        <div className="alert-queue-footer"><span>Signals are informational and require review against current facility records and local protocols.</span><span>Last updated: {updatedAt ? new Date(updatedAt).toLocaleString() : apiMode === 'mock' ? 'Illustrative data' : 'Not available'}</span></div>
      </section>
    </div>
  </>
}

function OutbreakSection({ country }: { country: CountryCode }) {
  const [signals, setSignals] = useState<SurveillanceSignal[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  const hasToken = hasAccessToken()
  useEffect(() => {
    let active = true
    setSignals([]); setError(null); setUpdatedAt(null)
    if (!hasAccessToken() || apiMode !== 'live') return () => { active = false }
    setLoading(true)
    surveillanceSignals(country).then((page) => {
      if (!active) return
      setSignals(page.results ?? [])
      setUpdatedAt(page.asOf ?? null)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof ApiError ? reason : new ApiError('Surveillance signals could not be loaded.', 0))
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [country, hasToken])
  const label = countryConfig[country].name
  const verifiedSignals = signals.filter((signal) => signal.verificationStatus?.toUpperCase() === 'VERIFIED' || signal.signalClassification?.toUpperCase() === 'VERIFIED')
  return <>
    <PageHeader title="Outbreak intelligence" subtitle="Recent public health reports and a dated preparedness horizon. Outlook dates are conditional monitoring milestones, not outbreak predictions." country={country} updatedAt={updatedAt} />
    <div className="outbreak-workspace">
      <section className="panel outbreak-horizon"><div className="outbreak-section-heading"><div><span className="outbreak-kicker">NEAR-TERM WATCH · KENYA</span><h2>Bundibugyo virus disease countdown</h2><p>WHO reported that the last confirmed patient was discharged on 11 November 2026 and Kenya began a 42-day countdown on 12 November. The event had not yet been declared over in the latest cited update.</p></div><span className="outbreak-status watch-status">Monitoring</span></div><div className="outbreak-timeline"><div><b>11 Nov 2026</b><span>Last confirmed patient discharged</span></div><i /><div><b>12 Nov 2026</b><span>42-day countdown began</span></div><i /><div className="timeline-future"><b>Around 23 Dec 2026</b><span>Expected countdown completion if no new cases; official status must be confirmed</span></div></div><div className="outbreak-source">WHO update dated 17 Nov 2026 · <a href="https://www.who.int/emergencies/disease-outbreak-news/item/2026-DON630" target="_blank" rel="noreferrer">Read situation update <ArrowUpRight size={13} /></a></div></section>
      <div className="outbreak-card-grid">
        <article className="panel outbreak-card outbreak-recent"><span className="outbreak-kicker">RECENT · KENYA</span><h3>Imported Bundibugyo virus disease cases</h3><p>WHO described the Kenya event as being in the 42-day countdown phase after the last confirmed patient was discharged. No new cases had been reported in the 17 November update.</p><div className="outbreak-facts"><span><b>9</b> confirmed cases reported</span><span><b>2</b> deaths reported</span><span><b>7</b> recovered</span></div><small>Situation report data dated 15 Nov 2026. Counts are historical reported totals, not new cases in this period.</small><a href="https://afro.who.int/sites/default/files/2026-11/Week%2047%20Situation%20Report.pdf" target="_blank" rel="noreferrer">WHO Kenya weekly report <ArrowUpRight size={13} /></a></article>
        <article className="panel outbreak-card outbreak-regional"><span className="outbreak-kicker">ONGOING · REGIONAL WATCH</span><h3>Bundibugyo virus disease in DRC</h3><p>WHO reported ongoing transmission in the Democratic Republic of the Congo. Kenya and Nigeria remained under heightened surveillance after imported cases; this is a preparedness signal, not a forecast that an outbreak will occur there.</p><div className="outbreak-facts"><span><b>DRC</b> ongoing transmission</span><span><b>KE · NG</b> heightened surveillance</span></div><small>Latest cited WHO update dated 17 Nov 2026.</small><a href="https://www.who.int/emergencies/disease-outbreak-news/item/2026-DON630" target="_blank" rel="noreferrer">WHO regional update <ArrowUpRight size={13} /></a></article>
      </div>
      <section className="panel local-signals"><div className="panel-heading"><div><h2>{label} surveillance reports</h2><p>Authorised, country-scoped reports from the MedCycle surveillance API</p></div><span className="layers-control">{verifiedSignals.length} verified signals</span></div>{loading && <div className="request-state">Loading authorised surveillance reports…</div>}{error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`}>{error.message}</div>}{!loading && !error && !hasToken && <div className="empty-state">Sign in to view surveillance reports permitted for your account. Public WHO context above remains available.</div>}{!loading && !error && hasToken && verifiedSignals.length === 0 && <div className="empty-state">No verified country-level reports were returned for this account. Unverified and synthetic signals are not presented as confirmed outbreaks.</div>}{verifiedSignals.map((signal) => { const disease = typeof signal.disease === 'string' ? signal.disease : signal.disease.name; return <article className="local-signal-row" key={signal.id}><div><b>{disease}</b><span>{signal.administrativeAreaName || label} · {signal.reportingPeriod?.label || signal.reportingPeriod?.startDate || 'Reporting period unavailable'}</span></div><span className="status-pill healthy">{signal.verificationStatus || signal.signalClassification || 'Verified'}</span><span>{signal.casesConfirmed ?? signal.casesReported ?? '—'} reported</span><small>{signal.sourceName || signal.provenance || 'Authorised report'}</small></article> })}</section>
      <p className="outbreak-disclaimer">Public context above is sourced from the linked WHO reports and reflects their stated update dates. It may not include subsequent changes. Confirm current status with national health authorities before operational use.</p>
    </div>
  </>
}

function SustainabilitySection({ country }: { country: CountryCode }) {
  const [summary, setSummary] = useState<SustainabilitySummary | null>(null)
  const [trends, setTrends] = useState<SustainabilityTrend[]>([])
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    let active = true
    setLoading(true); setError(null)
    Promise.all([sustainability(country), sustainabilityTrends(country)]).then(([metrics, trendResult]) => {
      if (!active) return
      setSummary(metrics); setTrends(trendResult.trends)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof ApiError ? reason : new ApiError('Sustainability data could not be loaded.', 0))
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [country])
  const metrics = summary?.metrics ?? {}
  const metric = (key: string) => Number(metrics[key] ?? 0).toLocaleString(undefined, { maximumFractionDigits: 1 })
  const units = metrics.quantity_unit_basis ?? 'Quantities retain their original units.'
  return <div className="impact-workspace">
    {error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`}>{error.message}</div>}
    <div className="impact-metric-grid">
      {[
        ['Identified opportunity', 'identified_opportunity_quantity', 'At-risk stock; no waste prevention is assumed'],
        ['Modelled recoverable', 'modelled_estimate_quantity', 'Estimate only; based on stated assumptions'],
        ['Approved transfers', 'approved_transfer_quantity', 'Approved quantity; not necessarily dispatched'],
        ['Completed recovery', 'completed_transfer_quantity', 'Received transfer quantity'],
        ['Verified waste prevented', 'verified_waste_prevented_quantity', 'Evidence-backed records only'],
        ['Transport emissions', 'estimated_transport_emissions_kg_co2e', 'Estimated CO₂e from completed route distance'],
        ['Transport burden', 'completed_transport_burden_vehicle_km', 'Completed vehicle-kilometre proxy'],
        ['Procurement potentially avoided', 'estimated_procurement_potentially_avoided', 'Only priced verified prevention is included'],
      ].map(([label, key, detail]) => <article className="panel impact-metric" key={key}>
        <span>{label}</span><strong>{loading ? '—' : metric(key)}{key === 'estimated_transport_emissions_kg_co2e' ? ' kg' : key.includes('burden') ? ' km' : ''}</strong><small>{detail}</small>
      </article>)}
    </div>
    <div className="impact-detail-grid">
      <section className="panel impact-trend-panel"><div className="panel-heading"><div><h2>Resource recovery over time</h2><p>Completed recovery and verified waste prevention by month</p></div></div>
        {trends.length ? <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><AreaChart data={trends} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}><CartesianGrid stroke="#e8edef" vertical={false} /><XAxis dataKey="period" tickLine={false} axisLine={false} /><YAxis tickLine={false} axisLine={false} /><Tooltip /><Area dataKey="completed_recovery_quantity" name="Completed recovery" stroke="#16856b" fill="#16856b" fillOpacity={0.14} /><Area dataKey="verified_waste_prevented_quantity" name="Verified waste prevented" stroke="#f05a24" fill="#f05a24" fillOpacity={0.1} /></AreaChart></ResponsiveContainer></div> : <div className="empty-state">No completed recovery or verified prevention records for this period.</div>}
      </section>
      <section className="panel methodology-panel"><div className="panel-heading"><div><h2>How impact is calculated</h2><p>Model {summary?.model_version ?? '—'} · {String(units)}</p></div></div>
        {Object.entries(summary?.methodology ?? {}).map(([key, description]) => <div className="method-row" key={key}><b>{key.replaceAll('_', ' ')}</b><p>{description}</p></div>)}
        {!summary && !loading && <div className="empty-state">Sign in with an authorised account to view scoped methodology and metrics.</div>}
      </section>
    </div>
  </div>
}

function RoutingSection({ country }: { country: CountryCode }) {
  const [facilitiesData, setFacilitiesData] = useState<GeoJSONResponse | null>(null)
  const [origin, setOrigin] = useState('')
  const [destination, setDestination] = useState('')
  const [assessment, setAssessment] = useState<RouteAssessment | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(false)
  useEffect(() => {
    let active = true
    setFacilitiesData(null); setOrigin(''); setDestination(''); setAssessment(null); setError(null)
    geographicLayer(country, 'facilities', { limit: 500 }).then((data) => {
      if (active) {
        setFacilitiesData(data)
        const rows = data.features.filter((feature) => feature.geometry?.type === 'Point')
        setOrigin(String(rows[0]?.properties.id ?? ''))
        setDestination(String(rows.find((feature) => feature.properties.id !== rows[0]?.properties.id)?.properties.id ?? ''))
      }
    }).catch((reason: unknown) => { if (active) setError(reason instanceof ApiError ? reason : new ApiError('Facility locations could not be loaded.', 0)) })
    return () => { active = false }
  }, [country])
  useEffect(() => {
    if (!assessment || !['PENDING', 'RUNNING'].includes(assessment.status)) return
    const timer = window.setTimeout(() => {
      routeAssessment(assessment.id).then(setAssessment).catch((reason: unknown) => setError(reason instanceof ApiError ? reason : new ApiError('Route assessment could not be refreshed.', 0)))
    }, 2000)
    return () => window.clearTimeout(timer)
  }, [assessment])
  const facilitiesList = (facilitiesData?.features ?? []).filter((feature) => feature.geometry?.type === 'Point')
  const facilityName = (id: string) => String(facilitiesList.find((feature) => feature.properties.id === id)?.properties.name ?? 'Facility')
  const runAssessment = async () => {
    if (!origin || !destination || origin === destination) return
    setLoading(true); setError(null); setAssessment(null)
    try { setAssessment(await createRouteAssessment(origin, destination)) }
    catch (reason) { setError(reason instanceof ApiError ? reason : new ApiError('Route assessment could not be started.', 0)) }
    finally { setLoading(false) }
  }
  return <div className="routing-workspace">
    <section className="panel routing-controls"><div className="panel-heading"><div><h2>Plan a road route</h2><p>Choose facilities to request an OSRM road-network assessment.</p></div><span className="layers-control">{countryConfig[country].name}</span></div>
      <div className="routing-fields"><label>ORIGIN FACILITY<select value={origin} onChange={(event) => setOrigin(event.target.value)}><option value="">Choose origin</option>{facilitiesList.map((feature) => <option key={String(feature.properties.id)} value={String(feature.properties.id)}>{String(feature.properties.name)}</option>)}</select></label><label>DESTINATION FACILITY<select value={destination} onChange={(event) => setDestination(event.target.value)}><option value="">Choose destination</option>{facilitiesList.map((feature) => <option key={String(feature.properties.id)} value={String(feature.properties.id)}>{String(feature.properties.name)}</option>)}</select></label><button className="button button-primary" onClick={runAssessment} disabled={loading || !origin || !destination || origin === destination}>{loading ? 'Requesting…' : 'Assess route'}</button></div>
      {error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`}>{error.message}</div>}
      {assessment && <div className="route-assessment"><div className="route-assessment-heading"><b>{facilityName(origin)} → {facilityName(destination)}</b><span className={`status-pill ${assessment.status.toLowerCase()}`}>{assessment.status}</span></div>
        {assessment.error_message && <p>{assessment.error_message}</p>}
        {assessment.status === 'PENDING' || assessment.status === 'RUNNING' ? <p>Route service is calculating road-network alternatives…</p> : null}
        {assessment.alternativeRoutes.map((route) => <div className="route-option" key={route.id}><b>Route {route.rank}{route.is_selected ? ' · Selected' : ''}</b><span>{route.distance_km == null ? 'Distance unavailable' : `${Number(route.distance_km).toFixed(1)} km`}</span><span>{route.estimated_travel_time_minutes == null ? 'Travel time unavailable' : `${Math.round(Number(route.estimated_travel_time_minutes))} min`}</span><span>{route.accessibility.replaceAll('_', ' ')}</span><small>{route.isApproximate ? 'Approximate route' : route.method === 'OSRM' ? 'Road-network route' : route.method}</small></div>)}
        {assessment.status === 'COMPLETED' && !assessment.alternativeRoutes.length && <p>No route alternatives were returned for this origin and destination.</p>}
      </div>}
    </section>
    <section className="panel routing-map"><div className="panel-heading"><div><h2>Facility and road network</h2><p>Pan and zoom to inspect locations before requesting a route.</p></div></div><div className="routing-map-canvas"><MapView country={country} activeLayer="Facility status" /></div></section>
  </div>
}

function DataTable({ country, path }: { country: CountryCode; path: string }) {
  const config = moduleContent[path]
  const [filter, setFilter] = useState('All signals')
  const [search, setSearch] = useState('')
  const [sortAsc, setSortAsc] = useState(true)
  const [records, setRecords] = useState<TableRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  const [contextOnly, setContextOnly] = useState(false)
  const [pageNumber, setPageNumber] = useState(1)
  const [pageTotal, setPageTotal] = useState(1)
  useEffect(() => {
    let active = true
    setContextOnly(false)
    if (path !== '/app/inventory' && path !== '/app/expiry' && pageNumber !== 1) setPageNumber(1)
    const mockRows: TableRecord[] = path === '/app/inventory' || path === '/app/expiry'
      ? inventoryRows
      : facilities[country].map((facility) => ({ commodity: facility.stock, category: facility.type,
        facility: facility.name, area: facility.area, stock: Math.round(200 + facility.days * 95), days: facility.days,
        status: toTableStatus(facility.status), expiry: '18 Aug 2025' }))
    if (apiMode === 'mock') {
      setRecords(mockRows); setPageTotal(1); setUpdatedAt(null); setError(null); setLoading(false)
      return () => { active = false }
    }
    if (path === '/app/simulation' || path === '/app/logistics' || path === '/app/sustainability' || path === '/app/geospatial') {
      setRecords([]); setError(null); setLoading(false); setContextOnly(false)
      return () => { active = false }
    }
    setLoading(true); setError(null); setRecords([])
    const loadRows = async () => {
      try {
        const setInventoryRows = async (expiryRisk: boolean) => {
          const result = await inventory(country, expiryRisk, pageNumber)
          if (!active) return 0
          setUpdatedAt(result.asOf ?? null)
          setPageTotal(Math.max(1, Math.ceil(result.count / 200)))
          setRecords(result.results.map((record: InventoryRecord) => ({
            commodity: displayCommodity(record.commodity.name), category: record.commodity.categoryName ?? 'Inventory',
            facility: record.facilityName, area: record.administrativeAreaName ?? '',
            stock: Number(record.quantityAvailable), days: record.daysOfStock ?? 0,
            status: toTableStatus(record.stockStatus), expiry: record.expiryDate ?? '—',
          })))
          return result.results.length
        }
        if (path === '/app/inventory' || path === '/app/expiry') {
          await setInventoryRows(path === '/app/expiry')
          return
        }
        const layer = path === '/app/facilities' ? 'facilities'
          : path === '/app/prioritisation' ? 'priority'
            : path === '/app/outbreaks' ? 'disease-signals'
              : path === '/app/alerts' ? 'shortage-clusters'
                : path === '/app/logistics' ? 'route-assessments' : null
        let loadedLayerRows = 0
        if (layer) {
          const result = await geographicLayer(country, layer)
          if (!active) return
          setUpdatedAt(result.metadata.lastUpdated)
          setPageTotal(result.pagination?.pages ?? 1)
          const layerRows = result.features.map((feature) => ({
            commodity: String(feature.properties.commodity ?? feature.properties.disease ?? feature.properties.accessibility ?? '—'),
            category: String(feature.properties.classification ?? feature.properties.kind ?? 'Operational signal'),
            facility: String(feature.properties.name ?? feature.properties.facility ?? feature.properties.title ?? 'Area signal'),
            area: String(feature.properties.area ?? ''), stock: Number(feature.properties.quantity ?? feature.properties.reportedCases ?? 0),
            days: Number(feature.properties.daysOfStock ?? 0),
            status: toTableStatus(String(feature.properties.status ?? feature.properties.classification ?? 'UNKNOWN')),
            expiry: String(feature.properties.expiryDate ?? '—'),
          }))
          loadedLayerRows = layerRows.length
          if (loadedLayerRows) setRecords(layerRows)
        }
        if (!loadedLayerRows && path !== '/app/facilities') {
          const count = await setInventoryRows(path === '/app/sustainability' || path === '/app/optimisation')
          if (!active) return
          setContextOnly(count > 0)
        }
      } catch (reason) {
        if (active) setError(reason instanceof ApiError ? reason : new ApiError('Could not load module data.', 0))
      } finally { if (active) setLoading(false) }
    }
    void loadRows()
    return () => { active = false }
  }, [country, path, pageNumber])
  const rows = useMemo(() => records.filter((record) => (filter === 'All signals' || record.status === filter)
    && `${record.commodity} ${record.facility} ${record.area}`.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => sortAsc ? a.days - b.days : b.days - a.days), [records, filter, search, sortAsc])
  return <><PageHeader title={config.title} subtitle={config.subtitle} country={country} updatedAt={updatedAt} />
    {loading && <div className="request-state" role="status">Loading {config.section.toLowerCase()}…</div>}
    {error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`} role="alert">{error.message}</div>}
    {path === '/app/geospatial' ? <div className="panel module-map-panel"><div className="panel-heading"><div><h2>{config.section}</h2><p>{countryConfig[country].name} · Facility stock status</p></div><span className="layers-control"><Layers3 size={14} /> Facility layer</span></div><div className="module-map"><MapView country={country} activeLayer="Facility status" /></div></div> : path === '/app/simulation' ? <SimulationPanel country={country} /> : path === '/app/sustainability' ? <SustainabilitySection country={country} /> : path === '/app/logistics' ? <RoutingSection country={country} /> : <div className="panel data-table-panel"><div className="panel-heading"><div><h2>{contextOnly ? 'Current inventory context' : config.section}</h2><p>{loading ? 'Loading…' : `${rows.length} visible records · ${countryConfig[country].name}`}</p></div><button className="button button-outline button-sm" onClick={() => downloadCsv(`medcycle-${path.split('/').pop()}.csv`, rows)} disabled={rows.length === 0}><Download size={14} /> Export CSV</button></div>{contextOnly && <div className="request-state">No records are available for this module yet. Current inventory is shown for context.</div>}<div className="table-tools"><label className="table-search"><Search size={15} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search facilities or commodities" /></label><label className="filter-select"><Filter size={14} /><select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter by signal"><option>All signals</option><option>Critical</option><option>Watch</option><option>Healthy</option></select><ChevronDown size={12} /></label><button className="button button-outline button-sm" onClick={() => setSortAsc(!sortAsc)}><SlidersHorizontal size={14} /> Sort by days of stock</button></div><div className="table-scroll"><table><thead><tr><th>COMMODITY <button onClick={() => setSortAsc(!sortAsc)}><ChevronDown size={12} /></button></th><th>FACILITY</th><th>ADMIN AREA</th><th>QUANTITY</th><th>DAYS OF STOCK <button onClick={() => setSortAsc(!sortAsc)}><ChevronDown size={12} /></button></th><th>STATUS</th><th>EXPIRY DATE</th><th></th></tr></thead><tbody>{rows.map((record, index) => <tr key={`${record.facility}-${index}`}><td><b>{record.commodity}</b><small>{record.category}</small></td><td>{record.facility}</td><td>{record.area}</td><td>{record.stock.toLocaleString()}</td><td><b>{record.days ? `${record.days} days` : '—'}</b></td><td><span className={`status-pill ${record.status.toLowerCase().replaceAll(' ', '-')}`}>{record.status}</span></td><td>{record.expiry}</td><td><button className="row-more" aria-label="Open record"><MoreHorizontal size={17} /></button></td></tr>)}</tbody></table>{!loading && !error && rows.length === 0 && <div className="empty-state">No records match these filters.</div>}</div><div className="table-bottom"><span>Page {pageNumber} of {pageTotal} · {rows.length} shown</span><div><button disabled={pageNumber <= 1} onClick={() => setPageNumber((current) => Math.max(1, current - 1))}><ChevronLeft size={14} /></button><button className="page-number">{pageNumber}</button><button disabled={pageNumber >= pageTotal} onClick={() => setPageNumber((current) => Math.min(pageTotal, current + 1))}><ChevronRight size={14} /></button></div></div></div>}
  </>
}

function SimulationPanel({ country }: { country: CountryCode }) {
  const [scenario, setScenario] = useState('Disease demand increases')
  const [run, setRun] = useState(false)
  return <div className="simulation-grid"><section className="panel scenario-panel"><div className="panel-heading"><div><h2>Configure a scenario</h2><p>Choose an illustrative disruption to explore</p></div><span className="scenario-step">01 / 02</span></div><label className="field-label">SCENARIO TYPE<select value={scenario} onChange={(e) => { setScenario(e.target.value); setRun(false) }}><option>Disease demand increases</option><option>Main road becomes inaccessible</option><option>Supplier delivery is delayed</option><option>Cold-chain capacity is reduced</option><option>Unexpected stock depletion</option></select></label><label className="field-label">DEMAND CHANGE <span>+25%</span><input type="range" min="0" max="100" defaultValue="25" /></label><label className="field-label">FORECAST WINDOW<select><option>Next 30 days</option><option>Next 60 days</option><option>Next 90 days</option></select></label><div className="scenario-footnote"><CircleHelp size={14} /> Results compare the selected assumptions with current baseline inputs.</div><button className="button button-primary run-button" onClick={() => setRun(true)}><Sparkles size={15} /> Run simulation</button></section><section className="panel scenario-results"><div className="panel-heading"><div><h2>{run ? 'Scenario comparison' : 'Ready to explore'}</h2><p>{run ? `${scenario} · ${countryConfig[country].name}` : 'Configure a scenario to see the potential impact'}</p></div></div>{run ? <div className="scenario-outcomes"><div className="scenario-outcome"><span>FACILITIES AFFECTED</span><strong>+{country === 'KE' ? '12' : '18'}</strong><small>Additional sites with projected shortage</small></div><div className="scenario-outcome"><span>REDISTRIBUTION NEED</span><strong>+340 <i>units</i></strong><small>Potential response requirement</small></div><div className="scenario-outcome"><span>RESPONSE WINDOW</span><strong>8.4 <i>days</i></strong><small>Estimated time to impact</small></div><div className="scenario-chart"><div><b>Potential shortage severity</b><span>Current <strong>Moderate</strong> → Scenario <strong>Elevated</strong></span></div><div className="severity-bars"><i /><i /><i /><i /><i /><i className="filled" /><i className="filled" /><i className="filled" /></div></div><button className="button button-outline button-sm">Compare another scenario <ArrowRight size={14} /></button></div> : <div className="scenario-empty"><span><SlidersHorizontal size={23} /></span><b>See what could change</b><p>Scenario outputs will compare potential shortage severity, affected facilities and redistribution needs.</p></div>}</section></div>
}

function App() {
  const [country, setCountry] = useState<CountryCode>('KE')
  const location = useLocation()
  const path = location.pathname
  return <Routes><Route path="/" element={<Landing />} /><Route path="/app" element={<AppShell country={country} setCountry={setCountry}><Overview country={country} /></AppShell>} /><Route path="/app/overview" element={<AppShell country={country} setCountry={setCountry}><Overview country={country} /></AppShell>} /><Route path="/app/*" element={<AppShell country={country} setCountry={setCountry}>{path === '/app/outbreaks' ? <OutbreakSection country={country} /> : path === '/app/alerts' ? <AlertsSection country={country} /> : path === '/app/forecasting' ? <DemandForecastSection country={country} /> : moduleContent[path] ? <DataTable country={country} path={path} /> : <Overview country={country} />}</AppShell>} /><Route path="*" element={<Landing />} /></Routes>
}

export default App
