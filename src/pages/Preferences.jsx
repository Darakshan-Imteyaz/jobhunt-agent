import { useEffect, useState } from 'react'
import { Globe2, Plus, Save, Star, Trash2 } from 'lucide-react'
import { api } from '../api'
import { Alert, Badge, Button, Confirm, Field, Loading, Switch, TagInput, ToggleChips, useAsync, useToast } from '../components/ui'
import { timeAgo } from '../components/format'

const COUNTRIES = [['IN', 'India'], ['US', 'United States'], ['GB', 'United Kingdom'], ['DE', 'Germany'], ['NL', 'Netherlands'], ['CA', 'Canada'], ['AU', 'Australia'],
  ['AE', 'UAE'], ['SG', 'Singapore'], ['IE', 'Ireland'], ['FR', 'France'], ['ES', 'Spain'], ['SE', 'Sweden'], ['CH', 'Switzerland'], ['PL', 'Poland'], ['PT', 'Portugal'],
  ['JP', 'Japan'], ['NZ', 'New Zealand'], ['SA', 'Saudi Arabia'], ['QA', 'Qatar'], ['BR', 'Brazil'], ['MX', 'Mexico'], ['ZA', 'South Africa'], ['PH', 'Philippines'], ['MY', 'Malaysia']]
const EXP = [['', 'Any'], ['mine', 'Match my profile experience'], ['internship', 'Internship'], ['fresher', 'Fresher'], ['0-1', '0–1 years'], ['1-2', '1–2 years'], ['2-3', '2–3 years'], ['3-5', '3–5 years'], ['5-8', '5–8 years'], ['8+', '8+ years'], ['custom', 'Custom range']]
const PRESET = { internship: [0, 0.5], fresher: [0, 1], '0-1': [0, 1], '1-2': [1, 2], '2-3': [2, 3], '3-5': [3, 5], '5-8': [5, 8], '8+': [8, null] }
const SCHEDULES = [[0, 'Manual only'], [30, 'Every 30 minutes'], [60, 'Every hour'], [360, 'Every 6 hours'], [720, 'Every 12 hours'], [1440, 'Daily']]

