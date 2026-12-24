import { useEffect, useState } from 'react'
import { Bookmark, CheckCheck, Download, Inbox, MapPin, Search, Sparkles, Target } from 'lucide-react'
import { api, qs } from '../api'
import JobCard from '../components/JobCard'
import { Button, Empty, ErrorBox, Pager, Skeleton, useAsync, useToast } from '../components/ui'
import { SOURCE_LABELS } from '../components/format'
import ImportDialog from './ImportDialog'

const VIEWS = {
  discover: { title: 'Discover jobs', sub: 'Every opportunity found for you — one card per real vacancy, merged across all sources.', icon: Search },
  recommended: { title: 'Recommended', sub: 'Active jobs that match your profile and preferences best.', icon: Sparkles },
  saved: { title: 'Saved jobs', sub: 'Jobs you saved or marked as interesting.', icon: Bookmark },
}

const LOCATION_SUGGESTIONS = ['India', 'Remote', 'Bangalore', 'Hyderabad', 'Pune', 'Mumbai', 'Delhi', 'Gurgaon', 'Noida', 'Chennai', 'Kolkata',
  'Ahmedabad', 'Jaipur', 'Kochi', 'Chandigarh', 'Indore', 'Coimbatore', 'United States', 'United Kingdom', 'Germany', 'Netherlands', 'Canada',
  'Australia', 'UAE', 'Dubai', 'Singapore', 'London', 'Berlin', 'Amsterdam', 'Toronto', 'New York', 'San Francisco']
const EXPERIENCE_OPTIONS = [['', 'Any experience'], ['mine', 'Match my experience (±1 yr)'], ['fresher', 'Fresher (0–1 yrs)'], ['0-1', '0–1 years'],
  ['1-2', '1–2 years'], ['2-3', '2–3 years'], ['3-5', '3–5 years'], ['5-8', '5–8 years'], ['8+', '8+ years']]

// Location, experience and the profile-match toggle are remembered across views and app restarts.
// Read on every mount (not once at import), otherwise switching pages brought back stale values.
const loadSaved = () => { try { return JSON.parse(localStorage.getItem('jobFilters') || '{}') } catch { return {} } }

