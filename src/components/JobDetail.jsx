import { useEffect, useState } from 'react'
import {
  AlertTriangle, BadgeCheck, Bookmark, Brain, Building2, CheckCircle2, ExternalLink, EyeOff, GitMerge, Link2, Mail, MapPin, RefreshCw,
  ShieldCheck, Sparkles, Split, User, XCircle,
} from 'lucide-react'
import { api, openUrl } from '../api'
import { Alert, Badge, Button, Drawer, Loading, Logo, ScoreRing, useToast } from './ui'
import { APP_STATUS, EMP_TYPE, JOB_STATUS, WORK_MODE, fmtDate, fmtDateTime, fmtExperience, fmtSalary, sourceLabel, timeAgo, toLocalInput, fromLocalInput } from './format'

const VERIFY = { verified: ['Verified', 'green'], publicly_listed: ['Publicly listed', 'blue'], unverified: ['Unverified', 'amber'] }

export default function JobDetail({ id, onClose, onChanged, onOpenCompany }) {
  const toast = useToast()
  const [job, setJob] = useState(null)
  const [error, setError] = useState(null)
  const [tab, setTab] = useState('overview')
  const [busy, setBusy] = useState('')

  const load = async () => {
    try {
      setJob(await api.get(`/jobs/${id}`))
    } catch (e) {
      setError(e)
    }
  }
  useEffect(() => {
    load()
    api.post(`/jobs/${id}/seen`).then(() => onChanged?.()).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])

  const act = async (key, fn, okMsg) => {
    setBusy(key)
    try {
      const r = await fn()
      if (okMsg) toast(typeof okMsg === 'function' ? okMsg(r) : okMsg, 'success')
      await load()
      onChanged?.()
    } catch (e) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }

  if (error) return <Drawer onClose={onClose} head={<h2>Job</h2>}><Alert kind="error">{error.message}</Alert></Drawer>
  if (!job) return <Drawer onClose={onClose} head={<h2>Loading…</h2>}><Loading /></Drawer>

  const st = JOB_STATUS[job.status] || JOB_STATUS.unknown
  const m = job.match
  const head = (
    <div className="row-3" style={{ alignItems: 'flex-start' }}>
      <Logo name={job.company_name || job.author_name} url={job.company?.logo_url} size={52} />
      <div className="grow">
        <div className="row wrap" style={{ gap: 6 }}>
          <h2 style={{ fontSize: 20 }}>{job.title}</h2>
          {job.kind === 'post' && <Badge tone="blue">Hiring post</Badge>}
          <Badge tone={st.tone} title={job.status_reason}>{st.label}</Badge>
        </div>
        <div className="job-meta" style={{ fontSize: 13.5 }}>
          {job.company_name ? (
            <a onClick={() => job.company_id && onOpenCompany?.(job.company_id)} style={{ cursor: job.company_id ? 'pointer' : 'default' }}>
              <Building2 size={14} /> {job.company_name}
            </a>
          ) : <span><Building2 size={14} /> Company not stated</span>}
          {job.location_text && <span><MapPin size={14} />{job.location_text}</span>}
          {job.work_mode && <span>{WORK_MODE[job.work_mode]}</span>}
          {job.employment_type && <span>{EMP_TYPE[job.employment_type] || job.employment_type}</span>}
          {fmtExperience(job.experience_min, job.experience_max) && <span>{fmtExperience(job.experience_min, job.experience_max)} experience</span>}
          {fmtSalary(job) && <span>{fmtSalary(job)}</span>}
        </div>
        <div className="row wrap mt-3">
          {(job.apply_url || job.sources[0]?.url) && (
            <Button variant="primary" icon={ExternalLink} onClick={() => openUrl(job.apply_url || job.sources[0].url)}>
              {job.kind === 'post' ? 'Open original post' : 'Apply on original site'}
            </Button>
          )}
          <SaveMenu job={job} onDone={() => { load(); onChanged?.() }} />
          <Button icon={RefreshCw} loading={busy === 'check'} onClick={() => act('check', () => api.post(`/jobs/${id}/check`), (r) => `Status check: ${r.reason}`)}>
            Check status
          </Button>
          <Button variant="ghost" icon={EyeOff} onClick={() => act('hide', () => api.post(`/jobs/${id}/hide?hidden=true`), 'Job hidden').then(onClose)}>
            Hide
          </Button>
        </div>
      </div>
      <ScoreRing score={job.match_score} lg />
    </div>
  )

  return (
    <Drawer onClose={onClose} head={head}>
      <div className="tabs">
        {[['overview', 'Overview'], ['match', 'Match analysis'], ['company', 'Company & contacts'], ['sources', `Sources (${job.sources.length})`], ['history', 'Status history'], ['tracking', 'Tracking & notes']].map(([k, l]) => (
          <button key={k} className={`tab ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>

      {tab === 'overview' && <Overview job={job} />}
      {tab === 'match' && <MatchTab job={job} m={m} busy={busy} act={act} />}
      {tab === 'company' && <CompanyTab job={job} onOpenCompany={onOpenCompany} act={act} busy={busy} />}
      {tab === 'sources' && <SourcesTab job={job} act={act} />}
      {tab === 'history' && <HistoryTab job={job} act={act} />}
      {tab === 'tracking' && <TrackingTab job={job} reload={() => { load(); onChanged?.() }} />}
    </Drawer>
  )
}

function Overview({ job }) {
  const sec = job.sections || {}
  const flags = job.quality_flags || []
  return (
    <div className="col-4">
      {flags.filter((f) => f.severity !== 'info').length > 0 && (
        <div className="col">
          {flags.filter((f) => f.severity !== 'info').map((f) => (
            <Alert key={f.code} kind={f.severity === 'high' ? 'error' : 'warn'} icon={AlertTriangle}>
              <b>{f.message}</b>{f.evidence && <div className="small muted">Evidence: “{f.evidence}”</div>}
            </Alert>
          ))}
        </div>
      )}
      {job.data_completeness === 'partial' && (
        <Alert>Only partial details are available from {job.sources.map((s) => s.source_name).join(', ')}. Open the original link for the full description.</Alert>
      )}
      {job.previous_job && (
        <Alert>This looks like a re-opened vacancy. An earlier similar listing (first seen {fmtDate(job.previous_job.first_seen_at)}) was marked {job.previous_job.status}.</Alert>
      )}
      <div className="card card-body">
        <dl className="kv">
          <dt>Posted</dt><dd>{job.posted_at ? `${fmtDate(job.posted_at)} (${timeAgo(job.posted_at)})` : 'Not stated by source'}</dd>
          <dt>First discovered</dt><dd>{fmtDateTime(job.first_seen_at)}</dd>
          <dt>Last seen in a source</dt><dd>{fmtDateTime(job.last_seen_at)}</dd>
          {job.valid_through && <><dt>Apply before</dt><dd>{fmtDate(job.valid_through)}</dd></>}
          {job.department && <><dt>Department</dt><dd>{job.department}</dd></>}
          {job.requisition_id && <><dt>Requisition ID</dt><dd className="mono">{job.requisition_id}</dd></>}
          {job.seniority && <><dt>Seniority</dt><dd style={{ textTransform: 'capitalize' }}>{job.seniority}</dd></>}
          {job.visa_sponsorship && <><dt>Visa sponsorship</dt><dd>{job.visa_sponsorship === 'yes' ? 'Mentioned as available' : 'Not offered (per listing)'}</dd></>}
          {job.author_name && <><dt>Posted by</dt><dd>{job.author_url ? <a onClick={() => openUrl(job.author_url)} style={{ cursor: 'pointer' }}>{job.author_name}</a> : job.author_name}</dd></>}
        </dl>
      </div>
      {(job.skills?.required?.length > 0 || job.skills?.preferred?.length > 0) && (
        <div>
          <div className="section-title">Skills mentioned</div>
          <div className="chips">
            {job.skills.required.map((s) => <span key={s} className="chip">{s}</span>)}
            {job.skills.preferred.map((s) => <span key={s} className="chip" style={{ borderStyle: 'dashed' }} title="Nice to have">{s} · nice to have</span>)}
          </div>
        </div>
      )}
      {sec.responsibilities && <Section title="Responsibilities" text={sec.responsibilities} />}
      {sec.requirements && <Section title="Requirements" text={sec.requirements} />}
      {sec.preferred && <Section title="Nice to have" text={sec.preferred} />}
      {sec.benefits && <Section title="Benefits" text={sec.benefits} />}
      <Section title={sec.responsibilities || sec.requirements ? 'Full description' : 'Description'} text={job.description || 'No description available from the source.'} />
    </div>
  )
}

function Section({ title, text }) {
  return (
    <div>
      <div className="section-title">{title}</div>
      <div className="desc">{text}</div>
    </div>
  )
}

function MatchTab({ job, m, busy, act }) {
  const ai = job.ai_analysis
  if (!m) return <Alert>This job has not been scored yet. Add a profile, then use “Re-score”.</Alert>
  return (
    <div className="col-4">
      <div className="card card-pad row-3">
        <ScoreRing score={m.score} lg />
        <div className="grow">
          <h3>{m.recommendation}</h3>
          <p className="muted small mt-2">
            Method: <b>{m.method}</b> · data confidence {Math.round((m.confidence || 0) * 100)}%
            {m.cap_reason && <> · capped because of <b>{m.cap_reason}</b> (raw {m.raw_score})</>}
          </p>
        </div>
        <Button size="sm" icon={RefreshCw} loading={busy === 'rescore'} onClick={() => act('rescore', () => api.post(`/jobs/${job.id}/rescore`), 'Re-scored')}>Re-score</Button>
      </div>
      <div className="grid-2">
        <div className="card card-body">
          <div className="section-title">Matched skills</div>
          <div className="chips">{m.matched_skills.length ? m.matched_skills.map((s) => <span key={s} className="chip match"><CheckCircle2 size={12} />{s}</span>) : <span className="muted">None recognised</span>}</div>
          <div className="section-title mt-4">Missing skills</div>
          <div className="chips">
            {m.missing_skills.map((s) => <span key={s} className="chip miss"><XCircle size={12} />{s}</span>)}
            {m.missing_preferred_skills.map((s) => <span key={s} className="chip" style={{ borderStyle: 'dashed' }}>{s} (nice to have)</span>)}
            {!m.missing_skills.length && !m.missing_preferred_skills.length && <span className="muted">No gaps detected</span>}
          </div>
        </div>
        <div className="card card-body col">
          <div className="section-title">Fit</div>
          <div><b>Experience:</b> <span className="text-2">{m.experience}</span></div>
          <div><b>Seniority:</b> <span className="text-2">{m.seniority}</span></div>
          <div><b>Location:</b> <span className="text-2">{m.location}</span></div>
        </div>
      </div>
      <div className="grid-2">
        <div className="card card-body">
          <div className="section-title">Strengths</div>
          {m.strengths.length ? <ul style={{ margin: 0, paddingLeft: 18 }}>{m.strengths.map((s) => <li key={s}>{s}</li>)}</ul> : <span className="muted">—</span>}
        </div>
        <div className="card card-body">
          <div className="section-title">Concerns</div>
          {m.concerns.length ? <ul style={{ margin: 0, paddingLeft: 18 }}>{m.concerns.map((s) => <li key={s}>{s}</li>)}</ul> : <span className="muted">—</span>}
        </div>
      </div>
      <div className="card card-body">
        <div className="section-title">Score breakdown</div>
        <div className="col">
          {m.components.map((c) => (
            <div key={c.key} className="comp-bar" title={c.detail}>
              <span style={{ textTransform: 'capitalize' }}>{c.key.replace('_', ' ')} <span className="muted tiny">×{c.weight}</span></span>
              <div className="bar-track"><div className="bar-fill" style={{ width: `${c.score * 100}%`, background: c.known ? undefined : 'var(--line-strong)' }} /></div>
              <span className="tiny muted">{c.known ? `${Math.round(c.score * 100)}%` : 'n/a'}</span>
            </div>
          ))}
          <p className="tiny muted">Grey bars = information not available; scored neutrally instead of assumed.</p>
        </div>
      </div>
      <div className="card">
        <div className="card-head">
          <div className="row"><Brain size={16} /><h3>AI analysis</h3><Badge tone="brand">AI-generated</Badge></div>
          <Button size="sm" icon={Sparkles} loading={busy === 'ai'} onClick={() => act('ai', () => api.post(`/jobs/${job.id}/ai-analysis`), 'AI analysis generated')}>
            {ai ? 'Regenerate' : 'Generate'}
          </Button>
        </div>
        <div className="card-body">
          {ai ? (
            <div className="col-3">
              <p>{ai.fit_summary}</p>
              {ai.ai_fit_score != null && <p className="small muted">Model's own fit estimate: {ai.ai_fit_score}/100 (not used for ranking)</p>}
              {ai.key_requirements?.length > 0 && <div><b>Key requirements</b><ul style={{ margin: 0, paddingLeft: 18 }}>{ai.key_requirements.map((x) => <li key={x}>{x}</li>)}</ul></div>}
              {ai.recommendation && <p><b>Recommendation:</b> {ai.recommendation}</p>}
              <p className="tiny muted">Generated by {ai.model} · {fmtDateTime(ai.generated_at)}. AI output can be wrong — verify against the listing.</p>
            </div>
          ) : (
            <p className="muted">Optional. Uses your configured local model (Settings → AI). The algorithmic analysis above always works without AI.</p>
          )}
        </div>
      </div>
    </div>
  )
}

function CompanyTab({ job, onOpenCompany, act, busy }) {
  const c = job.company
  return (
    <div className="col-4">
      {c ? (
        <div className="card">
          <div className="card-head">
            <div className="row"><Building2 size={16} /><h3>{c.name}</h3></div>
            <div className="row">
              <Button size="sm" icon={RefreshCw} loading={busy === 'research'} onClick={() => act('research', () => api.post(`/companies/${c.id}/research`), 'Company research updated')}>Research</Button>
              <Button size="sm" onClick={() => onOpenCompany?.(c.id)}>All jobs at {c.name}</Button>
            </div>
          </div>
          <div className="card-body">
            <dl className="kv">
              <dt>Website</dt><dd>{c.website ? <a onClick={() => openUrl(c.website)} style={{ cursor: 'pointer' }}>{c.website}</a> : <span className="muted">Not found</span>}</dd>
              <dt>About</dt><dd>{c.about || <span className="muted">Not found</span>}</dd>
              <dt>Industry</dt><dd>{c.industry || <span className="muted">Not found</span>}</dd>
              <dt>Size</dt><dd>{c.size || <span className="muted">Not found</span>}</dd>
              <dt>Headquarters</dt><dd>{c.headquarters || <span className="muted">Not found</span>}</dd>
              <dt>Careers page</dt><dd>{c.careers_url ? <a onClick={() => openUrl(c.careers_url)} style={{ cursor: 'pointer' }}>{c.careers_url}</a> : <span className="muted">Not found</span>}</dd>
              <dt>LinkedIn page</dt><dd>{c.linkedin_url ? <a onClick={() => openUrl(c.linkedin_url)} style={{ cursor: 'pointer' }}>{c.linkedin_url}</a> : <span className="muted">Not found</span>}</dd>
              <dt>Hiring system</dt><dd>{c.ats_type ? `${c.ats_type} (${c.ats_token})` : <span className="muted">Unknown</span>}</dd>
              <dt>Last researched</dt><dd>{c.last_checked_at ? fmtDateTime(c.last_checked_at) : <span className="muted">Not yet</span>}</dd>
            </dl>
            {c.facts?.length > 0 && <p className="tiny muted mt-3">Sources: {[...new Set(c.facts.map((f) => f.source))].join(', ')}. Facts are only shown when found on official or public sources.</p>}
          </div>
        </div>
      ) : <Alert>No company is associated with this listing.</Alert>}
      <ContactsList contacts={job.contacts} />
    </div>
  )
}

export function ContactsList({ contacts }) {
  return (
    <div className="card">
      <div className="card-head"><div className="row"><User size={16} /><h3>Recruiter & HR contacts</h3></div></div>
      {contacts.length === 0 ? (
        <div className="card-body muted">No publicly available contact was found. Contacts are never guessed or generated.</div>
      ) : (
        <table className="table">
          <thead><tr><th>Contact</th><th>Details</th><th>Verification</th><th>Source</th></tr></thead>
          <tbody>
            {contacts.map((k) => {
              const [vl, vt] = VERIFY[k.verification] || ['Unverified', 'amber']
              return (
                <tr key={k.id}>
                  <td><b>{k.name || '—'}</b><div className="small muted">{k.designation || ''}</div></td>
                  <td className="col" style={{ gap: 2 }}>
                    {k.email && <span className="row small"><Mail size={13} /><a href={`mailto:${k.email}`}>{k.email}</a></span>}
                    {k.phone && <span className="small">{k.phone}</span>}
                    {k.linkedin_url && <a className="small" onClick={() => openUrl(k.linkedin_url)} style={{ cursor: 'pointer' }}>LinkedIn profile</a>}
                  </td>
                  <td><Badge tone={vt} icon={k.verification === 'verified' ? BadgeCheck : undefined}>{vl}</Badge></td>
                  <td className="small">
                    {k.source_url?.startsWith('http') ? <a onClick={() => openUrl(k.source_url)} style={{ cursor: 'pointer' }}>{sourceLabel(k.source)}</a> : sourceLabel(k.source)}
                    <div className="tiny muted">checked {timeAgo(k.last_checked_at)}</div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}

function SourcesTab({ job, act }) {
  return (
    <div className="col-3">
      <Alert icon={ShieldCheck}>This is one canonical vacancy. Every place it was found is listed below; duplicates never appear as separate new jobs.</Alert>
      <div className="card">
        <table className="table">
          <thead><tr><th>Source</th><th>Original link</th><th>Matched by</th><th>Seen</th><th /></tr></thead>
          <tbody>
            {job.sources.map((s) => (
              <tr key={s.id}>
                <td><b>{s.source_name}</b>{s.attribution && <div className="tiny muted">{s.attribution}</div>}</td>
                <td style={{ maxWidth: 300 }}>
                  {s.url ? <a className="truncate" style={{ display: 'block', cursor: 'pointer' }} onClick={() => openUrl(s.url)} title={s.url}><Link2 size={12} /> {s.url}</a> : <span className="muted">—</span>}
                  {s.apply_url && s.apply_url !== s.url && <a className="truncate tiny" style={{ display: 'block', cursor: 'pointer' }} onClick={() => openUrl(s.apply_url)} title={s.apply_url}>apply: {s.apply_url}</a>}
                </td>
                <td className="small">{s.match_type === 'original' ? 'first discovery' : s.match_type.replace('_', ' ')}{s.match_type === 'fuzzy' && ` (${Math.round(s.match_confidence * 100)}%)`}</td>
                <td className="small muted">{timeAgo(s.first_seen_at)}<div className="tiny">last {timeAgo(s.last_seen_at)}</div></td>
                <td>
                  {job.sources.length > 1 && (
                    <Button size="sm" variant="ghost" icon={Split} title="Not the same job? Split it into its own record"
                      onClick={() => act('split', () => api.post(`/job-sources/${s.id}/split`), 'Split into a separate job')} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <MergeBox job={job} act={act} />
    </div>
  )
}

function MergeBox({ job, act }) {
  const [other, setOther] = useState('')
  return (
    <div className="card card-body row">
      <GitMerge size={16} />
      <span className="grow small">Found the same vacancy listed as a different job? Enter its job ID to merge it into this one.</span>
      <input className="input" style={{ width: 110 }} placeholder="Job ID" value={other} onChange={(e) => setOther(e.target.value.replace(/\D/g, ''))} />
      <Button size="sm" disabled={!other || Number(other) === job.id}
        onClick={() => act('merge', () => api.post('/jobs/merge', { keep_id: job.id, drop_id: Number(other) }), 'Merged')}>Merge</Button>
    </div>
  )
}

function HistoryTab({ job, act }) {
  const [st, setSt] = useState(job.status)
  return (
    <div className="col-4">
      <div className="card card-body">
        <dl className="kv">
          <dt>Current status</dt><dd><Badge tone={JOB_STATUS[job.status]?.tone}>{JOB_STATUS[job.status]?.label}</Badge> <span className="small muted">confidence {Math.round((job.status_confidence || 0) * 100)}%</span></dd>
          <dt>Reason</dt><dd>{job.status_reason || '—'}</dd>
          <dt>Last checked</dt><dd>{fmtDateTime(job.status_checked_at)}</dd>
          <dt>Last verified active</dt><dd>{job.last_verified_active_at ? fmtDateTime(job.last_verified_active_at) : <span className="muted">Never verified</span>}</dd>
          <dt>Last status change</dt><dd>{fmtDateTime(job.status_changed_at)}</dd>
        </dl>
        <div className="row mt-4">
          <span className="small muted grow">Verified it yourself? Set the status manually:</span>
          <select className="select" style={{ width: 200 }} value={st} onChange={(e) => setSt(e.target.value)}>
            {Object.entries(JOB_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
          <Button size="sm" disabled={st === job.status} onClick={() => act('status', () => api.put(`/jobs/${job.id}/status`, { status: st }), 'Status updated')}>Save</Button>
        </div>
      </div>
      <div className="timeline">
        {job.status_history.map((h) => (
          <div key={h.id} className="tl-item">
            <div className="tl-dot" style={{ background: `var(--${JOB_STATUS[h.status]?.tone || 'text-3'})` }} />
            <div>
              <div className="row"><b>{JOB_STATUS[h.status]?.label || h.status}</b><span className="tiny muted">{fmtDateTime(h.checked_at)} · {h.check_result}</span></div>
              <div className="small text-2">{h.reason}</div>
              {h.evidence_url && <a className="tiny" style={{ cursor: 'pointer' }} onClick={() => openUrl(h.evidence_url)}>evidence</a>}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function SaveMenu({ job, onDone }) {
  const toast = useToast()
  const app = job.application
  const set = async (status) => {
    try {
      if (app) await api.put(`/applications/${app.id}`, { status })
      else await api.post('/applications', { job_id: job.id, status })
      toast(`Marked as ${APP_STATUS[status].label}`, 'success')
      onDone()
    } catch (e) {
      toast(e.message, 'error')
    }
  }
  return (
    <select className="select" style={{ width: 170 }} value={app?.status || ''} onChange={(e) => e.target.value && set(e.target.value)} aria-label="Track this job">
      <option value="">{app ? '' : '＋ Track job…'}</option>
      {Object.entries(APP_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
    </select>
  )
}

function TrackingTab({ job, reload }) {
  const toast = useToast()
  const app = job.application
  const [form, setForm] = useState(() => ({ ...(app || {}) }))
  const [saving, setSaving] = useState(false)
  if (!app) {
    return (
      <div className="empty">
        <div className="empty-icon"><Bookmark size={26} /></div>
        <h3>Not tracked yet</h3>
        <p>Save this job to add notes, application dates, interview dates, recruiter details and follow-up reminders.</p>
        <Button variant="primary" onClick={async () => { await api.post('/applications', { job_id: job.id, status: 'saved' }); reload() }}>Save job</Button>
      </div>
    )
  }
  const save = async () => {
    setSaving(true)
    try {
      await api.put(`/applications/${app.id}`, {
        status: form.status, notes: form.notes || '', applied_at: fromLocalInput(form.applied_at_local ?? toLocalInput(app.applied_at)) || null,
        interview_at: fromLocalInput(form.interview_at_local ?? toLocalInput(app.interview_at)) || null,
        follow_up_at: fromLocalInput(form.follow_up_at_local ?? toLocalInput(app.follow_up_at)) || null,
        recruiter_name: form.recruiter_name || null, recruiter_email: form.recruiter_email || null, recruiter_url: form.recruiter_url || null,
        application_url: form.application_url || null,
      })
      toast('Saved', 'success')
      reload()
    } catch (e) {
      toast(e.message, 'error')
    } finally {
      setSaving(false)
    }
  }
  const f = (k) => ({ value: form[k] ?? '', onChange: (e) => setForm({ ...form, [k]: e.target.value }) })
  const dt = (k) => ({ type: 'datetime-local', value: form[`${k}_local`] ?? toLocalInput(app[k]), onChange: (e) => setForm({ ...form, [`${k}_local`]: e.target.value }) })
  return (
    <div className="col-4">
      <div className="grid-2">
        <div className="field"><label>Status</label>
          <select className="select" {...f('status')}>{Object.entries(APP_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select>
        </div>
        <div className="field"><label>Application link</label><input className="input" {...f('application_url')} /></div>
        <div className="field"><label>Applied on</label><input className="input" {...dt('applied_at')} /></div>
        <div className="field"><label>Interview</label><input className="input" {...dt('interview_at')} /></div>
        <div className="field"><label>Follow-up reminder</label><input className="input" {...dt('follow_up_at')} /></div>
        <div className="field"><label>Recruiter name</label><input className="input" {...f('recruiter_name')} /></div>
        <div className="field"><label>Recruiter e-mail</label><input className="input" {...f('recruiter_email')} /></div>
        <div className="field"><label>Recruiter profile URL</label><input className="input" {...f('recruiter_url')} /></div>
      </div>
      <div className="field"><label>Notes</label><textarea className="textarea" rows={6} {...f('notes')} /></div>
      <div className="row end"><Button variant="primary" loading={saving} onClick={save}>Save changes</Button></div>
      <div>
        <div className="section-title">Application history</div>
        <div className="timeline">
          {(app.events || []).map((e) => (
            <div key={e.id} className="tl-item">
              <div className="tl-dot" />
              <div><b>{e.from_status ? `${APP_STATUS[e.from_status]?.label} → ` : ''}{APP_STATUS[e.to_status]?.label}</b> <span className="tiny muted">{fmtDateTime(e.at)}</span>{e.note && <div className="small text-2">{e.note}</div>}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
