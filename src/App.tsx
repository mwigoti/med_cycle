import { useEffect, useMemo, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Activity, AlertTriangle, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, Boxes, Building2, Check, ChevronDown, ChevronLeft, ChevronRight, CircleHelp, Clock3, Download, FileChartColumn, Filter, Globe2, Layers3, Leaf, Map, Menu, MoreHorizontal, PackageCheck, Search, Settings2, ShieldAlert, SlidersHorizontal, Sparkles, Truck, X } from 'lucide-react'
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import MapView from './MapView'
import { countryConfig, facilities, inventoryRows, trendData, type CountryCode } from './data'
import { apiMode, ApiError, dashboard, geographicLayer, hasAccessToken, inventory, signIn, signOut, type DashboardResponse, type GeoJSONResponse, type InventoryRecord } from './api'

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
    if (lower.includes('priorit')) return 'Priority is illustrative in this demo. The current view combines shortage severity, demand signals and reporting freshness. Review each factor and evidence quality before acting.'
    if (lower.includes('expir')) return 'The demo flags batches inside the selected expiry window. Check remaining shelf life, batch traceability, storage compatibility and receiving facility demand before considering redistribution.'
    if (lower.includes('flood') || lower.includes('road')) return 'A route disruption can extend travel time and change the feasible receiving area. This demo has no live road or flood feed; configure a scenario to explore an illustrative change.'
    if (lower.includes('shortage')) return 'Critical shortage signals in this demo include facilities with fewer than five days of stock. These records are simulated and should be checked against the latest facility report.'
    return 'I can explain the simulated signals shown in this workspace. Try asking about critical shortages, priority factors, expiry risk or a road disruption.'
  }
  const ask = (text = question) => {
    if (!text.trim()) return
    setAnswer(reply(text))
    setQuestion('')
  }
  return <div className="assistant-widget"><button className="assistant-launcher" onClick={() => setOpen(!open)} aria-label={open ? 'Close demo assistant' : 'Open demo assistant'}>{open ? <X size={17} /> : <Sparkles size={17} />}<span>{open ? 'Close' : 'Ask MedCycle'}</span></button>{open && <section className="assistant-panel" aria-label="Demo assistant"><div className="assistant-head"><span className="assistant-avatar"><Sparkles size={15} /></span><div><b>MedCycle assistant</b><small>DEMO INTERACTION · EXPLANATORY ONLY</small></div><button onClick={() => setOpen(false)} aria-label="Close assistant"><X size={15} /></button></div><div className="assistant-body"><div className="assistant-intro">I can help explain the signals and assumptions in this workspace. I do not approve or execute transfers.</div>{answer && <div className="assistant-answer"><b>DEMO RESPONSE</b><p>{answer}</p></div>}<div className="assistant-prompts">{['Which facilities have critical shortages?', 'Why is a facility prioritised?', 'Which commodities may expire soon?', 'What if the access road floods?'].map((prompt) => <button key={prompt} onClick={() => ask(prompt)}>{prompt}<ArrowRight size={12} /></button>)}</div></div><form className="assistant-input" onSubmit={(event) => { event.preventDefault(); ask() }}><input value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about a signal…" aria-label="Ask the demo assistant" /><button aria-label="Send question"><ArrowRight size={15} /></button></form></section>}</div>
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
        <div className="hero-visual"><div className="hero-map-wrap"><MapView country={country} compact activeLayer="Facility status" /><div className="map-topline"><div><span className="live-indicator" /> Resource overview</div><button className="map-control" onClick={() => setCountry(country === 'KE' ? 'NG' : 'KE')}>{countryConfig[country].name}<ChevronDown size={13} /></button></div><div className="map-callout"><div className="callout-icon"><PackageCheck size={17} /></div><div><strong>Redistribution opportunity</strong><small>Surplus within 48 km of need</small></div><span className="callout-arrow"><ArrowUpRight size={14} /></span></div><div className="map-legend"><span><i className="dot critical" /> Critical</span><span><i className="dot watch" /> Watch</span><span><i className="dot healthy" /> Healthy</span></div><div className="map-credit">Illustrative facility data · OpenStreetMap</div></div><div className="hero-note"><span className="note-line" /><span>One connected view of need and supply</span></div></div>
      </section>
      <section className="trust-strip"><div className="trust-label">DESIGNED FOR HEALTH SYSTEMS</div><div className="trust-item"><Globe2 size={16} /> National planning</div><div className="trust-item"><Boxes size={16} /> Supply operations</div><div className="trust-item"><Activity size={16} /> Public health response</div><div className="trust-item"><Leaf size={16} /> Sustainable impact</div></section>
      <section className="problem-section section-pad" id="platform"><div className="section-kicker">THE CHALLENGE</div><div className="problem-head"><h2>Somewhere, there is a shortage.<br /><span>Somewhere else, there is surplus.</span></h2><p>When information sits in silos, good resources can expire while patients wait. The distance between those two realities is where MedCycle works.</p></div><div className="problem-grid"><article><div className="problem-index">01 / WASTE</div><div className="problem-symbol"><Clock3 size={22} /></div><h3>Time runs out</h3><p>Resources expire before they reach the people who need them.</p></article><article><div className="problem-index">02 / DEMAND</div><div className="problem-symbol"><Activity size={22} /></div><h3>Needs keep moving</h3><p>Demand can shift faster than supply plans can respond.</p></article><article><div className="problem-index">03 / DISTANCE</div><div className="problem-symbol"><Map size={22} /></div><h3>Distance adds risk</h3><p>Roads, weather and geography shape every delivery.</p></article></div><div className="problem-close"><span className="short-rule" />These are connected problems. They need a connected view.</div></section>
      <section className="solution-section section-pad" id="how"><div className="section-kicker">THE MEDCYCLE APPROACH</div><div className="solution-header"><h2>From scattered information<br />to <span>smarter movement.</span></h2><p>One decision workspace for the full resource journey, from seeing need to measuring what changed.</p></div><div className="steps"><div className="step"><div className="step-top"><span>01</span><span className="step-symbol"><Layers3 size={18} /></span></div><h3>Connect</h3><p>Bring facility, stock and geographic data into view.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>02</span><span className="step-symbol"><Search size={18} /></span></div><h3>Understand</h3><p>See shortage, surplus, expiry and changing demand.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>03</span><span className="step-symbol"><ShieldAlert size={18} /></span></div><h3>Prioritise</h3><p>Make urgency and evidence easier to compare.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>04</span><span className="step-symbol"><Truck size={18} /></span></div><h3>Optimise</h3><p>Explore safe, feasible redistribution options.</p></div><div className="step-connector" /><div className="step"><div className="step-top"><span>05</span><span className="step-symbol"><Leaf size={18} /></span></div><h3>Measure</h3><p>Track recovery, waste prevention and impact.</p></div></div></section>
      <section className="geo-section section-pad"><div className="geo-copy"><div className="section-kicker">GEOGRAPHIC INTELLIGENCE</div><h2>Healthcare need<br />has a <span>geography.</span></h2><p>A shortage is never just a number. It is a facility, a route, a community and a window of time. See them together to make the next move clearer.</p><ul><li><Check size={15} /> Facility status, at a glance</li><li><Check size={15} /> Surplus and shortage in context</li><li><Check size={15} /> Routes shaped by access and distance</li></ul><button className="button button-outline" onClick={goApp}>Explore the map <ArrowRight size={15} /></button></div><div className="geo-map"><MapView country={country} activeLayer="Shortage risk" /><div className="geo-map-tag"><span className="eyebrow-dot" /> DEMO AREA · {countryConfig[country].name.toUpperCase()}</div><div className="geo-map-data">Facility status <span>Simulated records</span></div></div></section>
      <section className="country-section section-pad" id="countries"><div className="section-kicker">STARTING WITH TWO CONTEXTS</div><div className="country-head"><h2>Different health systems.<br /><span>One shared purpose.</span></h2><p>Local structures matter. MedCycle is designed to respect how each system is organised, while bringing a consistent view of resource movement.</p></div><div className="country-cards"><article className="country-card"><div className="country-meta"><span>01 — EAST AFRICA</span><span className="country-code">KE</span></div><h3>Kenya</h3><div className="country-details"><span><b>Administrative view</b>County → sub-county → ward</span><span><b>Currency</b>Kenyan Shilling (KES)</span><span><b>Data context</b>Illustrative facility records</span></div><button className="country-link" onClick={() => { setCountry('KE'); goApp() }}>Explore Kenya view <ArrowRight size={15} /></button><span className="country-contour contour-ke">KE</span></article><article className="country-card country-card-ng"><div className="country-meta"><span>02 — WEST AFRICA</span><span className="country-code">NG</span></div><h3>Nigeria</h3><div className="country-details"><span><b>Administrative view</b>State → LGA → ward</span><span><b>Currency</b>Nigerian Naira (NGN)</span><span><b>Data context</b>Illustrative facility records</span></div><button className="country-link" onClick={() => { setCountry('NG'); goApp() }}>Explore Nigeria view <ArrowRight size={15} /></button><span className="country-contour contour-ng">NG</span></article></div><p className="disclaimer-line">Country configurations are illustrative and do not imply official partnerships or live data integrations.</p></section>
      <section className="impact-section section-pad" id="impact"><div className="impact-left"><div className="section-kicker">POTENTIAL, MADE VISIBLE</div><h2>Make every<br />resource <span>count.</span></h2><p>Better information can make better movement possible. Track the signals that matter to operations and communities.</p><button className="button button-light" onClick={goApp}>See the platform <ArrowRight size={15} /></button></div><div className="impact-grid"><div className="impact-stat"><span>01 / RECOVERY</span><strong>2,480</strong><small>units potentially reallocated</small></div><div className="impact-stat"><span>02 / EXPIRY RISK</span><strong>−18%</strong><small>illustrative risk reduction</small></div><div className="impact-stat"><span>03 / RESPONSE</span><strong>4.2 <i>days</i></strong><small>median response window</small></div><div className="impact-stat"><span>04 / TRANSPORT</span><strong>−12%</strong><small>estimated route burden</small></div><div className="impact-note">Illustrative demonstration figures · Not measured outcomes</div></div></section>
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
  return <div className="app-shell">
    <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}><Link to="/" className="sidebar-brand"><Brand /></Link><div className="workspace-switch"><span className="workspace-avatar">MC</span><span><b>MedCycle workspace</b><small>Demo environment</small></span><ChevronDown size={14} /></div><nav className="side-navigation">{navGroups.map((group) => <div key={group.title} className="nav-group"><div className="nav-group-title">{group.title}</div>{group.items.map((item) => <NavLink key={item.path} to={item.path} onClick={() => setSidebarOpen(false)} className={({ isActive }) => `side-link ${isActive ? 'active' : ''}`}><item.icon size={16} strokeWidth={1.8} /><span>{item.label}</span>{item.path === '/app/alerts' && <i className="nav-badge">3</i>}</NavLink>)}</div>)}</nav><div className="sidebar-bottom"><div className="data-health"><span className="data-health-icon"><Activity size={15} /></span><div><b>Data health</b><small>Updated 2h ago</small></div><span className="health-dot" /></div><button className="side-link"><CircleHelp size={16} /><span>Help & guidance</span></button><button className="side-profile"><span className="profile-avatar">AM</span><span><b>Alex Morgan</b><small>System planner</small></span><MoreHorizontal size={18} /></button></div></aside>
    {sidebarOpen && <button className="mobile-scrim" onClick={() => setSidebarOpen(false)} aria-label="Close menu" />}
    <div className="app-main"><header className="app-topbar"><button className="sidebar-toggle" onClick={() => setSidebarOpen(true)} aria-label="Open navigation"><Menu size={19} /></button><div className="breadcrumbs"><Link to="/">MedCycle</Link><ChevronRight size={13} /><span>{current?.label ?? 'Executive overview'}</span></div><div className="topbar-actions"><button className="top-search" onClick={() => setSearchOpen(!searchOpen)}><Search size={15} /><span>Search anything</span><kbd>⌘ K</kbd></button><label className="select-wrap country-select"><Globe2 size={15} /><select value={country} onChange={(e) => setCountry(e.target.value as CountryCode)} aria-label="Country selection"><option value="KE">Kenya</option><option value="NG">Nigeria</option></select><ChevronDown size={13} /></label>{apiMode === 'live' && <button className="button button-outline button-sm" onClick={() => { if (hasAccessToken()) { signOut(); window.location.reload() } else setLoginOpen(true) }}>{hasAccessToken() ? 'Sign out' : 'Sign in'}</button>}<button className="icon-button notification-button" aria-label="Notifications"><Bell size={17} /><i /></button></div></header>{searchOpen && <div className="search-overlay"><Search size={17} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search facilities, commodities, or modules" autoFocus /><button onClick={() => setSearchOpen(false)}><X size={17} /></button><div className="search-hint">Search is limited to this demo workspace.</div></div>}<div className="app-content">{children}</div><DemoAssistant />{loginOpen && <div className="login-scrim" role="presentation" onClick={() => setLoginOpen(false)}><section className="login-panel" role="dialog" aria-modal="true" aria-labelledby="login-title" onClick={(event) => event.stopPropagation()}><button className="login-close" aria-label="Close sign in" onClick={() => setLoginOpen(false)}><X size={17} /></button><div className="section-kicker">AUTHORISED WORKSPACE</div><h2 id="login-title">Sign in to MedCycle</h2><p>Your account permissions determine which country data you can access.</p><form onSubmit={async (event) => { event.preventDefault(); setLoginError(''); setLoginBusy(true); try { await signIn(username, password); window.location.reload() } catch (reason) { setLoginError(reason instanceof Error ? reason.message : 'Sign-in failed.') } finally { setLoginBusy(false) } }}><label>Username<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required /></label><label>Password<input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label>{loginError && <div className="request-state error-state" role="alert">{loginError}</div>}<button className="button button-primary" type="submit" disabled={loginBusy}>{loginBusy ? 'Signing in…' : 'Sign in'}</button></form></section></div>}</div>
  </div>
}

