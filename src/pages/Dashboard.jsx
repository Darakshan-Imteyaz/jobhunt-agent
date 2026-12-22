import { Activity, Award, Bookmark, Briefcase, CalendarCheck, FileUp, Gauge, Radar, Send, Sparkles, Star, Upload } from 'lucide-react'
import { api } from '../api'
import JobCard from '../components/JobCard'
import { Badge, Button, ErrorBox, Skeleton, useAsync } from '../components/ui'
import { APP_STATUS, APP_ORDER, JOB_STATUS, sourceLabel, timeAgo } from '../components/format'

function Stat({ icon: Icon, label, value, sub, onClick, tone = 'brand' }) {
  return (
    <div className="card stat" onClick={onClick} style={{ cursor: onClick ? 'pointer' : 'default' }}>
      <div className="label"><Icon size={15} color={`var(--${tone})`} />{label}</div>
      <div className="value">{value}</div>
      {sub && <div className="sub">{sub}</div>}
      <Icon className="icon-bg" size={84} />
    </div>
  )
}

export default function Dashboard({ go, onOpenJob, refreshKey, scanning, onScan }) {
  const { data, error, loading, reload } = useAsync(() => api.get('/dashboard'), [refreshKey], { interval: 15000 })
  if (loading && !data) return <Skeleton h={110} n={4} />
  if (error) return <ErrorBox error={error} onRetry={reload} />
  const { stats } = data
  if (!data.has_profile && stats.total_jobs === 0) return <Onboarding go={go} />
  const pipeline = Object.fromEntries(data.pipeline.map((p) => [p.status, p.n]))
  const pipeMax = Math.max(1, ...data.pipeline.map((p) => p.n))
  const srcMax = Math.max(1, ...data.jobs_by_source.map((s) => s.n))
  const last = data.scan.last
  return (
    <div className="col-4">
      <div className="page-head" style={{ marginBottom: 4 }}>
        <div>
          <h1>Dashboard</h1>
          <p>{last ? <>Last scan {timeAgo(last.finished_at || last.started_at)} · {last.new_jobs} new · {last.duplicates} already known · status <b>{last.status}</b></> : 'No scans yet.'}</p>
        </div>
        <Button variant="primary" icon={Radar} loading={scanning} onClick={onScan}>{scanning ? 'Scanning…' : 'Scan now'}</Button>
      </div>

      <div className="grid-4">
        <Stat icon={Briefcase} label="Discovered jobs" value={stats.total_jobs} sub={`${stats.active_jobs} verified active`} onClick={() => go('discover')} />
        <Stat icon={Sparkles} label="New (unseen)" value={stats.new_jobs} sub="Not opened yet" onClick={() => go('discover')} tone="teal" />
        <Stat icon={Star} label="High matches" value={stats.high_match} sub={`Score ≥ ${stats.high_match_threshold}%`} onClick={() => go('recommended')} tone="green" />
        <Stat icon={Gauge} label="Average match" value={stats.avg_match ? `${stats.avg_match}%` : '—'} sub="Across scored jobs" tone="amber" />
        <Stat icon={Bookmark} label="Saved" value={stats.saved} onClick={() => go('saved')} />
        <Stat icon={Send} label="Applications" value={stats.applications} onClick={() => go('applications')} tone="teal" />
        <Stat icon={CalendarCheck} label="Interviews" value={stats.interviews} onClick={() => go('applications')} tone="amber" />
        <Stat icon={Award} label="Offers" value={stats.offers} onClick={() => go('applications')} tone="green" />
      </div>

      <div className="grid-3" style={{ gridTemplateColumns: '2fr 1fr' }}>
        <div className="card">
          <div className="card-head"><h3>Recent discoveries</h3><Button size="sm" variant="ghost" onClick={() => go('discover')}>View all</Button></div>
          <div className="card-body">
            {data.recent_jobs.length ? (
              <div className="job-list">{data.recent_jobs.slice(0, 5).map((j) => <JobCard key={j.id} job={j} onOpen={onOpenJob} onSave={() => onOpenJob(j.id)} />)}</div>
            ) : <p className="muted">Nothing discovered yet — run a scan.</p>}
          </div>
        </div>
        <div className="col-4">
          <div className="card">
            <div className="card-head"><h3>Application pipeline</h3></div>
            <div className="card-body col">
              {data.pipeline.length === 0 && <p className="muted small">Track jobs to see your pipeline here.</p>}
              {APP_ORDER.filter((s) => pipeline[s]).map((s) => (
                <div key={s} className="bar-row">
                  <span>{APP_STATUS[s].label}</span>
                  <div className="bar-track"><div className="bar-fill" style={{ width: `${(pipeline[s] / pipeMax) * 100}%` }} /></div>
                  <b className="small" style={{ textAlign: 'right' }}>{pipeline[s]}</b>
                </div>
              ))}
            </div>
          </div>
          <div className="card">
            <div className="card-head"><h3>Source health</h3><Button size="sm" variant="ghost" onClick={() => go('sources')}>Manage</Button></div>
            <div className="card-body col">
              <div className="chips">
                {Object.entries(data.source_health).map(([k, n]) => (
                  <Badge key={k} tone={{ working: 'green', degraded: 'amber', failing: 'red', needs_config: 'blue' }[k]}>{n} {k.replace('_', ' ')}</Badge>
                ))}
              </div>
              {data.jobs_by_source.map((s) => (
                <div key={s.source} className="bar-row">
                  <span className="truncate">{sourceLabel(s.source)}</span>
                  <div className="bar-track"><div className="bar-fill" style={{ width: `${(s.n / srcMax) * 100}%`, background: 'var(--teal)' }} /></div>
                  <b className="small" style={{ textAlign: 'right' }}>{s.n}</b>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head"><div className="row"><Activity size={16} /><h3>Recent scans</h3></div><Button size="sm" variant="ghost" onClick={() => go('scans')}>Scan activity</Button></div>
          <table className="table">
            <tbody>
              {data.scans.length === 0 && <tr><td className="muted">No scans yet.</td></tr>}
              {data.scans.map((s) => (
                <tr key={s.id}>
                  <td><Badge tone={{ completed: 'green', partial: 'amber', failed: 'red', running: 'brand', interrupted: 'amber', cancelled: '' }[s.status]}>{s.status}</Badge></td>
                  <td className="small">{timeAgo(s.started_at)} · {s.trigger}</td>
                  <td className="small"><b>{s.new_jobs}</b> new · {s.duplicates} known · {s.errors} errors</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <div className="card-head"><h3>Recent activity</h3></div>
          <div className="card-body col">
            {[...data.status_changes.map((h) => ({ t: h.checked_at, el: <><b>{h.title}</b> <span className="muted">{h.company_name}</span> → <Badge tone={JOB_STATUS[h.status]?.tone}>{JOB_STATUS[h.status]?.label}</Badge></>, id: `s${h.id}`, job: h.job_id })),
              ...data.application_events.map((e) => ({ t: e.at, el: <><b>{e.title}</b> <span className="muted">{e.company_name}</span> → <Badge tone={APP_STATUS[e.to_status]?.tone}>{APP_STATUS[e.to_status]?.label}</Badge></>, id: `a${e.id}` }))]
              .sort((a, b) => (a.t < b.t ? 1 : -1)).slice(0, 8).map((x) => (
                <div key={x.id} className="row between small" style={{ cursor: x.job ? 'pointer' : 'default' }} onClick={() => x.job && onOpenJob(x.job)}>
                  <span className="truncate">{x.el}</span><span className="tiny muted nowrap">{timeAgo(x.t)}</span>
                </div>
              ))}
            {data.status_changes.length + data.application_events.length === 0 && <p className="muted small">Status changes and application updates will appear here.</p>}
          </div>
        </div>
      </div>
    </div>
  )
}

function Onboarding({ go }) {
  return (
    <div className="col-4">
      <div className="hero">
        <div className="row-3">
          <div className="brand-logo" style={{ width: 48, height: 48, borderRadius: 14 }}><Radar size={26} color="#fff" /></div>
          <div>
            <h1 style={{ fontSize: 28 }}>Welcome to JobHunt Agent</h1>
            <p className="text-2 mt-2" style={{ maxWidth: 680 }}>
              Your private, local job-search assistant. It discovers jobs across many legitimate sources worldwide, merges duplicates into one card,
              explains how well each one matches you, keeps checking whether they're still open, and tracks your applications — all on this computer.
            </p>
          </div>
        </div>
        <div className="steps">
          <div className="step"><div className="n">1</div><h3>Upload your resume</h3><p className="small text-2 mt-2">PDF or DOCX. It's analysed locally and never uploaded.</p></div>
          <div className="step"><div className="n">2</div><h3>Confirm roles & preferences</h3><p className="small text-2 mt-2">Edit suggested target roles, skills, locations and filters.</p></div>
          <div className="step"><div className="n">3</div><h3>Scan & get matches</h3><p className="small text-2 mt-2">Scheduled scans run while the app is open; you're notified only about genuinely new jobs.</p></div>
        </div>
        <div className="row mt-6">
          <Button variant="primary" icon={Upload} onClick={() => go('profile')}>Upload resume</Button>
          <Button icon={FileUp} onClick={() => go('preferences')}>Set search preferences</Button>
          <Button variant="ghost" onClick={() => go('sources')}>See job sources</Button>
        </div>
      </div>
    </div>
  )
}
