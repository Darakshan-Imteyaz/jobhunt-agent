import { useEffect, useRef, useState } from 'react'
import { Brain, Check, FilePlus2, FileText, MapPin, Plus, Save, Target, Trash2, Upload, X } from 'lucide-react'
import { api } from '../api'
import { Alert, Badge, Button, Confirm, Empty, Field, Loading, Switch, TagInput, ToggleChips, useAsync, useToast } from '../components/ui'
import { COUNTRIES, fmtDate } from '../components/format'

const LEVELS = ['internship', 'entry', 'junior', 'mid', 'senior', 'lead', 'manager', 'director']

export default function Profile({ onChanged, taxonomy }) {
  const toast = useToast()
  const profiles = useAsync(() => api.get('/profiles'), [])
  const resumes = useAsync(() => api.get('/resumes'), [])
  const [pid, setPid] = useState(null)
  const [p, setP] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [drag, setDrag] = useState(false)
  const [confirm, setConfirm] = useState(null)
  const [aiNote, setAiNote] = useState(null)
  const fileRef = useRef()

  useEffect(() => {
    if (!profiles.data) return
    const active = profiles.data.find((x) => x.is_active) || profiles.data[0]
    if (!pid && active) setPid(active.id)
  }, [profiles.data, pid])
  useEffect(() => {
    if (!pid) return
    api.get(`/profiles/${pid}`).then((d) => { setP(d); setDirty(false) }).catch((e) => toast(e.message, 'error'))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid])

  const upload = async (file) => {
    if (!file) return
    setUploading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await api.upload('/resumes', fd)
      if (r.duplicate) toast('This resume was already uploaded — showing its profile.', 'info')
      else toast(`Resume analysed (${r.method === 'ai-assisted' ? 'local AI + algorithms' : 'algorithmic analysis'}). Review and correct the profile below.`, 'success')
      if (r.note) setAiNote(r.note)
      await profiles.reload(true)
      resumes.reload(true)
      if (r.profile_id) setPid(r.profile_id)
      onChanged?.()
      setTimeout(() => document.getElementById('basics')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 400)
    } catch (e) {
      toast(e.message, 'error')
    } finally {
      setUploading(false)
    }
  }

  const save = async () => {
    setSaving(true)
    try {
      const d = await api.put(`/profiles/${pid}`, p)
      setP(d)
      setDirty(false)
      toast('Profile saved. Matches are being re-scored with your corrections.', 'success')
      profiles.reload(true)
      onChanged?.()
    } catch (e) {
      toast(e.message, 'error')
    } finally {
      setSaving(false)
    }
  }
  const upd = (k, v) => { setP({ ...p, [k]: v }); setDirty(true) }
  const current = profiles.data?.find((x) => x.id === pid)

  if (profiles.loading && !profiles.data) return <Loading />
  return (
    <div className="col-4">
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div><h1>Resume & profile</h1><p>Everything is analysed on this computer. You can correct anything — your corrections drive all future searches.</p></div>
        {p && <Button variant="primary" icon={Save} loading={saving} disabled={!dirty} onClick={save}>{dirty ? 'Save profile' : 'Saved'}</Button>}
      </div>

      <div className={`dropzone ${drag ? 'drag' : ''}`} onClick={() => fileRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files?.[0]) }} role="button" tabIndex={0}
        onKeyDown={(e) => e.key === 'Enter' && fileRef.current?.click()}>
        <input ref={fileRef} type="file" accept=".pdf,.docx" hidden onChange={(e) => upload(e.target.files?.[0])} />
        {uploading ? <div className="col center"><span className="spinner lg" /><b>Analysing resume…</b></div> : (
          <div className="col center">
            <Upload size={28} color="var(--brand)" />
            <b>{profiles.data?.length ? 'Upload another resume version' : 'Upload your resume'}</b>
            <span className="small muted">PDF or DOCX, up to 10 MB · stays on this device</span>
          </div>
        )}
      </div>
      {aiNote && <Alert kind="warn">{aiNote}</Alert>}

      {profiles.data?.length > 0 && (
        <div className="card">
          <div className="card-head"><h3>Profile versions</h3>
            <Button size="sm" icon={FilePlus2} onClick={async () => { const n = await api.post('/profiles'); await profiles.reload(true); setPid(n._id) }}>Blank profile</Button>
          </div>
          <table className="table">
            <tbody>
              {profiles.data.map((x) => (
                <tr key={x.id} className="clickable" onClick={() => setPid(x.id)} style={x.id === pid ? { outline: '2px solid var(--brand)', outlineOffset: -2 } : undefined}>
                  <td><div className="row"><FileText size={16} /><b>{x.label || 'Manual profile'}</b>{x.is_active ? <Badge tone="green" icon={Check}>Used for search</Badge> : null}</div>
                    <div className="small muted">{x.name || ''}{x.headline ? ` · ${x.headline}` : ''}</div></td>
                  <td className="small muted">{x.filename || '—'}</td>
                  <td><Badge tone={x.parse_method === 'ai-assisted' ? 'brand' : ''}>{x.parse_method === 'ai-assisted' ? 'AI-assisted' : x.parse_method ? 'Algorithmic' : 'Manual'}</Badge></td>
                  <td className="small muted">v{x.version} · {fmtDate(x.updated_at)}</td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row end">
                      {!x.is_active && <Button size="sm" onClick={async () => { await api.post(`/profiles/${x.id}/activate`); profiles.reload(true); onChanged?.(); toast('Profile activated', 'success') }}>Use for search</Button>}
                      {x.resume_id && <Button size="sm" variant="ghost" icon={Brain} title="Re-analyse resume (uses local AI if configured)" onClick={async () => {
                        try { const r = await api.post(`/resumes/${x.resume_id}/reanalyze`); setAiNote(r.note); toast(`Re-analysed (${r.method}). Suggested roles updated below.`, 'success')
                          if (x.id === pid) { upd('suggested_roles', r.suggested.suggested_roles) } } catch (e) { toast(e.message, 'error') }
                      }} />}
                      <Button size="sm" variant="ghost" icon={Trash2} aria-label="Delete" onClick={() => setConfirm(x)} />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!profiles.data?.length && !uploading && <Empty icon={FileText} title="No profile yet">Upload a resume to generate your professional profile, or create a blank profile and fill it in manually.
        <div className="mt-3"><Button icon={FilePlus2} onClick={async () => { const n = await api.post('/profiles'); await profiles.reload(true); setPid(n._id); onChanged?.() }}>Create blank profile</Button></div></Empty>}

      {p && <ProfileEditor p={p} upd={upd} taxonomy={taxonomy} current={current} />}
      {dirty && <div className="row end"><Button variant="primary" icon={Save} loading={saving} onClick={save}>Save profile</Button></div>}

      {confirm && (
        <Confirm title="Delete this profile?" danger confirmLabel="Delete" onClose={() => setConfirm(null)}
          message={`This deletes the profile${confirm.resume_id ? ' and the stored resume file' : ''} from this computer. Discovered jobs and applications are kept.`}
          onConfirm={async () => {
            if (confirm.resume_id) await api.del(`/resumes/${confirm.resume_id}?delete_profiles=true`)
            else await api.del(`/profiles/${confirm.id}`)
            setPid(null); setP(null)
            await profiles.reload(true); resumes.reload(true); onChanged?.()
          }} />
      )}
    </div>
  )
}

function ProfileEditor({ p, upd, taxonomy }) {
  const roles = p.target_roles || []
  const [newRole, setNewRole] = useState('')
  const addRole = (title) => {
    const t = title.trim()
    if (!t || roles.some((r) => r.title.toLowerCase() === t.toLowerCase())) return
    upd('target_roles', [...roles, { title: t, enabled: true, origin: 'user' }])
    setNewRole('')
  }
  const suggested = (p.suggested_roles || []).filter((s) => !roles.some((r) => r.title.toLowerCase() === s.title.toLowerCase()))
  const loc = p.locations || { countries: [], cities: [], remote: 'my_countries', anywhere: false }
  const setLoc = (patch) => upd('locations', { ...loc, ...patch, ...((patch.countries?.length || patch.cities?.length) ? { anywhere: false } : {}) })
  const missing = []
  if (!roles.some((r) => r.enabled && r.title.trim())) missing.push('job titles')
  if (!(loc.anywhere || loc.countries?.length || loc.cities?.length)) missing.push('region')
  if (p.total_experience_years === null || p.total_experience_years === undefined || p.total_experience_years === '') missing.push('experience')
  return (
    <div className="col-4">
      <div className="card" id="basics" style={missing.length ? { borderColor: 'var(--amber)' } : undefined}>
        <div className="card-head">
          <div className="row"><Target size={16} /><h3>Job search basics</h3></div>
          {missing.length ? <Badge tone="amber">Missing: {missing.join(', ')}</Badge> : <Badge tone="green" icon={Check}>Complete</Badge>}
        </div>
        <div className="card-body col-4">
          <p className="small text-2">Every search uses these: only jobs with <b>your job titles</b>, in <b>your region</b>, within <b>±1 year</b> of your experience are shown.</p>

          <Field label="1. Job titles you want" hint="Jobs must match one of these titles (Developer = Engineer, Sr./Junior ignored). Add every title you'd apply for.">
            <div className="chips">
              {roles.map((r, i) => (
                <span key={r.title + i} className={`chip ${r.enabled ? 'on' : ''}`} title={r.reason || ''}>
                  <input type="checkbox" checked={r.enabled} aria-label={`Use ${r.title}`} style={{ accentColor: 'var(--brand)' }}
                    onChange={(e) => upd('target_roles', roles.map((x, j) => (j === i ? { ...x, enabled: e.target.checked } : x)))} />
                  <input value={r.title} aria-label="Job title" style={{ border: 0, background: 'transparent', width: `${Math.max(8, r.title.length + 1)}ch`, fontWeight: 600, color: 'inherit' }}
                    onChange={(e) => upd('target_roles', roles.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                  <button onClick={() => upd('target_roles', roles.filter((_, j) => j !== i))} aria-label={`Remove ${r.title}`}><X size={12} /></button>
                </span>
              ))}
            </div>
            <div className="row">
              <input className="input" list="role-list" placeholder="Type a job title, e.g. HR Executive, Data Analyst, Sales Manager…" value={newRole}
                onChange={(e) => setNewRole(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && addRole(newRole)} />
              <datalist id="role-list">{(taxonomy?.roles || []).map((r) => <option key={r} value={r} />)}</datalist>
              <Button icon={Plus} onClick={() => addRole(newRole)}>Add</Button>
            </div>
            {suggested.length > 0 && (
              <div className="chips">
                <span className="tiny muted">Ideas from your resume:</span>
                {suggested.slice(0, 6).map((s) => (
                  <span key={s.title} className="chip toggle-chip" onClick={() => addRole(s.title)} title={s.reason || ''}><Plus size={12} />{s.title}</span>
                ))}
              </div>
            )}
          </Field>

          <Field label="2. Region" hint="Only jobs in these places are shown. A country includes all its cities; a city alone means just that city.">
            <div className="col-3">
              <label className="check">
                <input type="checkbox" checked={!!loc.anywhere} onChange={(e) => setLoc({ anywhere: e.target.checked, ...(e.target.checked ? { countries: [], cities: [] } : {}) })} />
                Anywhere in the world (no region restriction)
              </label>
              {!loc.anywhere && (
                <>
                  <ToggleChips options={COUNTRIES} value={loc.countries || []} onChange={(v) => setLoc({ countries: v })} />
                  <div className="row" style={{ alignItems: 'flex-start' }}>
                    <MapPin size={16} style={{ marginTop: 9 }} />
                    <div className="grow"><TagInput value={loc.cities || []} onChange={(v) => setLoc({ cities: v })} tone="" placeholder="Cities, e.g. Pune, Bengaluru, Dubai (spelling variants understood)" /></div>
                  </div>
                  <select className="select" value={loc.remote || 'my_countries'} onChange={(e) => setLoc({ remote: e.target.value })} style={{ maxWidth: 460 }}>
                    <option value="my_countries">Also show remote jobs open to my country</option>
                    <option value="none">Don't show remote jobs</option>
                    <option value="any">Show remote jobs from anywhere</option>
                  </select>
                </>
              )}
            </div>
          </Field>

          <div className="grid-2">
            <Field label="3. Years of experience" hint="Jobs asking for up to 1 year more or less than this still match.">
              <input className="input" type="number" min="0" max="60" step="0.5" value={p.total_experience_years ?? ''} style={{ maxWidth: 180 }}
                onChange={(e) => upd('total_experience_years', e.target.value === '' ? null : Number(e.target.value))} />
            </Field>
            <Field label="4. Internships" hint="Hides intern, trainee, apprentice, co-op, working-student and similar roles — permanently, until you switch it off.">
              <Switch checked={!!p.avoid_internships} onChange={(v) => upd('avoid_internships', v)} label="Never show internships" />
            </Field>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card card-body col-3">
          <h3>Personal details</h3>
          <div className="grid-2">
            <Field label="Name"><input className="input" value={p.name || ''} onChange={(e) => upd('name', e.target.value)} /></Field>
            <Field label="Headline / current title"><input className="input" value={p.headline || ''} onChange={(e) => upd('headline', e.target.value)} /></Field>
            <Field label="Seniority">
              <select className="select" value={p.seniority || ''} onChange={(e) => upd('seniority', e.target.value || null)}>
                <option value="">Not set</option>{LEVELS.map((l) => <option key={l} value={l}>{l[0].toUpperCase() + l.slice(1)}</option>)}
              </select>
            </Field>
            <Field label="E-mail"><input className="input" value={p.email || ''} onChange={(e) => upd('email', e.target.value)} /></Field>
            <Field label="Phone"><input className="input" value={p.phone || ''} onChange={(e) => upd('phone', e.target.value)} /></Field>
          </div>
          <Field label="Professional summary"><textarea className="textarea" rows={5} value={p.summary || ''} onChange={(e) => upd('summary', e.target.value)} /></Field>
          <p className="tiny muted">Analysis: {p.analysis_method === 'ai-assisted' ? `AI-assisted (${p.ai_model})` : p.analysis_method === 'manual' ? 'manual' : 'algorithmic (no AI)'}{p.user_edited ? ' · edited by you' : ''}</p>
        </div>
        <div className="card card-body col-3">
          <h3>Skills</h3>
          <Field label="Technical skills & tools" hint="Used for matching. Pick from suggestions or type your own.">
            <TagInput value={p.skills || []} onChange={(v) => upd('skills', v)} suggestions={taxonomy?.skills || []} placeholder="Add a skill and press Enter" />
          </Field>
          <Field label="Soft skills"><TagInput value={p.soft_skills || []} onChange={(v) => upd('soft_skills', v)} tone="" /></Field>
          <Field label="Industries"><TagInput value={p.industries || []} onChange={(v) => upd('industries', v)} tone="" /></Field>
          <Field label="Certifications"><TagInput value={p.certifications || []} onChange={(v) => upd('certifications', v)} tone="" /></Field>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><h3>Experience</h3><Button size="sm" icon={Plus} onClick={() => upd('experience', [...(p.experience || []), { title: '', company: '', start: '', end: '', description: '' }])}>Add</Button></div>
        <div className="card-body col-3">
          {(p.experience || []).length === 0 && <p className="muted small">No work history detected. Add it manually for better matching.</p>}
          {(p.experience || []).map((e, i) => {
            const set = (k, v) => upd('experience', p.experience.map((x, j) => (j === i ? { ...x, [k]: v } : x)))
            return (
              <div key={i} className="grid-4" style={{ gridTemplateColumns: '1.3fr 1.3fr .7fr .7fr auto', alignItems: 'end' }}>
                <Field label="Title"><input className="input" value={e.title || ''} onChange={(ev) => set('title', ev.target.value)} /></Field>
                <Field label="Company"><input className="input" value={e.company || ''} onChange={(ev) => set('company', ev.target.value)} /></Field>
                <Field label="Start"><input className="input" placeholder="YYYY-MM" value={e.start || ''} onChange={(ev) => set('start', ev.target.value)} /></Field>
                <Field label="End"><input className="input" placeholder={e.current ? 'Present' : 'YYYY-MM'} value={e.end || ''} onChange={(ev) => set('end', ev.target.value)} /></Field>
                <Button variant="ghost" icon={Trash2} aria-label="Remove" onClick={() => upd('experience', p.experience.filter((_, j) => j !== i))} />
              </div>
            )
          })}
        </div>
      </div>

      <div className="grid-2">
        <div className="card card-body">
          <h3>Education</h3>
          <div className="col mt-3">
            {(p.education || []).map((ed, i) => (
              <div key={i} className="row">
                <input className="input" value={ed.degree || ''} onChange={(e) => upd('education', p.education.map((x, j) => (j === i ? { ...x, degree: e.target.value } : x)))} />
                <Button variant="ghost" icon={Trash2} aria-label="Remove" onClick={() => upd('education', p.education.filter((_, j) => j !== i))} />
              </div>
            ))}
            <Button size="sm" icon={Plus} onClick={() => upd('education', [...(p.education || []), { degree: '' }])}>Add education</Button>
          </div>
        </div>
        <div className="card card-body">
          <h3>Projects & achievements</h3>
          <div className="col mt-3 small">
            {(p.projects || []).map((pr, i) => <div key={i}><b>{pr.name}</b> <span className="muted">{(pr.description || '').slice(0, 140)}</span></div>)}
            {(p.achievements || []).map((a, i) => <div key={`a${i}`}>• {a}</div>)}
            {!(p.projects || []).length && !(p.achievements || []).length && <span className="muted">None detected.</span>}
          </div>
        </div>
      </div>
    </div>
  )
}