function PageHeader({ title, subtitle, country, action, updatedAt }: { title: string; subtitle: string; country: CountryCode; action?: React.ReactNode; updatedAt?: string | null }) {
  const stale = updatedAt ? Date.now() - new Date(updatedAt).getTime() > 24 * 60 * 60 * 1000 : false
  const updated = updatedAt ? new Date(updatedAt).toLocaleString() : apiMode === 'mock' ? 'Illustrative demo data' : 'Update time unavailable'
  return <div className="page-heading"><div><div className="page-eyebrow">{countryConfig[country].name.toUpperCase()} · {apiMode === 'mock' ? 'DEMO WORKSPACE' : 'LIVE API'}</div><h1>{title}</h1><p>{subtitle}</p></div><div className="page-heading-actions"><span className="freshness" title={updatedAt ?? undefined}><span className={`health-dot ${stale ? 'stale-dot' : ''}`} />{stale ? 'Stale data · ' : ''}{updated}</span>{action ?? <button className="button button-outline button-sm" onClick={() => downloadCsv('medcycle-facilities.csv', facilities[country].map((f) => ({ id: f.id, name: f.name, type: f.type, area: f.area, stock_signal: f.stock, days_of_stock: f.days, status: f.status, provenance: f.provenance })))}><Download size={14} /> Export report</button>}</div></div>
}