export default function Preferences({ onChanged, taxonomy }) {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get('/search-profiles'), [])
  const [sel, setSel] = useState(null)
  const [sp, setSp] = useState(null)
  const [saving, setSaving] = useState(false)
  const [del, setDel] = useState(null)
  useEffect(() => {
    if (data && !sel) setSel(data[0]?.id)
  }, [data, sel])
  useEffect(() => {
    if (data && sel) setSp(structuredClone(data.find((x) => x.id === sel) || data[0]))
  }, [data, sel])
  if (loading && !data) return <Loading />
  if (!sp) return null
  const prefs = sp.prefs
  const setP = (k, v) => setSp({ ...sp, prefs: { ...prefs, [k]: v } })
  const setLoc = (k, v) => {
    const next = { ...prefs.locations, [k]: v }
    // Adding a specific place means "search there": switch off the worldwide (no restriction) mode.
    if ((k === 'cities' || k === 'countries') && v.length > (prefs.locations[k] || []).length) next.worldwide = false
    setP('locations', next)
  }
  const custom = sp.schedule_minutes && !SCHEDULES.some(([m]) => m === sp.schedule_minutes)
  const save = async () => {
    setSaving(true)
    try {
      const r = sp.id ? await api.put(`/search-profiles/${sp.id}`, sp) : await api.post('/search-profiles', sp)
      toast('Search preferences saved. They apply to all future scans; existing jobs are kept.', 'success')
      await reload(true)
      setSel(r.id)
      onChanged?.()
    } catch (e) {
      toast(e.message, 'error')
    } finally {
      setSaving(false)
    }
  }
  const expPreset = prefs.experience?.preset || ''
  return (
    <div className="col-4">
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div><h1>Search preferences</h1><p>Saved searches with their own filters and schedules. Changing them never deletes previously found jobs.</p></div>
        <div className="row">
          <Button icon={Plus} onClick={() => { setSel(null); setSp({ name: 'New search', schedule_minutes: 360, enabled: true, prefs: structuredClone(data[0].prefs) }) }}>New search</Button>
          <Button variant="primary" icon={Save} loading={saving} onClick={save}>Save</Button>
        </div>
      </div>

      <div className="seg" style={{ alignSelf: 'flex-start' }}>
        {data.map((x) => (
          <button key={x.id} className={x.id === sp.id ? 'active' : ''} onClick={() => setSel(x.id)}>
            {x.is_default ? <Star size={12} /> : null} {x.name}
          </button>
        ))}
        {!sp.id && <button className="active">{sp.name} (unsaved)</button>}
      </div>

      <div className="grid-2">
        <div className="card card-body col-3">
          <h3>Search</h3>
          <Field label="Name"><input className="input" value={sp.name} onChange={(e) => setSp({ ...sp, name: e.target.value })} /></Field>
          <Field label="Roles to search" hint="Leave empty to use the target roles from your profile.">
            <TagInput value={prefs.roles} onChange={(v) => setP('roles', v)} suggestions={taxonomy?.roles || []} placeholder="e.g. React Developer" />
          </Field>
          <Field label="Must include keywords (any)"><TagInput value={prefs.keywords} onChange={(v) => setP('keywords', v)} tone="" /></Field>
          <Field label="Exclude titles containing"><TagInput value={prefs.exclude_keywords} onChange={(v) => setP('exclude_keywords', v)} tone="miss" placeholder="e.g. Senior, Sales" /></Field>
          <Field label="Skills to prioritise"><TagInput value={prefs.skills} onChange={(v) => setP('skills', v)} suggestions={taxonomy?.skills || []} tone="" /></Field>
        </div>
        <div className="card card-body col-3">
          <h3><Globe2 size={16} style={{ verticalAlign: -3 }} /> Locations</h3>
          <Switch checked={prefs.locations.worldwide} onChange={(v) => setLoc('worldwide', v)} label="Worldwide (no location restriction)" />
          <Field label="Countries" hint={prefs.locations.worldwide ? 'Optional: preferred countries rank higher.' : 'Only jobs in these countries (plus allowed remote jobs).'}>
            <ToggleChips options={COUNTRIES} value={prefs.locations.countries} onChange={(v) => setLoc('countries', v)} />
          </Field>
          <Field label="Cities" hint="Spelling variants are understood (Bengaluru = Bangalore, Gurugram = Gurgaon, Bombay = Mumbai…).">
            <TagInput value={prefs.locations.cities} onChange={(v) => setLoc('cities', v)} tone="" placeholder="e.g. Pune, Bengaluru, Berlin" />
          </Field>
          <Field label="Remote jobs">
            <select className="select" value={prefs.locations.remote_scope} onChange={(e) => setLoc('remote_scope', e.target.value)}>
              <option value="worldwide">Include remote jobs open worldwide</option>
              <option value="countries">Include remote jobs only within my countries</option>
              <option value="none">Don't include remote jobs outside my locations</option>
            </select>
          </Field>
        </div>
      </div>

      <div className="grid-2">
        <div className="card card-body col-3">
          <h3>Job type</h3>
          <Field label="Work mode"><ToggleChips options={[['remote', 'Remote'], ['hybrid', 'Hybrid'], ['onsite', 'On-site']]} value={prefs.work_modes} onChange={(v) => setP('work_modes', v)} /></Field>
          <Field label="Employment type">
            <ToggleChips options={[['full_time', 'Full-time'], ['part_time', 'Part-time'], ['freelance', 'Freelance'], ['contract', 'Contract'], ['internship', 'Internship'], ['temporary', 'Temporary']]}
              value={prefs.employment_types} onChange={(v) => setP('employment_types', v)} />
          </Field>
          <Field label="Experience required">
            <select className="select" value={expPreset} onChange={(e) => {
              const v = e.target.value
              const [mn, mx] = PRESET[v] || [prefs.experience.min, prefs.experience.max]
              setP('experience', v === '' || v === 'mine' ? { preset: v || null, min: null, max: null }
                : { preset: v, min: v === 'custom' ? prefs.experience.min : mn, max: v === 'custom' ? prefs.experience.max : mx })
            }}>{EXP.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
          </Field>
          {expPreset === 'custom' && (
            <div className="grid-2">
              <Field label="Min years"><input className="input" type="number" min="0" value={prefs.experience.min ?? ''} onChange={(e) => setP('experience', { ...prefs.experience, min: e.target.value === '' ? null : Number(e.target.value) })} /></Field>
              <Field label="Max years"><input className="input" type="number" min="0" value={prefs.experience.max ?? ''} onChange={(e) => setP('experience', { ...prefs.experience, max: e.target.value === '' ? null : Number(e.target.value) })} /></Field>
            </div>
          )}
          <Field label="Seniority"><ToggleChips options={[['entry', 'Entry'], ['junior', 'Junior'], ['mid', 'Mid'], ['senior', 'Senior'], ['lead', 'Lead'], ['manager', 'Manager']]} value={prefs.seniority} onChange={(v) => setP('seniority', v)} /></Field>
          <Field label="Posted within">
            <select className="select" value={prefs.posted_within_days || ''} onChange={(e) => setP('posted_within_days', e.target.value ? Number(e.target.value) : null)}>
              <option value="1">24 hours</option><option value="3">3 days</option><option value="7">7 days</option><option value="14">14 days</option><option value="30">30 days</option><option value="">Any time</option>
            </select>
          </Field>
        </div>
        <div className="card card-body col-3">
          <h3>Salary & other</h3>
          <div className="grid-2">
            <Field label="Minimum salary"><input className="input" type="number" min="0" value={prefs.salary.min ?? ''} onChange={(e) => setP('salary', { ...prefs.salary, min: e.target.value === '' ? null : Number(e.target.value) })} /></Field>
            <Field label="Maximum salary"><input className="input" type="number" min="0" value={prefs.salary.max ?? ''} onChange={(e) => setP('salary', { ...prefs.salary, max: e.target.value === '' ? null : Number(e.target.value) })} /></Field>
            <Field label="Currency">
              <select className="select" value={prefs.salary.currency || ''} onChange={(e) => setP('salary', { ...prefs.salary, currency: e.target.value || null })}>
                <option value="">Any</option>{['INR', 'USD', 'EUR', 'GBP', 'CAD', 'AUD', 'AED', 'SGD', 'CHF'].map((c) => <option key={c}>{c}</option>)}
              </select>
            </Field>
            <Field label="Period">
              <select className="select" value={prefs.salary.period || 'year'} onChange={(e) => setP('salary', { ...prefs.salary, period: e.target.value })}>
                <option value="year">per year</option><option value="month">per month</option><option value="hour">per hour</option>
              </select>
            </Field>
          </div>
          <label className="check"><input type="checkbox" checked={prefs.salary.include_unknown} onChange={(e) => setP('salary', { ...prefs.salary, include_unknown: e.target.checked })} />Include jobs that don't state a salary (most don't)</label>
          <label className="check"><input type="checkbox" checked={prefs.visa_sponsorship} onChange={(e) => setP('visa_sponsorship', e.target.checked)} />I need visa sponsorship (hide jobs that say they don't sponsor)</label>
          <Field label="Industries"><TagInput value={prefs.industries} onChange={(v) => setP('industries', v)} tone="" /></Field>
          <Field label="Company sizes"><ToggleChips options={[['startup', 'Startup'], ['small', 'Small'], ['mid', 'Mid-size'], ['large', 'Large'], ['enterprise', 'Enterprise']]} value={prefs.company_sizes} onChange={(v) => setP('company_sizes', v)} /></Field>
          <p className="tiny muted">Industry and company-size preferences are used where sources provide that information; most listings don't, so they don't exclude jobs.</p>
        </div>
      </div>

      <div className="card card-body col-3">
        <h3>Automation</h3>
        <div className="grid-3">
          <Field label="Scan schedule">
            <select className="select" value={custom ? 'custom' : sp.schedule_minutes} onChange={(e) => setSp({ ...sp, schedule_minutes: e.target.value === 'custom' ? 180 : Number(e.target.value) })}>
              {SCHEDULES.map(([m, l]) => <option key={m} value={m}>{l}</option>)}<option value="custom">Custom…</option>
            </select>
          </Field>
          {custom || sp.schedule_minutes === 180 ? (
            <Field label="Every (minutes)" hint="Minimum 30"><input className="input" type="number" min="30" value={sp.schedule_minutes} onChange={(e) => setSp({ ...sp, schedule_minutes: Number(e.target.value) })} /></Field>
          ) : <div />}
          <div className="col" style={{ justifyContent: 'flex-end' }}>
            <Switch checked={sp.enabled} onChange={(v) => setSp({ ...sp, enabled: v })} label="Scheduled scans enabled" />
            <Switch checked={!!sp.is_default} onChange={(v) => setSp({ ...sp, is_default: v })} label="Default (used for match scores)" />
          </div>
        </div>
        <Alert>Scans run in the background only while JobHunt Agent is open and your computer is awake. They stop when the device sleeps or shuts down and resume automatically next time the app runs.
          {sp.last_run_at && <> Last run {timeAgo(sp.last_run_at)}.</>}</Alert>
        {sp.id && !sp.is_default && <div><Button variant="danger" icon={Trash2} onClick={() => setDel(sp)}>Delete this search</Button></div>}
      </div>
      {sp.is_default ? <Badge tone="brand">Match scores use this search's preferences</Badge> : null}
      {del && <Confirm title="Delete search?" danger message={`Delete “${del.name}”? Jobs found by it are kept.`} confirmLabel="Delete" onClose={() => setDel(null)}
        onConfirm={async () => { await api.del(`/search-profiles/${del.id}`); setSel(null); await reload(true) }} />}
    </div>
  )
}
