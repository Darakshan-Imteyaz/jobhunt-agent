import { useState } from 'react'
import { BadgeCheck, Building2, Eye, Plus, RefreshCw, Search, Trash2, Users } from 'lucide-react'
import { api, openUrl, qs } from '../api'
import JobCard from '../components/JobCard'
import { ContactsList } from '../components/JobDetail'
import { Alert, Badge, Button, Drawer, Empty, ErrorBox, Field, Loading, Logo, Modal, Skeleton, Switch, useAsync, useToast } from '../components/ui'
import { fmtDateTime, sourceLabel, timeAgo } from '../components/format'

export function Companies({ onOpenJob, refreshKey, openCompanyId, setOpenCompanyId }) {
  const [q, setQ] = useState('')
  const [watched, setWatched] = useState(false)
  const [adding, setAdding] = useState(false)
  const { data, error, loading, reload } = useAsync(() => api.get(`/companies${qs({ q, watched: watched || undefined })}`), [q, watched, refreshKey])
  return (
    <div>
      <div className="page-head">
        <div><h1>Companies</h1><p>Employers behind your discovered jobs, plus companies you watch directly through their official career boards.</p></div>
        <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>Watch a company</Button>
      </div>
      <div className="card card-body row" style={{ marginBottom: 16 }}>
        <div className="search-input grow"><Search size={15} /><input className="input" placeholder="Search companies" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <label className="check"><input type="checkbox" checked={watched} onChange={(e) => setWatched(e.target.checked)} />Watched only</label>
      </div>
      <ErrorBox error={error} onRetry={reload} />
      {loading && !data ? <Skeleton h={60} n={6} /> : data?.length === 0 ? (
        <Empty icon={Building2} title="No companies yet">Companies appear as jobs are discovered. You can also watch a company's career page directly.</Empty>
      ) : data && (
        <div className="card">
          <table className="table">
            <thead><tr><th>Company</th><th>Industry</th><th>Jobs</th><th>Best match</th><th>Contacts</th><th>Career board</th><th>Researched</th></tr></thead>
            <tbody>
              {data.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => setOpenCompanyId(c.id)}>
                  <td><div className="row"><Logo name={c.name} url={c.logo_url} size={32} /><div><b>{c.name}</b>{c.watched ? <Badge tone="brand" icon={Eye}>{c.watched === 2 ? 'auto-discovered' : 'watched'}</Badge> : null}<div className="small muted">{c.domain || ''}</div></div></div></td>
                  <td className="small">{c.industry || <span className="muted">—</span>}</td>
                  <td><b>{c.active_jobs}</b> <span className="muted small">active / {c.job_count}</span></td>
                  <td>{c.best_match != null ? `${Math.round(c.best_match)}%` : '—'}</td>
                  <td>{c.contact_count || <span className="muted">0</span>}</td>
                  <td className="small">{c.ats_type ? `${c.ats_type}` : c.careers_url ? 'career page' : <span className="muted">—</span>}</td>
                  <td className="small muted">{c.last_checked_at ? timeAgo(c.last_checked_at) : 'not yet'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {adding && <WatchDialog onClose={() => setAdding(false)} onDone={() => { setAdding(false); reload(true) }} />}
      {openCompanyId && <CompanyDrawer id={openCompanyId} onClose={() => setOpenCompanyId(null)} onOpenJob={onOpenJob} onChanged={() => reload(true)} />}
    </div>
  )
}

function WatchDialog({ onClose, onDone }) {
  const toast = useToast()
  const [form, setForm] = useState({ name: '', website: '', careers_url: '' })
  const [busy, setBusy] = useState(false)
  const f = (k) => ({ value: form[k], onChange: (e) => setForm({ ...form, [k]: e.target.value }) })
  return (
    <Modal title="Watch a company" onClose={onClose} footer={<><Button onClick={onClose}>Cancel</Button>
      <Button variant="primary" loading={busy} disabled={!form.name && !form.careers_url} onClick={async () => {
        setBusy(true)
        try { const r = await api.post('/companies', form); toast(r.message, 'success'); onDone() } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
      }}>Watch</Button></>}>
      <div className="col-3">
        <Field label="Company name"><input className="input" {...f('name')} placeholder="e.g. Razorpay" /></Field>
        <Field label="Careers page URL" hint="A Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Personio or Workable link is detected automatically and scanned via its official API. Other career pages are read for structured job data (robots.txt respected).">
          <input className="input" {...f('careers_url')} placeholder="https://company.com/careers or https://jobs.lever.co/company" />
        </Field>
        <Field label="Official website (optional)"><input className="input" {...f('website')} placeholder="https://company.com" /></Field>
      </div>
    </Modal>
  )
}

function CompanyDrawer({ id, onClose, onOpenJob, onChanged }) {
  const toast = useToast()
  const { data: c, loading, reload } = useAsync(() => api.get(`/companies/${id}`), [id])
  const [busy, setBusy] = useState(false)
  if (loading && !c) return <Drawer onClose={onClose} head={<h2>Company</h2>}><Loading /></Drawer>
  if (!c) return null
  const research = async () => {
    setBusy(true)
    try {
      const r = await api.post(`/companies/${id}/research`)
      toast(r.notes?.length ? r.notes.join(' · ') : 'Research updated', r.notes?.length ? 'info' : 'success')
      reload(true)
      onChanged()
    } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <Drawer onClose={onClose} head={
      <div className="row-3">
        <Logo name={c.name} url={c.logo_url} size={52} />
        <div className="grow"><h2>{c.name}</h2><div className="small muted">{c.domain || 'website unknown'} · {c.jobs.length} job(s)</div></div>
        <Switch checked={c.watched >= 1} label="Watch" onChange={async (v) => { await api.put(`/companies/${id}`, { watched: v ? 1 : 0 }); reload(true); onChanged() }} />
        <Button icon={RefreshCw} loading={busy} onClick={research}>Research</Button>
      </div>}>
      <div className="col-4">
        <div className="card card-body">
          <dl className="kv">
            {[['Website', c.website, true], ['About', c.about], ['Industry', c.industry], ['Size', c.size], ['Headquarters', c.headquarters],
              ['Careers page', c.careers_url, true], ['LinkedIn page', c.linkedin_url, true], ['Hiring system', c.ats_type && `${c.ats_type} (${c.ats_token})`]].map(([k, v, link]) => (
              <div key={k} style={{ display: 'contents' }}>
                <dt>{k}</dt>
                <dd>{v ? (link ? <a style={{ cursor: 'pointer' }} onClick={() => openUrl(v)}>{v}</a> : v) : <span className="muted">Not found</span>}</dd>
              </div>
            ))}
            <dt>Last researched</dt><dd>{c.last_checked_at ? fmtDateTime(c.last_checked_at) : 'Never'}</dd>
          </dl>
        </div>
        {c.facts?.length > 0 && (
          <div className="card">
            <div className="card-head"><h3>Where this information comes from</h3></div>
            <table className="table">
              <tbody>
                {c.facts.map((f, i) => (
                  <tr key={i}><td className="small"><b>{f.field}</b></td><td className="small truncate" style={{ maxWidth: 300 }}>{String(f.value)}</td>
                    <td className="small">{f.source_url ? <a style={{ cursor: 'pointer' }} onClick={() => openUrl(f.source_url)}>{f.source}</a> : f.source}</td>
                    <td className="tiny muted">{timeAgo(f.checked_at)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ContactsList contacts={c.contacts} />
        <div>
          <div className="section-title">Opportunities at {c.name}</div>
          <div className="job-list">{c.jobs.map((j) => <JobCard key={j.id} job={j} onOpen={onOpenJob} onSave={() => onOpenJob(j.id)} />)}</div>
        </div>
      </div>
    </Drawer>
  )
}

export function Contacts({ refreshKey, setOpenCompanyId, go }) {
  const toast = useToast()
  const [ver, setVer] = useState('')
  const { data, error, loading, reload } = useAsync(() => api.get(`/contacts${qs({ verification: ver })}`), [ver, refreshKey])
  const VER = { verified: ['Verified', 'green'], publicly_listed: ['Publicly listed', 'blue'], unverified: ['Unverified', 'amber'] }
  return (
    <div>
      <div className="page-head">
        <div><h1>Recruiter contacts</h1><p>Only contact details that are publicly listed in job posts, hiring posts or official company pages. Nothing is guessed.</p></div>
        <select className="select" style={{ width: 200 }} value={ver} onChange={(e) => setVer(e.target.value)}>
          <option value="">All verification levels</option><option value="verified">Verified</option><option value="publicly_listed">Publicly listed</option><option value="unverified">Unverified</option>
        </select>
      </div>
      <Alert icon={BadgeCheck}><b>Verified</b> = found on the company's official website with a matching e-mail domain. <b>Publicly listed</b> = appears in a public job listing or post. <b>Unverified</b> = found on a page that doesn't confirm it.</Alert>
      <ErrorBox error={error} onRetry={reload} />
      {loading && !data ? <Skeleton h={50} n={6} /> : data?.length === 0 ? (
        <Empty icon={Users} title="No contacts found yet">Contacts are collected from job listings, hiring posts and company research. Run a scan or research a company.</Empty>
      ) : data && (
        <div className="card mt-4">
          <table className="table">
            <thead><tr><th>Name</th><th>Company</th><th>Contact</th><th>Verification</th><th>Source</th><th /></tr></thead>
            <tbody>
              {data.map((k) => (
                <tr key={k.id}>
                  <td><b>{k.name || '—'}</b><div className="small muted">{k.designation || ''}</div></td>
                  <td>{k.company_name ? <a style={{ cursor: 'pointer' }} onClick={() => { setOpenCompanyId(k.company_id); go('companies') }}>{k.company_name}</a> : '—'}{k.job_title && <div className="tiny muted">{k.job_title}</div>}</td>
                  <td className="small">{k.email && <div><a href={`mailto:${k.email}`}>{k.email}</a></div>}{k.phone && <div>{k.phone}</div>}{k.linkedin_url && <a style={{ cursor: 'pointer' }} onClick={() => openUrl(k.linkedin_url)}>LinkedIn profile</a>}</td>
                  <td><Badge tone={VER[k.verification]?.[1]}>{VER[k.verification]?.[0]}</Badge></td>
                  <td className="small">{k.source_url?.startsWith('http') ? <a style={{ cursor: 'pointer' }} onClick={() => openUrl(k.source_url)}>{sourceLabel(k.source)}</a> : sourceLabel(k.source)}<div className="tiny muted">checked {timeAgo(k.last_checked_at)}</div></td>
                  <td><Button size="sm" variant="ghost" icon={Trash2} aria-label="Delete contact" onClick={async () => { await api.del(`/contacts/${k.id}`); toast('Contact removed', 'success'); reload(true) }} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
