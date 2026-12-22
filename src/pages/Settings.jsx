import { useEffect, useState } from 'react'
import { Archive, BellRing, Brain, Cpu, Database, FolderOpen, Gauge, HardDriveDownload, RefreshCw, Save, ShieldCheck, Trash2, Upload } from 'lucide-react'
import { api, openFolder } from '../api'
import { Alert, Badge, Button, Confirm, Field, Loading, Switch, useAsync, useToast } from '../components/ui'
import { fmtDateTime } from '../components/format'

export default function Settings({ theme, setTheme, onChanged }) {
  const toast = useToast()
  const { data, reload } = useAsync(() => api.get('/settings'), [])
  const [s, setS] = useState(null)
  const [tab, setTab] = useState('ai')
  const [saving, setSaving] = useState(false)
  useEffect(() => { if (data) setS(structuredClone(data)) }, [data])
  if (!s) return <Loading />
  const save = async (patch) => {
    setSaving(true)
    try {
      const r = await api.put('/settings', patch)
      setS(structuredClone(r))
      toast('Settings saved', 'success')
      onChanged?.()
    } catch (e) { toast(e.message, 'error') } finally { setSaving(false) }
  }
  return (
    <div className="col-4">
      <div className="page-head" style={{ marginBottom: 0 }}><div><h1>Settings</h1><p>Everything is stored locally in <code>{s.data_dir}</code></p></div></div>
      <div className="tabs">
        {[['ai', 'AI models'], ['monitor', 'Scanning & monitoring'], ['scoring', 'Match scoring'], ['notifications', 'Notifications'], ['data', 'Data & privacy'], ['appearance', 'Appearance']].map(([k, l]) => (
          <button key={k} className={`tab ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === 'ai' && <AISettings s={s} setS={setS} save={save} saving={saving} />}
      {tab === 'monitor' && (
        <div className="card card-body col-4">
          <h3><Gauge size={16} style={{ verticalAlign: -3 }} /> Background work</h3>
          <div className="grid-3">
            <Field label="Max jobs per source per scan" hint="Lower = faster, lighter scans"><input className="input" type="number" value={s.per_source_limit} onChange={(e) => setS({ ...s, per_source_limit: Number(e.target.value) })} /></Field>
            <Field label="Sources fetched in parallel" hint="1–6. Keep low on slow machines/networks"><input className="input" type="number" min="1" max="6" value={s.source_concurrency} onChange={(e) => setS({ ...s, source_concurrency: Number(e.target.value) })} /></Field>
            <Field label="Companies researched per scan" hint="0 disables automatic research"><input className="input" type="number" min="0" max="50" value={s.company_research_per_scan} onChange={(e) => setS({ ...s, company_research_per_scan: Number(e.target.value) })} /></Field>
          </div>
          <Switch checked={s.auto_add_discovered_boards} onChange={(v) => setS({ ...s, auto_add_discovered_boards: v })} label="Automatically scan company career boards discovered via search" />
          <div className="divider" />
          <h3><ShieldCheck size={16} style={{ verticalAlign: -3 }} /> Job status monitoring</h3>
          <Switch checked={s.monitor.enabled} onChange={(v) => setS({ ...s, monitor: { ...s.monitor, enabled: v } })} label="Periodically check whether jobs are still open" />
          <div className="grid-3">
            <Field label="Re-check every (hours)"><input className="input" type="number" min="1" value={s.monitor.interval_hours} onChange={(e) => setS({ ...s, monitor: { ...s.monitor, interval_hours: Number(e.target.value) } })} /></Field>
            <Field label="Saved/applied jobs every (hours)"><input className="input" type="number" min="1" value={s.monitor.saved_interval_hours} onChange={(e) => setS({ ...s, monitor: { ...s.monitor, saved_interval_hours: Number(e.target.value) } })} /></Field>
            <Field label="Checks per batch"><input className="input" type="number" min="1" max="200" value={s.monitor.batch} onChange={(e) => setS({ ...s, monitor: { ...s.monitor, batch: Number(e.target.value) } })} /></Field>
          </div>
          <Alert>A job is never marked closed because of a timeout, a block, a login wall or a CAPTCHA. Broken links are re-checked before being marked unavailable. Sites that forbid automated access (e.g. LinkedIn) are not checked.</Alert>
          <div className="row end"><Button variant="primary" icon={Save} loading={saving} onClick={() => save({ monitor: s.monitor, per_source_limit: s.per_source_limit, source_concurrency: s.source_concurrency, company_research_per_scan: s.company_research_per_scan, auto_add_discovered_boards: s.auto_add_discovered_boards })}>Save</Button></div>
        </div>
      )}
      {tab === 'scoring' && (
        <div className="card card-body col-4">
          <h3>Score weights</h3>
          <p className="small text-2">Each component is scored 0–100% and combined with these weights. Unknown information is scored neutrally (never assumed to match). All jobs are re-scored after saving.</p>
          {Object.entries(s.scoring_weights).map(([k, v]) => (
            <div key={k} className="comp-bar" style={{ gridTemplateColumns: '160px 1fr 50px' }}>
              <span style={{ textTransform: 'capitalize' }}>{k.replace('_', ' ')}</span>
              <input type="range" min="0" max="50" value={v} onChange={(e) => setS({ ...s, scoring_weights: { ...s.scoring_weights, [k]: Number(e.target.value) } })} style={{ accentColor: 'var(--brand)' }} />
              <b>{v}</b>
            </div>
          ))}
          <div className="row end"><Button variant="primary" icon={Save} loading={saving} onClick={() => save({ scoring_weights: s.scoring_weights })}>Save & re-score</Button></div>
        </div>
      )}
      {tab === 'notifications' && (
        <div className="card card-body col-4">
          <h3><BellRing size={16} style={{ verticalAlign: -3 }} /> Notifications</h3>
          <table className="table">
            <thead><tr><th>Type</th><th>In-app</th><th>Desktop</th></tr></thead>
            <tbody>
              {Object.entries(s.notification_types).map(([k, label]) => (
                <tr key={k}><td>{label}</td>
                  <td><Switch checked={s.notifications.in_app[k]} onChange={(v) => setS({ ...s, notifications: { ...s.notifications, in_app: { ...s.notifications.in_app, [k]: v } } })} /></td>
                  <td><Switch checked={s.notifications.desktop[k]} onChange={(v) => setS({ ...s, notifications: { ...s.notifications, desktop: { ...s.notifications.desktop, [k]: v } } })} /></td></tr>
              ))}
            </tbody>
          </table>
          <div className="grid-2">
            <Field label="Notify about new jobs with match ≥ (%)"><input className="input" type="number" min="0" max="100" value={s.notifications.min_score_new} onChange={(e) => setS({ ...s, notifications: { ...s.notifications, min_score_new: Number(e.target.value) } })} /></Field>
            <Field label="High-match threshold (%)"><input className="input" type="number" min="0" max="100" value={s.notifications.high_match_score} onChange={(e) => setS({ ...s, notifications: { ...s.notifications, high_match_score: Number(e.target.value) } })} /></Field>
          </div>
          <Switch checked={s.desktop_notifications_muted} onChange={(v) => setS({ ...s, desktop_notifications_muted: v })} label="Mute all desktop notifications" />
          <p className="tiny muted">Desktop notifications use your operating system. On macOS, allow notifications for “Script Editor”/JobHunt Agent in System Settings → Notifications if they don't appear.</p>
          <div className="row end">
            <Button onClick={() => api.post('/notifications/test')}>Send test notification</Button>
            <Button variant="primary" icon={Save} loading={saving} onClick={() => save({ notifications: s.notifications, desktop_notifications_muted: s.desktop_notifications_muted })}>Save</Button>
          </div>
        </div>
      )}
      {tab === 'data' && <DataSettings s={s} onChanged={() => { reload(true); onChanged?.() }} />}
      {tab === 'appearance' && (
        <div className="card card-body col-3">
          <h3>Theme</h3>
          <div className="seg" style={{ alignSelf: 'flex-start' }}>
            {[['light', 'Light'], ['dark', 'Dark'], ['system', 'System']].map(([k, l]) => <button key={k} className={theme === k ? 'active' : ''} onClick={() => setTheme(k)}>{l}</button>)}
          </div>
        </div>
      )}
    </div>
  )
}

function AISettings({ s, setS, save, saving }) {
  const toast = useToast()
  const [status, setStatus] = useState(null)
  const [apiKey, setApiKey] = useState('')
  const probe = async () => {
    try { setStatus(await api.get('/ai/status')) } catch (e) { toast(e.message, 'error') }
  }
  useEffect(() => { probe() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const ai = s.ai
  const set = (k, v) => setS({ ...s, ai: { ...ai, [k]: v } })
  const external = ai.base_url && !/^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])/.test(ai.base_url)
  const hw = status?.hardware
  return (
    <div className="col-4">
      <Alert icon={Brain}>AI is optional. Without a model, resume analysis, matching, duplicate detection and everything else use transparent algorithms. With a local model, you get richer resume extraction, AI job-fit summaries and semantic matching — still fully offline.</Alert>
      <div className="grid-2">
        <div className="card card-body col-3">
          <h3>Provider</h3>
          <Field label="AI provider">
            <select className="select" value={ai.provider || 'none'} onChange={(e) => {
              const p = e.target.value
              setS({ ...s, ai: { ...ai, provider: p, base_url: p === 'ollama' ? (ai.base_url || 'http://127.0.0.1:11434') : p === 'openai_compatible' ? (ai.base_url || 'http://127.0.0.1:1234/v1') : ai.base_url } })
            }}>
              <option value="none">None — algorithmic only (default)</option>
              <option value="ollama">Ollama (local, free)</option>
              <option value="openai_compatible">OpenAI-compatible endpoint (LM Studio, llama.cpp, or your own API key)</option>
            </select>
          </Field>
          {ai.provider && ai.provider !== 'none' && (
            <>
              <Field label="Base URL"><input className="input" value={ai.base_url || ''} onChange={(e) => set('base_url', e.target.value)} /></Field>
              <Field label="Chat model" hint="e.g. llama3.2:3b or qwen2.5:3b for 8 GB machines"><input className="input" list="model-list" value={ai.model || ''} onChange={(e) => set('model', e.target.value)} /></Field>
              <Field label="Embedding model (optional)" hint="e.g. nomic-embed-text — improves semantic matching"><input className="input" list="model-list" value={ai.embed_model || ''} onChange={(e) => set('embed_model', e.target.value)} /></Field>
              <datalist id="model-list">{(status?.provider?.models || []).map((m) => <option key={m} value={m} />)}</datalist>
              {ai.provider === 'openai_compatible' && (
                <Field label="API key (optional)" hint={s.ai.api_key_configured ? 'A key is stored in your OS keychain.' : 'Only needed for hosted APIs. Stored in your OS keychain.'}>
                  <input className="input" type="password" value={apiKey} placeholder={s.ai.api_key_configured ? '•••••••• (saved)' : ''} onChange={(e) => setApiKey(e.target.value)} />
                </Field>
              )}
              {external && (
                <Alert kind="warn">
                  This endpoint is not on your computer. Using it sends resume text and job descriptions to that service.
                  <label className="check mt-2"><input type="checkbox" checked={!!ai.external_consent} onChange={(e) => set('external_consent', e.target.checked)} />I understand and consent to sending this data to {ai.base_url}</label>
                </Alert>
              )}
              <div className="col">
                <Switch checked={ai.use_for_resume !== false} onChange={(v) => set('use_for_resume', v)} label="Use AI for resume analysis" />
                <Switch checked={ai.use_for_jobs !== false} onChange={(v) => set('use_for_jobs', v)} label="Allow AI job-fit summaries" />
                <Switch checked={ai.use_embeddings !== false} onChange={(v) => set('use_embeddings', v)} label="Use embeddings for semantic matching" />
              </div>
            </>
          )}
          <div className="row end">
            <Button icon={RefreshCw} onClick={probe}>Test connection</Button>
            <Button variant="primary" icon={Save} loading={saving} onClick={async () => { await save({ ai: { ...ai, ...(apiKey ? { api_key: apiKey } : {}) } }); setApiKey(''); probe() }}>Save</Button>
          </div>
          {status && (
            <Alert kind={status.provider.available ? 'success' : ai.provider === 'none' ? 'info' : 'warn'}>
              <b>{status.provider.available ? 'Ready' : 'Not available'}:</b> {status.provider.reason}
              {status.provider.models?.length > 0 && <div className="tiny mt-2">Installed: {status.provider.models.join(', ')}</div>}
            </Alert>
          )}
        </div>
        <div className="card card-body col-3">
          <h3><Cpu size={16} style={{ verticalAlign: -3 }} /> This computer</h3>
          {!hw ? <Loading /> : (
            <>
              <dl className="kv">
                <dt>System</dt><dd>{hw.os} {hw.os_version} ({hw.arch})</dd>
                <dt>Memory</dt><dd>{hw.ram_gb ? `${hw.ram_gb} GB` : 'unknown'}</dd>
                <dt>CPU cores</dt><dd>{hw.cpu_count}</dd>
                <dt>Acceleration</dt><dd>{hw.gpu_note}</dd>
              </dl>
              <div className="section-title mt-2">Recommended local models</div>
              {hw.recommendations.map((r) => (
                <div key={r.name} className="row between small">
                  <span><code>{r.name}</code> <span className="muted">{r.use}</span></span>
                  <Badge>{r.size_gb} GB</Badge>
                </div>
              ))}
              <p className="tiny muted">Nothing is downloaded automatically. Install Ollama from ollama.com, then run e.g. <code>ollama pull llama3.2:3b</code> and <code>ollama pull nomic-embed-text</code>.</p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

function DataSettings({ s, onChanged }) {
  const toast = useToast()
  const backups = useAsync(() => api.get('/backups'), [])
  const [busy, setBusy] = useState('')
  const [confirm, setConfirm] = useState(null)
  const run = async (key, fn, msg) => {
    setBusy(key)
    try { const r = await fn(); toast(typeof msg === 'function' ? msg(r) : msg, 'success'); backups.reload(true); onChanged() } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const uploadTo = (path, key, msg) => (e) => {
    const f = e.target.files?.[0]
    if (!f) return
    const fd = new FormData()
    fd.append('file', f)
    run(key, () => api.upload(path, fd), msg)
    e.target.value = ''
  }
  return (
    <div className="col-4">
      <div className="grid-2">
        <div className="card card-body col-3">
          <h3><Archive size={16} style={{ verticalAlign: -3 }} /> Backup & restore</h3>
          <p className="small text-2">A backup contains your database (jobs, profiles, applications, settings) and resume files. API keys stay in your OS keychain and are not included.</p>
          <div className="row">
            <Button variant="primary" icon={Archive} loading={busy === 'backup'} onClick={() => run('backup', () => api.post('/backup'), (r) => `Backup saved: ${r.path}`)}>Create backup</Button>
            <Button icon={FolderOpen} onClick={() => openFolder('backups')}>Open backups folder</Button>
          </div>
          <label className="btn" style={{ alignSelf: 'flex-start' }}><Upload size={16} /> Restore from file…<input type="file" accept=".zip" hidden onChange={uploadTo('/restore', 'restore', 'Backup restored')} /></label>
          {backups.data?.length > 0 && (
            <table className="table">
              <tbody>
                {backups.data.slice(0, 8).map((b) => (
                  <tr key={b.path}><td className="small">{b.name}<div className="tiny muted">{fmtDateTime(new Date(b.modified * 1000).toISOString())} · {(b.size / 1024 / 1024).toFixed(1)} MB</div></td>
                    <td><Button size="sm" onClick={() => setConfirm({ title: 'Restore this backup?', message: 'Current data is replaced by the backup. A safety backup of the current state is created first.', label: 'Restore',
                      fn: () => { const fd = new FormData(); fd.append('path', b.path); return api.upload('/restore', fd) }, ok: 'Backup restored' })}>Restore</Button></td></tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="card card-body col-3">
          <h3><HardDriveDownload size={16} style={{ verticalAlign: -3 }} /> Export & import</h3>
          <p className="small text-2">Exports are saved to your Downloads folder.</p>
          <div className="row wrap">
            <Button loading={busy === 'json'} onClick={() => run('json', () => api.get('/export/json'), (r) => `Exported to ${r.path}`)}>Export everything (JSON)</Button>
            <Button loading={busy === 'csv'} onClick={() => run('csv', () => api.get('/export/csv'), (r) => `Exported to ${r.path}`)}>Export jobs & applications (CSV)</Button>
          </div>
          <label className="btn" style={{ alignSelf: 'flex-start' }}><Upload size={16} /> Import JSON export…<input type="file" accept=".json" hidden onChange={uploadTo('/import/json', 'import', (r) => `Imported: ${r.jobs_new} new jobs, ${r.jobs_merged} merged, ${r.applications} applications`)} /></label>
          <p className="tiny muted">Imports merge with existing data — duplicates are detected, nothing is overwritten.</p>
        </div>
      </div>
      <div className="card card-body col-3">
        <h3><Database size={16} style={{ verticalAlign: -3 }} /> Delete data</h3>
        <p className="small text-2">Credentials are stored with: <b>{s.secret_backend === 'os-keychain' ? 'OS keychain' : 'local protected file'}</b>. Data folder: <code>{s.data_dir}</code></p>
        <div className="row wrap">
          <Button icon={FolderOpen} onClick={() => openFolder('data')}>Open data folder</Button>
          <Button icon={FolderOpen} onClick={() => openFolder('logs')}>Open logs</Button>
          <Button variant="danger" icon={Trash2} onClick={() => setConfirm({ title: 'Delete resumes & profiles?', message: 'Deletes all uploaded resume files and profiles from this computer.', label: 'Delete', type: 'DELETE', fn: () => api.del('/data/profiles?confirm=DELETE'), ok: 'Resumes and profiles deleted' })}>Delete resumes & profiles</Button>
          <Button variant="danger" icon={Trash2} onClick={() => setConfirm({ title: 'Delete application tracking data?', message: 'Deletes all tracked applications, notes and reminders.', label: 'Delete', type: 'DELETE', fn: () => api.del('/data/applications?confirm=DELETE'), ok: 'Applications deleted' })}>Delete applications</Button>
          <Button variant="danger" icon={Trash2} onClick={() => setConfirm({ title: 'Delete ALL data?', message: 'Deletes jobs, companies, contacts, applications, profiles, resumes and scan history. Settings and source configuration are kept. Consider a backup first.', label: 'Delete everything', type: 'DELETE', fn: () => api.del('/data/all?confirm=DELETE'), ok: 'All data deleted' })}>Delete everything</Button>
        </div>
      </div>
      {confirm && <Confirm title={confirm.title} message={confirm.message} danger confirmLabel={confirm.label} typeToConfirm={confirm.type} onClose={() => setConfirm(null)}
        onConfirm={() => run('confirm', confirm.fn, confirm.ok)} />}
    </div>
  )
}
