import { useCallback, useEffect, useState } from 'react'
import {
  Activity, Bell, Bookmark, Building2, FileUser, LayoutDashboard, Menu, Moon, Pause, Play, Plug, Radar, Search, Send, Settings as SettingsIcon,
  SlidersHorizontal, Sparkles, Sun, Users,
} from 'lucide-react'
import { api } from './api'
import JobDetail from './components/JobDetail'
import { Button, useAsync, useToast } from './components/ui'
import Applications from './pages/Applications'
import { Companies, Contacts } from './pages/Companies'
import Dashboard from './pages/Dashboard'
import JobsPage from './pages/Jobs'
import Notifications, { NotificationList } from './pages/Notifications'
import Preferences from './pages/Preferences'
import Profile from './pages/Profile'
import Scans from './pages/Scans'
import Settings from './pages/Settings'
import Sources from './pages/Sources'

const NAV = [
  ['Overview', [['dashboard', 'Dashboard', LayoutDashboard]]],
  ['Jobs', [['discover', 'Discover jobs', Search], ['recommended', 'Recommended', Sparkles], ['saved', 'Saved jobs', Bookmark], ['applications', 'Applications', Send]]],
  ['Research', [['companies', 'Companies', Building2], ['contacts', 'Recruiter contacts', Users]]],
  ['You', [['profile', 'Resume & profile', FileUser], ['preferences', 'Search preferences', SlidersHorizontal]]],
  ['Agent', [['scans', 'Scan activity', Activity], ['notifications', 'Notifications', Bell], ['sources', 'Sources', Plug], ['settings', 'Settings', SettingsIcon]]],
]

function useTheme() {
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'system')
  useEffect(() => {
    localStorage.setItem('theme', theme)
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => document.documentElement.setAttribute('data-theme', theme === 'system' ? (mq.matches ? 'dark' : 'light') : theme)
    apply()
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [theme])
  return [theme, setTheme]
}

