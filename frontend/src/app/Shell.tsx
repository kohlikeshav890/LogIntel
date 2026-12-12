import { useQuery } from '@tanstack/react-query'
import { Activity, Boxes, ChevronRight, ClipboardList, Cpu, Database, LayoutDashboard, Menu, ScanSearch, Terminal, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { ApiError } from '../api/client'
import { healthQuery } from '../api/queries'
import { Pill } from '../components/ui'

const sections = [
  { name: 'Workspace', items: [
    { name: 'Overview', icon: LayoutDashboard, url: '/' },
    { name: 'Analyses', icon: ClipboardList, url: '/analyses' },
    { name: 'Investigate', icon: ScanSearch, url: '/investigate' },
  ] },
  { name: 'Research', items: [
    { name: 'Evaluation', icon: Activity, url: '/evaluation' },
    { name: 'Model', icon: Cpu, url: '/model' },
    { name: 'Structured predict', icon: Terminal, url: '/predict' },
    { name: 'EvidenceCore', icon: Boxes },
  ] },
]

export function useReadiness() {
  const query = useQuery(healthQuery)
  const error = query.error instanceof ApiError ? query.error : null
  const connected = query.isError ? (error?.status != null ? 'reachable' : 'offline') : query.data ? 'connected' : 'checking'
  const model = query.isError ? (error?.code === 'model_unavailable' ? 'unavailable' : 'unknown') : query.data ? 'ready' : 'checking'
  return { ...query, connected, model } as const
}

export function ReadinessPills() {
  const { connected, model } = useReadiness()
  const connectionText = { online: 'API online', reachable: 'API reachable', offline: 'API offline', checking: 'Checking API' }
  const modelText = { ready: 'Model ready', unavailable: 'Model unavailable', unknown: 'Model status unknown', checking: 'Checking model' }
  return <div className="readiness" aria-label="Service status" aria-live="polite">
    <Pill tone={connected === 'connected' || connected === 'reachable' ? 'green' : connected === 'offline' ? 'red' : 'neutral'}>
      {connectionText[connected === 'connected' ? 'online' : connected]}
    </Pill>
    <Pill tone={model === 'ready' ? 'green' : model === 'checking' ? 'neutral' : 'amber'}>{modelText[model]}</Pill>
  </div>
}

export function Shell() {
  const [showNav, setShowNav] = useState(false)
  const { pathname } = useLocation()
  const previousPath = useRef(pathname)
  const main = useRef<HTMLElement>(null)
  const navToggle = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (previousPath.current === pathname) return
    previousPath.current = pathname
    main.current?.focus()
    window.scrollTo({ top: 0, left: 0, behavior: 'instant' })
  }, [pathname])
  const nested = pathname.startsWith('/analyses/')
  const page = breadcrumb(pathname)

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">Skip to content</a>
    <aside className={`sidebar${showNav ? ' nav-open' : ''}`}>
      <div className="brand-row">
        <Link className="brand" to="/" onClick={() => setShowNav(false)}><span className="brand-mark"><Activity size={22} aria-hidden="true" /></span>LogIntel</Link>
        <button ref={navToggle} className="icon-button nav-toggle" type="button" aria-label={showNav ? 'Close navigation' : 'Open navigation'} aria-controls="primary-navigation" aria-expanded={showNav} onClick={() => setShowNav(!showNav)}>
          {showNav ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
        </button>
      </div>
      <nav id="primary-navigation" aria-label="Primary navigation" onKeyDown={(event) => {
        if (event.key === 'Escape' && showNav) {
          setShowNav(false)
          navToggle.current?.focus()
        }
      }}>
        {sections.map(({ name, items }) => <div className="nav-section" key={name}>
          <h2>{name}</h2>
          {items.map(({ name, icon: Icon, url }) => url
            ? <NavLink className="nav-item" end={url === '/'} key={name} to={url} onClick={() => setShowNav(false)}><Icon size={17} aria-hidden="true" />{name}</NavLink>
            : /^\/analyses\/[^/]+\/sessions\/[^/]+$/.test(pathname)
              ? <a className="nav-item" key={name} href="#evidencecore" onClick={() => setShowNav(false)}><Icon size={17} aria-hidden="true" />{name}</a>
              : <Link className="nav-item" key={name} to="/investigate?workflow=evidencecore" onClick={() => setShowNav(false)}><Icon size={17} aria-hidden="true" />{name}</Link>)}
        </div>)}
      </nav>
      <div className="sidebar-footer"><Database size={16} aria-hidden="true" /><div>Local workspace<small>HDFS log analysis</small></div></div>
    </aside>
    <div className="app-content">
      <header className="topbar">
        <nav className="breadcrumbs" aria-label="Breadcrumb">
          {nested ? <Link to="/analyses">Analyses</Link> : <span>Workspace</span>}
          <ChevronRight size={14} aria-hidden="true" /><span aria-current="page">{page}</span>
        </nav>
        <ReadinessPills />
      </header>
      <main ref={main} className="container" id="main-content" tabIndex={-1}><Outlet /></main>
    </div>
  </div>
}

function breadcrumb(pathname: string) {
  switch (pathname) {
    case '/': return 'Overview'
    case '/analyses': return 'Analyses'
    case '/analyses/new': return 'New analysis'
    case '/investigate': return 'Investigate'
    case '/evaluation': return 'Evaluation'
    case '/model': return 'Model inspector'
    case '/predict': return 'Structured prediction'
  }
  if (/^\/analyses\/[^/]+\/sessions\/[^/]+$/.test(pathname)) return 'Session investigation'
  if (pathname.endsWith('/sessions')) return 'Session explorer'
  if (pathname.endsWith('/logs')) return 'Raw evidence'
  return /^\/analyses\/[^/]+$/.test(pathname) ? 'Summary' : 'Page unavailable'
}