function Kpi({ label, value, detail, trend, icon: Icon, color = 'teal' }: { label: string; value: string; detail: string; trend?: string; icon: typeof Activity; color?: string }) {
  return <article className="kpi-card"><div className="kpi-top"><span>{label}<button className="tip" title="Illustrative demo value; not operational data"><CircleHelp size={13} /></button></span><span className={`kpi-icon ${color}`}><Icon size={17} /></span></div><div className="kpi-value">{value}</div><div className="kpi-foot"><span className="kpi-detail">{detail}</span>{trend && <span className="kpi-trend"><ArrowDownRight size={13} /> {trend}</span>}</div></article>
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
    Promise.all([dashboard(country), geographicLayer(country, 'facilities')]).then(([dashboardData, mapData]) => {
      if (active) { setSummary(dashboardData); setFacilityData(mapData) }
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof ApiError ? reason : new ApiError('Dashboard data could not be loaded.', 0))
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
  const trend = data?.inventoryTrend.length ? data.inventoryTrend.map((point) => ({ week: point.period, shortage: point.observations ?? point.quantity, expiry: 0 })) : trendData
  const sustainabilityQuantity = data?.sustainability.completed_transfer_quantity ?? data?.sustainability.verified_waste_prevented_quantity
  const errorMessage = error?.permissionDenied ? 'Your account needs an authorised role grant to view this country’s dashboard.' : error?.message
  return <><PageHeader title="Healthcare resource overview" subtitle="A geographic view of supply, demand and operational priorities." country={country} updatedAt={summary?.metadata.lastUpdated} action={<div className="header-controls"><button className="button button-outline button-sm"><span className="date-range">Last 30 days</span><ChevronDown size={13} /></button><button className="button button-dark button-sm" onClick={() => downloadCsv(`medcycle-${country.toLowerCase()}-facilities.csv`, rows.map((f) => ({ id: f.id, name: f.name, area: f.area, stock_signal: f.stock, days_of_stock: f.days, status: f.status })))}><Download size={14} /> Export</button></div>} />
    <div className="demo-banner"><span className="demo-banner-icon"><Sparkles size={14} /></span><strong>{apiMode === 'mock' ? 'DEMO DATA' : 'DATA PROVENANCE'}</strong><span>{summary?.metadata.provenance ?? 'Loading source context…'}</span><button title="Data provenance" onClick={() => window.alert(summary?.metadata.provenance ?? 'Provenance is not available yet.') }><CircleHelp size={14} /></button></div>
    {loading && <div className="request-state" role="status">Loading dashboard data…</div>}
    {errorMessage && <div className={`request-state ${error?.permissionDenied ? 'permission-state' : 'error-state'}`} role="alert">{errorMessage}</div>}
    {!loading && !error && data && data.facilitiesMonitored === 0 && <div className="request-state" role="status">No facility data is available for this country.</div>}
    <div className="kpi-grid"><Kpi label="Facilities monitored" value={loading ? '—' : (data?.facilitiesMonitored ?? (country === 'KE' ? 248 : 316)).toLocaleString()} detail="Across permitted reporting areas" icon={Building2} /><Kpi label="Critical shortages" value={loading ? '—' : (data?.criticalShortageFacilities ?? (country === 'KE' ? 18 : 24)).toLocaleString()} detail="Facilities with critical stock status" trend={apiMode === 'mock' ? '−12%' : undefined} icon={AlertTriangle} color="amber" /><Kpi label="Inventory at expiry risk" value={loading ? '—' : (data?.expiryRiskBatches ?? 32).toLocaleString()} detail="Batches within the next 90 days" icon={Clock3} color="red" /><Kpi label="Redistribution opportunities" value={loading ? '—' : (data?.eligibleRedistributionOpportunities ?? 32).toLocaleString()} detail="Eligible model recommendations" icon={PackageCheck} color="blue" /><Kpi label="Resources recovered" value={loading || sustainabilityQuantity == null ? '—' : Number(sustainabilityQuantity).toLocaleString()} detail="Completed or verified quantity; see provenance" icon={Boxes} color="green" /></div>
    <div className="dashboard-grid"><section className="panel map-panel"><div className="panel-heading"><div><h2>Geographic overview</h2><p>{label} · Facility status and resource signals</p></div><div className="map-actions"><button className="icon-button" title="Map filters"><Filter size={15} /></button><button className="icon-button" title="Map options"><MoreHorizontal size={18} /></button></div></div><div className="map-layerbar">{['Facility status', 'Shortage risk', 'Surplus available'].map((item) => <button key={item} className={layer === item ? 'layer-chip active' : 'layer-chip'} onClick={() => setLayer(item)}>{item === 'Facility status' ? <Map size={13} /> : item === 'Shortage risk' ? <AlertTriangle size={13} /> : <PackageCheck size={13} />}{item}</button>)}<span className="layers-control"><Layers3 size={14} /> Facility layer</span></div><div className="dashboard-map"><MapView country={country} activeLayer={layer} onFacility={setSelected} /><div className="map-legend-card"><strong>{layer}</strong><span><i className="dot critical" /> Critical</span><span><i className="dot watch" /> Monitor</span><span><i className="dot healthy" /> Healthy</span></div>{selected && <div className="facility-popover"><button className="close-popover" onClick={() => setSelected(null)}><X size={13} /></button><small>SIMULATED FACILITY</small><b>{selected}</b><span>Facility selected on map</span></div>}</div><div className="map-footer"><span><i className="dot critical" /> {critical.length} critical</span><span><i className="dot watch" /> {rows.filter((f) => f.status === 'watch').length} watch</span><span><i className="dot healthy" /> {rows.filter((f) => f.status === 'healthy').length} healthy</span><Link to="/app/geospatial">Open geospatial view <ArrowRight size={13} /></Link></div></section>
      <section className="panel alerts-panel"><div className="panel-heading"><div><h2>Needs attention</h2><p>Recent operational activity</p></div><Link className="subtle-link" to="/app/alerts">View all <ArrowRight size={13} /></Link></div><div className="alert-list">{(data?.recentActivity ?? []).slice(0, 3).map((event, index) => <div className={`alert-item ${index === 0 ? 'alert-critical' : index === 1 ? 'alert-warn' : 'alert-info'}`} key={event.id}><span className="alert-icon">{event.type === 'transfer' ? <Truck size={15} /> : event.type === 'expiry' ? <Clock3 size={15} /> : <Activity size={15} />}</span><div><b>{event.action}</b><p>{event.description}</p><span className="alert-time">{new Date(event.timestamp).toLocaleString()} · {event.provenance}</span></div><ChevronRight size={16} /></div>)}{!loading && !error && !data?.recentActivity.length && <div className="empty-state">No recent operational activity.</div>}</div><Link className="alert-footer" to="/app/prioritisation">Review priority queue <ArrowRight size={14} /></Link></section></div>
    <div className="lower-grid"><section className="panel chart-panel"><div className="panel-heading"><div><h2>Inventory reporting trend</h2><p>Snapshot observations by date; quantities remain grouped by unit</p></div><button className="period-select">Last 7 periods <ChevronDown size={12} /></button></div><div className="chart-legend"><span><i className="legend-line teal-line" /> Stock snapshot records / illustrative demo signal</span></div><div className="chart-area"><ResponsiveContainer width="100%" height="100%"><AreaChart data={trend} margin={{ top: 8, right: 8, left: -22, bottom: 0 }}><defs><linearGradient id="shortageFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#087f8c" stopOpacity={0.12} /><stop offset="100%" stopColor="#087f8c" stopOpacity={0} /></linearGradient></defs><CartesianGrid stroke="#e8edef" vertical={false} /><XAxis dataKey="week" tickLine={false} axisLine={false} tick={{ fill: '#84919a', fontSize: 10 }} dy={8} /><YAxis tickLine={false} axisLine={false} tick={{ fill: '#84919a', fontSize: 10 }} /><Tooltip contentStyle={{ border: '1px solid #e3e9e9', borderRadius: 6, fontSize: 12, boxShadow: 'none' }} /><Area type="monotone" dataKey="shortage" name="Snapshot records" stroke="#087f8c" strokeWidth={2} fill="url(#shortageFill)" /></AreaChart></ResponsiveContainer>{!loading && trend.length === 0 && <div className="empty-state">No trend data for the selected period.</div>}</div></section>
    <section className="panel facilities-panel"><div className="panel-heading"><div><h2>Facilities to review</h2><p>Ranked by current stock signals · {label}</p></div><Link className="subtle-link" to="/app/facilities">All facilities <ArrowRight size={13} /></Link></div><div className="compact-table"><div className="table-head"><span>FACILITY</span><span>STATUS</span><span>STOCK</span></div>{rows.slice(0, 4).map((f) => <div className="facility-row" key={f.id}><span className="facility-avatar"><Building2 size={14} /></span><span className="facility-name"><b>{f.name}</b><small>{f.area} · {f.type}</small></span><span className={`status-pill ${f.status.toLowerCase()}`}>{f.status.replaceAll('_', ' ')}</span><span className="stock-value">{Number.isFinite(f.days) ? `${f.days}d` : '—'}</span></div>)}{!loading && rows.length === 0 && <div className="empty-state">No facilities are available to review.</div>}</div></section></div>
    <div className="bottom-note"><span><ShieldAlert size={14} /> This workspace provides decision support. Review source data and local protocols before acting.</span><button>Data provenance <ArrowRight size={12} /></button></div>
  </>
}

const moduleContent: Record<string, { title: string; subtitle: string; section: string; description: string }> = {
  '/app/geospatial': { title: 'Geospatial intelligence', subtitle: 'Explore facility signals, areas of need and movement constraints.', section: 'Facility distribution', description: 'Select a facility to review its current simulated resource signals.' },
  '/app/alerts': { title: 'Alerts & priorities', subtitle: 'Review signals that may require operational attention.', section: 'Priority queue', description: 'Signals are simulated and should be reviewed against local reporting.' },
  '/app/inventory': { title: 'Inventory monitoring', subtitle: 'Track stock position, consumption and batch-level availability.', section: 'Commodity inventory', description: 'Search and review facility inventory records.' },
  '/app/expiry': { title: 'Expiry & waste prevention', subtitle: 'Identify at-risk batches early and explore FEFO-aware options.', section: 'Batches approaching expiry', description: 'Potential expiry is an estimate based on simulated batch records.' },
  '/app/forecasting': { title: 'Demand forecasting', subtitle: 'Compare historical consumption with projected resource needs.', section: 'Demand outlook', description: 'Forecast values are illustrative and include uncertainty.' },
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

function DataTable({ country, path }: { country: CountryCode; path: string }) {
  const config = moduleContent[path]
  const [filter, setFilter] = useState('All signals')
  const [search, setSearch] = useState('')
  const [sortAsc, setSortAsc] = useState(true)
  const [records, setRecords] = useState<TableRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)
  useEffect(() => {
    let active = true
    const mockRows: TableRecord[] = path === '/app/inventory' || path === '/app/expiry'
      ? inventoryRows
      : facilities[country].map((facility) => ({ commodity: facility.stock, category: facility.type,
        facility: facility.name, area: facility.area, stock: Math.round(200 + facility.days * 95), days: facility.days,
        status: toTableStatus(facility.status), expiry: '18 Aug 2025' }))
    if (apiMode === 'mock') {
      setRecords(mockRows); setUpdatedAt(null); setError(null); setLoading(false)
      return () => { active = false }
    }
    if (path === '/app/geospatial' || path === '/app/simulation') {
      setRecords([]); setError(null); setLoading(false)
      return () => { active = false }
    }
    setLoading(true); setError(null); setRecords([])
    const loadRows = async () => {
      try {
        if (path === '/app/inventory' || path === '/app/expiry') {
          const result = await inventory(country, path === '/app/expiry')
          if (!active) return
          setUpdatedAt(result.asOf ?? null)
          setRecords(result.results.map((record: InventoryRecord) => ({
            commodity: record.commodity.name, category: record.commodity.categoryName ?? 'Inventory',
            facility: record.facilityName, area: record.administrativeAreaName ?? '',
            stock: Number(record.quantityAvailable), days: record.daysOfStock ?? 0,
            status: toTableStatus(record.stockStatus), expiry: record.expiryDate ?? '—',
          })))
          return
        }
        const layer = path === '/app/facilities' ? 'facilities'
          : path === '/app/prioritisation' ? 'priority'
            : path === '/app/outbreaks' ? 'disease-signals'
              : path === '/app/alerts' ? 'shortage-clusters'
                : path === '/app/logistics' ? 'route-assessments' : null
        if (!layer) {
          throw new ApiError('This module is still using demonstration data and is not connected to a live endpoint.', 0)
        }
        const result = await geographicLayer(country, layer)
        if (!active) return
        setUpdatedAt(result.metadata.lastUpdated)
        setRecords(result.features.map((feature) => ({
          commodity: String(feature.properties.commodity ?? feature.properties.disease ?? feature.properties.accessibility ?? '—'),
          category: String(feature.properties.classification ?? feature.properties.kind ?? 'Operational signal'),
          facility: String(feature.properties.name ?? feature.properties.facility ?? feature.properties.title ?? 'Area signal'),
          area: String(feature.properties.area ?? ''), stock: Number(feature.properties.quantity ?? feature.properties.reportedCases ?? 0),
          days: Number(feature.properties.daysOfStock ?? 0),
          status: toTableStatus(String(feature.properties.status ?? feature.properties.classification ?? 'UNKNOWN')),
          expiry: String(feature.properties.expiryDate ?? '—'),
        })))
      } catch (reason) {
        if (active) setError(reason instanceof ApiError ? reason : new ApiError('Could not load module data.', 0))
      } finally { if (active) setLoading(false) }
    }
    void loadRows()
    return () => { active = false }
  }, [country, path])
  const rows = useMemo(() => records.filter((record) => (filter === 'All signals' || record.status === filter)
    && `${record.commodity} ${record.facility} ${record.area}`.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => sortAsc ? a.days - b.days : b.days - a.days), [records, filter, search, sortAsc])
  return <><PageHeader title={config.title} subtitle={config.subtitle} country={country} updatedAt={updatedAt} /><div className="demo-banner"><span className="demo-banner-icon"><Sparkles size={14} /></span><strong>{apiMode === 'mock' ? 'SIMULATED DATA' : 'SOURCE CONTEXT'}</strong><span>{apiMode === 'mock' ? config.description : 'Live values are scoped to your account. Review provenance and freshness before acting.'}</span></div>
    {loading && <div className="request-state" role="status">Loading {config.section.toLowerCase()}…</div>}
    {error && <div className={`request-state ${error.permissionDenied ? 'permission-state' : 'error-state'}`} role="alert">{error.message}</div>}
    {path === '/app/geospatial' ? <div className="panel module-map-panel"><div className="panel-heading"><div><h2>{config.section}</h2><p>{countryConfig[country].name} · Facility stock status</p></div><span className="layers-control"><Layers3 size={14} /> Facility layer</span></div><div className="module-map"><MapView country={country} activeLayer="Facility status" /></div></div> : path === '/app/simulation' ? <SimulationPanel country={country} /> : <div className="panel data-table-panel"><div className="panel-heading"><div><h2>{config.section}</h2><p>{loading ? 'Loading…' : `${rows.length} visible records · ${countryConfig[country].name}`}</p></div><button className="button button-outline button-sm" onClick={() => downloadCsv(`medcycle-${path.split('/').pop()}.csv`, rows)} disabled={rows.length === 0}><Download size={14} /> Export CSV</button></div><div className="table-tools"><label className="table-search"><Search size={15} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search facilities or commodities" /></label><label className="filter-select"><Filter size={14} /><select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter by signal"><option>All signals</option><option>Critical</option><option>Watch</option><option>Healthy</option></select><ChevronDown size={12} /></label><button className="button button-outline button-sm" onClick={() => setSortAsc(!sortAsc)}><SlidersHorizontal size={14} /> Sort by days of stock</button></div><div className="table-scroll"><table><thead><tr><th>COMMODITY <button onClick={() => setSortAsc(!sortAsc)}><ChevronDown size={12} /></button></th><th>FACILITY</th><th>ADMIN AREA</th><th>QUANTITY</th><th>DAYS OF STOCK <button onClick={() => setSortAsc(!sortAsc)}><ChevronDown size={12} /></button></th><th>STATUS</th><th>EXPIRY DATE</th><th></th></tr></thead><tbody>{rows.map((record, index) => <tr key={`${record.facility}-${index}`}><td><b>{record.commodity}</b><small>{record.category}</small></td><td>{record.facility}</td><td>{record.area}</td><td>{record.stock.toLocaleString()}</td><td><b>{record.days ? `${record.days} days` : '—'}</b></td><td><span className={`status-pill ${record.status.toLowerCase().replaceAll(' ', '-')}`}>{record.status}</span></td><td>{record.expiry}</td><td><button className="row-more" aria-label="Open record"><MoreHorizontal size={17} /></button></td></tr>)}</tbody></table>{!loading && !error && rows.length === 0 && <div className="empty-state">No records match these filters.</div>}</div><div className="table-bottom"><span>Showing {rows.length} of {records.length} records <i>·</i> {apiMode === 'mock' ? 'Illustrative values' : 'Authorised API records'}</span><div><button disabled><ChevronLeft size={14} /></button><button className="page-number">1</button><button disabled><ChevronRight size={14} /></button></div></div></div>}
  </>
}

function SimulationPanel({ country }: { country: CountryCode }) {
  const [scenario, setScenario] = useState('Disease demand increases')
  const [run, setRun] = useState(false)
  return <div className="simulation-grid"><section className="panel scenario-panel"><div className="panel-heading"><div><h2>Configure a scenario</h2><p>Choose an illustrative disruption to explore</p></div><span className="scenario-step">01 / 02</span></div><label className="field-label">SCENARIO TYPE<select value={scenario} onChange={(e) => { setScenario(e.target.value); setRun(false) }}><option>Disease demand increases</option><option>Main road becomes inaccessible</option><option>Supplier delivery is delayed</option><option>Cold-chain capacity is reduced</option><option>Unexpected stock depletion</option></select></label><label className="field-label">DEMAND CHANGE <span>+25%</span><input type="range" min="0" max="100" defaultValue="25" /></label><label className="field-label">FORECAST WINDOW<select><option>Next 30 days</option><option>Next 60 days</option><option>Next 90 days</option></select></label><div className="scenario-footnote"><CircleHelp size={14} /> All scenario inputs and outputs are simulated for demonstration.</div><button className="button button-primary run-button" onClick={() => setRun(true)}><Sparkles size={15} /> Run simulation</button></section><section className="panel scenario-results"><div className="panel-heading"><div><h2>{run ? 'Scenario comparison' : 'Ready to explore'}</h2><p>{run ? `${scenario} · ${countryConfig[country].name}` : 'Configure a scenario to see the potential impact'}</p></div></div>{run ? <div className="scenario-outcomes"><div className="scenario-outcome"><span>FACILITIES AFFECTED</span><strong>+{country === 'KE' ? '12' : '18'}</strong><small>Additional sites with projected shortage</small></div><div className="scenario-outcome"><span>REDISTRIBUTION NEED</span><strong>+340 <i>units</i></strong><small>Potential response requirement</small></div><div className="scenario-outcome"><span>RESPONSE WINDOW</span><strong>8.4 <i>days</i></strong><small>Estimated time to impact</small></div><div className="scenario-chart"><div><b>Potential shortage severity</b><span>Current <strong>Moderate</strong> → Scenario <strong>Elevated</strong></span></div><div className="severity-bars"><i /><i /><i /><i /><i /><i className="filled" /><i className="filled" /><i className="filled" /></div></div><button className="button button-outline button-sm">Compare another scenario <ArrowRight size={14} /></button></div> : <div className="scenario-empty"><span><SlidersHorizontal size={23} /></span><b>See what could change</b><p>Scenario outputs will compare potential shortage severity, affected facilities and redistribution needs.</p></div>}</section></div>
}

function App() {
  const [country, setCountry] = useState<CountryCode>('KE')
  const location = useLocation()
  const path = location.pathname
  return <Routes><Route path="/" element={<Landing />} /><Route path="/app" element={<AppShell country={country} setCountry={setCountry}><Overview country={country} /></AppShell>} /><Route path="/app/overview" element={<AppShell country={country} setCountry={setCountry}><Overview country={country} /></AppShell>} /><Route path="/app/*" element={<AppShell country={country} setCountry={setCountry}>{moduleContent[path] ? <DataTable country={country} path={path} /> : <Overview country={country} />}</AppShell>} /><Route path="*" element={<Landing />} /></Routes>
}

export default App