export default function App() {
  const toast = useToast()
  const [page, setPage] = useState(() => window.location.hash.slice(1) || 'dashboard')
  const [jobId, setJobId] = useState(null)
  const [companyId, setCompanyId] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [theme, setTheme] = useTheme()
  const [bellOpen, setBellOpen] = useState(false)
  const [navOpen, setNavOpen] = useState(false) // slide-out sidebar on narrow screens
  const bump = useCallback(() => setRefreshKey((k) => k + 1), [])
  const boot = useAsync(() => api.get('/bootstrap'), [refreshKey])
  const tax = useAsync(() => api.get('/taxonomy'), [])
  const scan = useAsync(() => api.get('/scans/current'), [refreshKey], { interval: 4000 })
  const notifs = useAsync(() => api.get('/notifications?limit=15'), [refreshKey], { interval: 15000 })
  const counts = useAsync(() => api.get('/dashboard'), [refreshKey], { interval: 30000 })
  const [wasRunning, setWasRunning] = useState(false)

  useEffect(() => { window.location.hash = page }, [page])
  useEffect(() => {
    const running = !!scan.data?.running
    if (wasRunning && !running) {
      const last = scan.data?.last
      if (last) toast(`Scan ${last.status}: ${last.new_jobs} new job(s), ${last.duplicates} already known${last.errors ? `, ${last.errors} source error(s)` : ''}`, last.errors ? 'info' : 'success')
      bump()
    }
    setWasRunning(running)
  }, [scan.data?.running]) // eslint-disable-line react-hooks/exhaustive-deps

  const startScan = async () => {
    try {
      await api.post('/scans', {})
      toast('Scan started — sources are searched in the background', 'info')
      scan.reload(true)
    } catch (e) {
      toast(e.message, 'error')
      if (e.status === 400) setPage('profile')
    }
  }
  const togglePause = async () => {
    await api.post('/pause', { paused: !scan.data?.paused })
    scan.reload(true)
    boot.reload(true)
  }
  const go = (p) => { setPage(p); setBellOpen(false); setNavOpen(false) }
  const openJob = (id) => { setJobId(id); setBellOpen(false) }
  const openCompany = (id) => { setJobId(null); setCompanyId(id); setPage('companies') }
  const st = counts.data?.stats
  const unread = notifs.data?.unread || 0
  const scanning = !!scan.data?.running
  const common = { onOpenJob: openJob, refreshKey, onChanged: bump, go, taxonomy: tax.data, scanning, onScan: startScan }

  return (
    <div className={`shell ${navOpen ? 'nav-open' : ''}`}>
      {navOpen && <div className="nav-scrim" onClick={() => setNavOpen(false)} aria-hidden="true" />}
      <nav className="sidebar" aria-label="Main">
        <div className="brand">
          <div className="brand-logo"><Radar size={17} color="#fff" /></div>
          <div>JobHunt Agent<small>Local · private · AI-optional</small></div>
        </div>
        {NAV.map(([group, items]) => (
          <div key={group}>
            <div className="nav-label">{group}</div>
            {items.map(([k, label, Icon]) => {
              const count = k === 'discover' ? st?.new_jobs : k === 'recommended' ? st?.high_match : k === 'saved' ? st?.saved : k === 'notifications' ? unread : null
              return (
                <button key={k} className={`nav-item ${page === k ? 'active' : ''}`} onClick={() => go(k)} aria-current={page === k ? 'page' : undefined}>
                  <Icon size={17} />{label}
                  {count ? <span className={`count ${k === 'discover' || k === 'notifications' ? 'hot' : ''}`}>{count > 999 ? '999+' : count}</span> : null}
                </button>
              )
            })}
          </div>
        ))}
        <div className="sidebar-foot">
          v{boot.data?.version || '…'} · {boot.data?.ai_enabled ? 'local AI on' : 'algorithmic mode'}
          <div>Runs only while this app is open.</div>
        </div>
      </nav>

      <div className="main">
        <header className="topbar">
          <button className="btn btn-ghost btn-icon nav-toggle" onClick={() => setNavOpen((o) => !o)} aria-label="Open navigation" aria-expanded={navOpen}>
            <Menu size={18} />
          </button>
          <div className="grow row topbar-status">
            {scanning ? (
              <span className="row small"><span className="spinner" /> Scanning {scan.data?.current?.search_profile ? `“${scan.data.current.search_profile}”` : ''} · {scan.data?.current?.phase}</span>
            ) : scan.data?.paused ? (
              <span className="small" style={{ color: 'var(--amber)' }}>Background work paused</span>
            ) : (
              <span className="small muted">{scan.data?.last ? `Last scan: ${scan.data.last.new_jobs} new · ${scan.data.last.status}` : 'No scans yet'}</span>
            )}
          </div>
          <Button variant="ghost" icon={scan.data?.paused ? Play : Pause} onClick={togglePause} title={scan.data?.paused ? 'Resume background work' : 'Pause background work'}>
            {scan.data?.paused ? 'Resume' : 'Pause'}
          </Button>
          <Button variant="primary" icon={Radar} loading={scanning} disabled={scan.data?.paused} onClick={startScan}>{scanning ? 'Scanning…' : 'Scan now'}</Button>
          <div className="rel">
            <Button variant="ghost" icon={Bell} onClick={() => setBellOpen((o) => !o)} aria-label={`Notifications (${unread} unread)`} />
            {unread > 0 && <span className="notif-dot" />}
            {bellOpen && (
              <div className="popover">
                <div className="row between" style={{ padding: '10px 14px', borderBottom: '1px solid var(--line)' }}>
                  <b>Notifications</b>
                  <Button size="sm" variant="ghost" onClick={() => go('notifications')}>See all</Button>
                </div>
                <NotificationList compact items={notifs.data?.items || []} onOpenJob={openJob}
                  onRead={async (n) => { if (!n.read_at) { await api.post(`/notifications/${n.id}/read`); notifs.reload(true) } }} />
              </div>
            )}
          </div>
          <Button variant="ghost" icon={document.documentElement.getAttribute('data-theme') === 'dark' ? Sun : Moon}
            onClick={() => setTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark')} aria-label="Toggle theme" />
        </header>

        <main className="content" onClick={() => bellOpen && setBellOpen(false)}>
          {boot.data?.basics_missing?.length > 0 && boot.data?.has_profile && page !== 'profile' && (
            <div className="alert warn" style={{ marginBottom: 16, alignItems: 'center' }}>
              <span className="grow">Add your <b>{boot.data.basics_missing.join(', ')}</b> so searches only return jobs in your field and region.</span>
              <Button size="sm" variant="primary" onClick={() => go('profile')}>Complete profile</Button>
            </div>
          )}
          {page === 'dashboard' && <Dashboard {...common} />}
          {['discover', 'recommended', 'saved'].includes(page) && <JobsPage key={page} view={page} {...common} />}
          {page === 'applications' && <Applications {...common} />}
          {page === 'companies' && <Companies {...common} openCompanyId={companyId} setOpenCompanyId={setCompanyId} />}
          {page === 'contacts' && <Contacts {...common} setOpenCompanyId={setCompanyId} />}
          {page === 'profile' && <Profile {...common} />}
          {page === 'preferences' && <Preferences {...common} />}
          {page === 'scans' && <Scans {...common} scan={scan.data} onChanged={() => { bump(); scan.reload(true) }} />}
          {page === 'notifications' && <Notifications {...common} />}
          {page === 'sources' && <Sources {...common} />}
          {page === 'settings' && <Settings {...common} theme={theme} setTheme={setTheme} />}
        </main>
      </div>

      {jobId && <JobDetail id={jobId} onClose={() => setJobId(null)} onChanged={bump} onOpenCompany={openCompany} />}
    </div>
  )
}