export default function JobsPage({ view, onOpenJob, refreshKey, onChanged, go, scanning, onScan }) {
  const toast = useToast()
  const [filters, setFilters] = useState(() => {
    const saved = loadSaved()
    return { q: '', status: '', source: '', work_mode: '', kind: '', employment_type: '', min_score: '', new_only: false,
      include_closed: false, sort: view === 'recommended' ? 'score' : 'newest', location: saved.location || '', experience: saved.experience || '',
      include_unknown_exp: saved.include_unknown_exp ?? true, profile_only: saved.profile_only ?? true }
  })
  const [page, setPage] = useState(1)
  const [importing, setImporting] = useState(false)
  const [q, setQ] = useState('')
  const [loc, setLoc] = useState(filters.location)
  useEffect(() => {
    const t = setTimeout(() => setFilters((f) => ({ ...f, q, location: loc })), 300)
    return () => clearTimeout(t)
  }, [q, loc])
  useEffect(() => {
    localStorage.setItem('jobFilters', JSON.stringify({ location: filters.location, experience: filters.experience,
      include_unknown_exp: filters.include_unknown_exp, profile_only: filters.profile_only }))
  }, [filters.location, filters.experience, filters.include_unknown_exp, filters.profile_only])
  useEffect(() => setPage(1), [filters, view])
  const query = { view, page, page_size: 25, ...filters, include_unknown_exp: filters.include_unknown_exp ? '' : 'false',
    profile_only: filters.profile_only && view !== 'recommended' ? 'true' : '' }
  const { data, error, loading, reload } = useAsync(() => api.get(`/jobs${qs(query)}`), [view, page, filters, refreshKey])
  const myYears = data?.my_experience_years
  const meta = VIEWS[view]
  const set = (k) => (e) => setFilters({ ...filters, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  const save = async (job) => {
    try {
      if (job.application_status) return onOpenJob(job.id)
      await api.post('/applications', { job_id: job.id, status: 'saved' })
      toast('Saved to your jobs', 'success')
      reload(true)
      onChanged?.()
    } catch (e) {
      toast(e.message, 'error')
    }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>{meta.title}</h1>
          <p>{meta.sub}</p>
        </div>
        <div className="row">
          {view === 'discover' && (
            <>
              <Button icon={CheckCheck} onClick={async () => { await api.post('/jobs/seen-all'); reload(true); onChanged?.() }}>Mark all seen</Button>
              <Button icon={Download} onClick={() => setImporting(true)}>Import job / alert</Button>
            </>
          )}
        </div>
      </div>

      <div className="card card-body row wrap" style={{ gap: 10, marginBottom: 16 }}>
        <div className="search-input grow" style={{ minWidth: 220 }}>
          <Search size={15} />
          <input className="input" placeholder="Search title, company, description…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search jobs" />
        </div>
        <div className="search-input" style={{ width: 230 }}>
          <MapPin size={15} />
          <input className="input" list="location-suggestions" placeholder="City or country, e.g. Pune, India" value={loc}
            onChange={(e) => setLoc(e.target.value)} aria-label="Location" title="Separate several places with commas. Spelling variants like Bengaluru/Bangalore are understood." />
          <datalist id="location-suggestions">{LOCATION_SUGGESTIONS.map((s) => <option key={s} value={s} />)}</datalist>
        </div>
        <select className="select" style={{ width: 190 }} value={filters.experience} onChange={set('experience')} aria-label="Experience">
          {EXPERIENCE_OPTIONS.map(([v, l]) => (
            <option key={v} value={v}>{v === 'mine' ? (myYears != null ? `Match my experience (${myYears} ±1 yrs)` : 'Match my experience (set it in Profile)') : l}</option>
          ))}
        </select>
        {filters.experience && (
          <label className="check" title="Many listings don't state required years or seniority">
            <input type="checkbox" checked={filters.include_unknown_exp} onChange={set('include_unknown_exp')} />Include jobs without stated experience
          </label>
        )}
        <select className="select" style={{ width: 150 }} value={filters.work_mode} onChange={set('work_mode')} aria-label="Work mode">
          <option value="">Any work mode</option><option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="onsite">On-site</option>
        </select>
        <select className="select" style={{ width: 160 }} value={filters.source} onChange={set('source')} aria-label="Source">
          <option value="">All sources</option>
          {Object.entries(SOURCE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select className="select" style={{ width: 150 }} value={filters.status} onChange={set('status')} aria-label="Status">
          <option value="">{view === 'discover' ? 'Open jobs' : 'Any status'}</option>
          <option value="active">Active</option><option value="unknown">Not verified</option><option value="requires_verification">Needs verification</option>
          <option value="closed">Closed</option><option value="expired">Expired</option><option value="unavailable">Unavailable</option>
        </select>
        <select className="select" style={{ width: 130 }} value={filters.kind} onChange={set('kind')} aria-label="Type">
          <option value="">Jobs & posts</option><option value="job">Job listings</option><option value="post">Hiring posts</option>
        </select>
        <select className="select" style={{ width: 130 }} value={filters.min_score} onChange={set('min_score')} aria-label="Minimum match">
          <option value="">{view === 'recommended' ? 'Match ≥ 60%' : 'Any match'}</option>
          {[50, 60, 70, 80, 90].map((n) => <option key={n} value={n}>Match ≥ {n}%</option>)}
        </select>
        <select className="select" style={{ width: 140 }} value={filters.sort} onChange={set('sort')} aria-label="Sort">
          <option value="newest">Newest found</option><option value="score">Best match</option><option value="posted">Recently posted</option><option value="company">Company A–Z</option>
        </select>
        {view !== 'recommended' && (
          <label className="check" title="Only your job titles, region, experience (±1 year) and exclusions from Resume & profile">
            <input type="checkbox" checked={filters.profile_only} onChange={set('profile_only')} />Only jobs matching my profile
          </label>
        )}
        {view === 'discover' && <label className="check"><input type="checkbox" checked={filters.new_only} onChange={set('new_only')} />New only</label>}
        {view === 'discover' && <label className="check"><input type="checkbox" checked={filters.include_closed} onChange={set('include_closed')} />Include closed (history)</label>}
      </div>

      <ErrorBox error={error} onRetry={reload} />
      {loading && !data ? <Skeleton h={96} n={5} /> : data && data.items.length === 0 ? (
        <EmptyJobs view={view} filters={filters} go={go} scanning={scanning} onScan={onScan} />
      ) : data && (
        <>
          <div className="row between" style={{ marginBottom: 8 }}>
            <span className="small muted">{data.total} {data.total === 1 ? 'result' : 'results'}</span>
          </div>
          <div className="job-list">
            {data.items.map((j) => <JobCard key={j.id} job={j} onOpen={onOpenJob} onSave={save} />)}
          </div>
          <Pager page={page} pageSize={25} total={data.total} onPage={setPage} />
        </>
      )}
      {importing && <ImportDialog onClose={() => setImporting(false)} onDone={() => { reload(true); onChanged?.() }} onOpenJob={onOpenJob} />}
    </div>
  )
}

function EmptyJobs({ view, filters, go, scanning, onScan }) {
  const filtered = filters.q || filters.status || filters.source || filters.work_mode || filters.kind || filters.min_score || filters.new_only || filters.location || filters.experience
  if (filtered || (filters.profile_only && view !== 'recommended')) return (
    <Empty icon={Search} title="No jobs match these filters" action={<Button onClick={() => go('profile')}>Review job titles & region</Button>}>
      {filters.profile_only ? 'Only jobs matching your job titles, region and experience (±1 year) are shown. Run a scan, or untick “Only jobs matching my profile” to see everything found. ' : 'Try removing a filter or widening your search. '}
      {filters.location && <> To find more jobs in <b>{filters.location}</b>, add it in Search preferences and run a scan — many sources are searched per location.</>}
    </Empty>
  )
  if (view === 'saved') return <Empty icon={Bookmark} title="No saved jobs yet">Use the bookmark on any job card to keep it here.</Empty>
  if (view === 'recommended')
    return <Empty icon={Target} title="No strong matches yet" action={<Button onClick={() => go('profile')}>Review profile & target roles</Button>}>
      Recommendations appear once jobs scoring 60% or more have been discovered. Adding skills and target roles improves matching.
    </Empty>
  return (
    <Empty icon={Inbox} title="No jobs discovered yet" action={<Button variant="primary" loading={scanning} onClick={onScan}>Run a scan now</Button>}>
      Run a scan to search all enabled sources, or import a job link, pasted post or job-alert e-mail.
    </Empty>
  )
}
