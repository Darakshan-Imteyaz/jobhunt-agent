import { useState } from 'react'
import { BookOpen, KeyRound, Play, Plug, Radar, Settings2 } from 'lucide-react'
import { api, openUrl } from '../api'
import { Alert, Badge, Button, Field, Loading, Modal, Switch, TagInput, useAsync, useToast } from '../components/ui'
import { timeAgo } from '../components/format'

const STATUS = {
  working: ['Working', 'green'], degraded: ['Partially working', 'amber'], failing: ['Failing', 'red'], untested: ['Not run yet', ''],
  needs_config: ['Needs configuration', 'blue'], disabled: ['Disabled', ''], unsupported: ['Restricted / not supported', 'red'], manual: ['Import only', 'teal'],
}
const CATS = [['ats', 'Company career boards (official ATS APIs)'], ['job_board', 'Job boards'], ['remote_board', 'Remote job boards'], ['aggregator', 'Aggregators (free key)'],
  ['community', 'Community hiring posts'], ['search', 'Search-engine discovery (LinkedIn jobs & posts)'], ['import', 'Imports'], ['restricted', 'Restricted portals']]

export default function Sources({ onChanged, scanning }) {
  const toast = useToast()
  const { data, loading, reload, setData } = useAsync(() => api.get('/sources'), [])
  const [cfg, setCfg] = useState(null)
  const [testing, setTesting] = useState('')
  const [testResult, setTestResult] = useState(null)
  if (loading && !data) return <Loading />
  const toggle = async (s, v) => {
    try {
      const r = await api.put(`/sources/${s.id}`, { enabled: v })
      setData((xs) => xs.map((x) => (x.id === s.id ? r : x)))
    } catch (e) { toast(e.message, 'error') }
  }
  const test = async (s) => {
    setTesting(s.id)
    try {
      const r = await api.post(`/sources/${s.id}/test`)
      setTestResult({ source: s, ...r })
      reload(true)
    } catch (e) { toast(e.message, 'error') } finally { setTesting('') }
  }
  const scanOne = async (s) => {
    try {
      await api.post('/scans', { sources: [s.id] })
      toast(`Scanning ${s.name}… see Scan activity`, 'info')
      onChanged?.()
    } catch (e) { toast(e.message, 'error') }
  }
  const working = data.filter((s) => s.status === 'working').length
  return (
    <div className="col-4">
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div><h1>Source management</h1><p>{data.filter((s) => s.implemented && s.scan_mode === 'scan').length} implemented sources · {working} working · status shown is the real result of the last attempt.</p></div>
      </div>
      <Alert>Only legitimate access methods are used: official public APIs and feeds, robots.txt-compliant career pages, your own optional API keys, and imports you provide.
        Restricted portals (LinkedIn direct, Naukri, Indeed, Glassdoor…) are listed with the reason and the alternative.</Alert>
      {CATS.map(([cat, label]) => {
        const items = data.filter((s) => s.category === cat)
        if (!items.length) return null
        return (
          <div key={cat} className="card">
            <div className="card-head"><h3>{label}</h3><span className="small muted">{items.length}</span></div>
            {items.map((s) => {
              const [sl, st] = STATUS[s.status] || [s.status, '']
              return (
                <div key={s.id} className="source-row">
                  <div className="col" style={{ gap: 4 }}>
                    <div className="row wrap">
                      <b>{s.name}</b><Badge tone={st}>{sl}</Badge>
                      {s.verified_live && <span className="tiny muted">endpoint verified {s.verified_live}</span>}
                      {s.credentials.some((c) => c.required) && <Badge icon={KeyRound} tone={s.credentials.every((c) => !c.required || c.configured) ? 'green' : 'blue'}>{s.credentials.every((c) => !c.required || c.configured) ? 'key added' : 'free key required'}</Badge>}
                    </div>
                    <span className="small text-2">{s.description}</span>
                    <span className="tiny muted">Access: {s.access_method}</span>
                    {s.unsupported_reason && <span className="small" style={{ color: 'var(--red)' }}>{s.unsupported_reason}</span>}
                    {s.restrictions && <span className="tiny muted">Restrictions: {s.restrictions}</span>}
                    {s.implemented && s.scan_mode === 'scan' && (
                      <span className="tiny muted">
                        Last attempt {s.last_attempt_at ? timeAgo(s.last_attempt_at) : 'never'} · last success {s.last_success_at ? timeAgo(s.last_success_at) : 'never'} ·
                        fetched {s.fetched_total} · new {s.new_total} · duplicates {s.duplicate_total} · failures {s.failure_count}
                        {s.rate_limited_until && new Date(s.rate_limited_until) > new Date() && <> · <b>rate-limited until {new Date(s.rate_limited_until).toLocaleTimeString()}</b></>}
                      </span>
                    )}
                    {s.last_error && s.status !== 'working' && <span className="tiny" style={{ color: 'var(--amber)' }}>Last error: {s.last_error}</span>}
                  </div>
                  <div className="col" style={{ alignItems: 'flex-end' }}>
                    {s.implemented && s.scan_mode === 'scan' && <Switch checked={s.enabled} onChange={(v) => toggle(s, v)} label="Enabled" />}
                    <div className="row">
                      {(s.config_fields.length > 0 || s.credentials.length > 0) && <Button size="sm" icon={Settings2} onClick={() => setCfg(s)}>Configure</Button>}
                      {s.implemented && s.scan_mode === 'scan' && <Button size="sm" icon={Plug} loading={testing === s.id} onClick={() => test(s)}>Test</Button>}
                      {s.implemented && s.scan_mode === 'scan' && <Button size="sm" icon={Radar} disabled={scanning} onClick={() => scanOne(s)}>Scan</Button>}
                      {s.website && <Button size="sm" variant="ghost" icon={BookOpen} title="Source website / documentation" onClick={() => openUrl(s.website)} />}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )
      })}
      {cfg && <ConfigDialog s={cfg} onClose={() => setCfg(null)} onSaved={(r) => { setData((xs) => xs.map((x) => (x.id === r.id ? r : x))); setCfg(null) }} />}
      {testResult && (
        <Modal title={`Test: ${testResult.source.name}`} onClose={() => setTestResult(null)} footer={<Button onClick={() => setTestResult(null)}>Close</Button>}>
          <div className="col-3">
            <Alert kind={testResult.ok ? 'success' : 'error'}>{testResult.message}</Alert>
            {testResult.sample?.map((j, i) => (
              <div key={i} className="small"><b>{j.title}</b> <span className="muted">{j.company || ''} {j.location ? `· ${j.location}` : ''}</span></div>
            ))}
            {testResult.warnings?.map((w, i) => <div key={i} className="tiny" style={{ color: 'var(--amber)' }}>{w}</div>)}
            {testResult.discovered_boards?.length > 0 && <div className="small">Career boards found: {testResult.discovered_boards.map((b) => `${b.ats}:${b.token}`).join(', ')}</div>}
            <p className="tiny muted">Test results are not saved as jobs. Use “Scan” to import them.</p>
          </div>
        </Modal>
      )}
    </div>
  )
}

function ConfigDialog({ s, onClose, onSaved }) {
  const toast = useToast()
  const [config, setConfig] = useState({ use_seed_boards: true, linkedin_jobs: true, linkedin_posts: true, ats_discovery: true, ...s.config })
  const [creds, setCreds] = useState({})
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      let r = await api.put(`/sources/${s.id}`, { config })
      const filled = Object.fromEntries(Object.entries(creds).filter(([, v]) => v !== undefined))
      if (Object.keys(filled).length) r = await api.put(`/sources/${s.id}/credentials`, filled)
      toast('Saved', 'success')
      onSaved(r)
    } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <Modal title={`Configure ${s.name}`} onClose={onClose} width={600} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={save} icon={Play}>Save</Button></>}>
      <div className="col-4">
        {s.credentials.map((c) => (
          <Field key={c.key} label={`${c.label}${c.required ? '' : ' (optional)'}`} hint={c.configured ? 'Stored securely in your OS keychain. Leave empty to keep it, or type a new value.' : 'Stored in your OS keychain, never in the database.'}>
            <div className="row">
              <input className="input" type={c.secret ? 'password' : 'text'} autoComplete="off" placeholder={c.configured ? '•••••••• (saved)' : ''}
                value={creds[c.key] ?? ''} onChange={(e) => setCreds({ ...creds, [c.key]: e.target.value })} />
              {c.configured && <Button size="sm" variant="danger" onClick={() => setCreds({ ...creds, [c.key]: '' })}>Remove</Button>}
            </div>
          </Field>
        ))}
        {s.config_fields.map((f) => (
          <Field key={f.key} label={f.label} hint={f.help}>
            {f.type === 'bool' ? <Switch checked={!!config[f.key]} onChange={(v) => setConfig({ ...config, [f.key]: v })} /> :
              f.type === 'select' ? (
                <select className="select" value={config[f.key] || ''} onChange={(e) => setConfig({ ...config, [f.key]: e.target.value })}>
                  <option value="">Auto</option>{f.options.map((o) => <option key={o}>{o}</option>)}
                </select>
              ) : f.type === 'boards' || f.type === 'list' ? (
                <TagInput value={(config[f.key] || []).map((b) => (typeof b === 'string' ? b : b.token))} onChange={(v) => setConfig({ ...config, [f.key]: v })} tone="" />
              ) : <input className="input" value={config[f.key] || ''} onChange={(e) => setConfig({ ...config, [f.key]: e.target.value })} />}
          </Field>
        ))}
        {s.id === 'web_search' && <Alert>SearXNG is free and can run locally (e.g. <code>docker run -p 8888:8080 searxng/searxng</code>, then enable the JSON format in its settings). Brave Search API requires your own key. Without either, this source stays disabled — no search engine is scraped.</Alert>}
      </div>
    </Modal>
  )
}
