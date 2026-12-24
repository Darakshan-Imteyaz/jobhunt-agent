export const SOURCE_LABELS = {
  greenhouse: 'Greenhouse', lever: 'Lever', ashby: 'Ashby', smartrecruiters: 'SmartRecruiters', recruitee: 'Recruitee', personio: 'Personio',
  workable: 'Workable', company_careers: 'Career page', remotive: 'Remotive', remoteok: 'Remote OK', arbeitnow: 'Arbeitnow', jobicy: 'Jobicy',
  himalayas: 'Himalayas', weworkremotely: 'We Work Remotely', hn_whoishiring: 'HN Who is hiring', adzuna: 'Adzuna', jooble: 'Jooble',
  reddit: 'Reddit', linkedin_search: 'LinkedIn (search)', manual_import: 'Imported', url_import: 'Imported URL',
}
export const sourceLabel = (s) => SOURCE_LABELS[s] || (s?.startsWith('email_') ? `${s.slice(6)} alert e-mail` : (s || '').replace(/_/g, ' '))

export const JOB_STATUS = {
  active: { label: 'Active', tone: 'green' },
  closed: { label: 'Closed', tone: 'red' },
  expired: { label: 'Expired', tone: 'red' },
  unavailable: { label: 'Unavailable', tone: 'red' },
  unknown: { label: 'Not verified', tone: '' },
  requires_verification: { label: 'Needs verification', tone: 'amber' },
}

export const APP_STATUS = {
  new: { label: 'New', tone: '' }, interested: { label: 'Interested', tone: 'blue' }, saved: { label: 'Saved', tone: 'brand' },
  applied: { label: 'Applied', tone: 'teal' }, assessment: { label: 'Assessment', tone: 'amber' }, interview: { label: 'Interview', tone: 'amber' },
  offer: { label: 'Offer', tone: 'green' }, selected: { label: 'Selected', tone: 'green' }, rejected: { label: 'Rejected', tone: 'red' },
  not_interested: { label: 'Not interested', tone: '' }, expired: { label: 'Expired', tone: '' },
}
export const APP_ORDER = ['saved', 'interested', 'applied', 'assessment', 'interview', 'offer', 'selected', 'rejected', 'not_interested', 'expired', 'new']

export const WORK_MODE = { remote: 'Remote', hybrid: 'Hybrid', onsite: 'On-site' }

export const COUNTRIES = [['IN', 'India'], ['US', 'United States'], ['GB', 'United Kingdom'], ['DE', 'Germany'], ['NL', 'Netherlands'], ['CA', 'Canada'],
  ['AU', 'Australia'], ['AE', 'UAE'], ['SG', 'Singapore'], ['IE', 'Ireland'], ['FR', 'France'], ['ES', 'Spain'], ['SE', 'Sweden'], ['CH', 'Switzerland'],
  ['PL', 'Poland'], ['PT', 'Portugal'], ['JP', 'Japan'], ['NZ', 'New Zealand'], ['SA', 'Saudi Arabia'], ['QA', 'Qatar'], ['BR', 'Brazil'], ['MX', 'Mexico'],
  ['ZA', 'South Africa'], ['PH', 'Philippines'], ['MY', 'Malaysia']]
export const EMP_TYPE = { full_time: 'Full-time', part_time: 'Part-time', contract: 'Contract', freelance: 'Freelance', internship: 'Internship', temporary: 'Temporary' }

export function timeAgo(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const s = (Date.now() - d.getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`
  return d.toLocaleDateString()
}

export const fmtDate = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '—')
export const fmtDateTime = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '—')

export function fmtExperience(min, max) {
  if (min === null || min === undefined) return null
  if (max === null || max === undefined) return `${min}+ yrs`
  if (min === max) return `${min} yrs`
  return `${min}–${max} yrs`
}

export function fmtSalary(j) {
  const { salary_min: a, salary_max: b, salary_currency: c, salary_period: p, salary_text: t } = j
  if (a == null && b == null) return t || null
  const f = (n) => (n >= 100000 && c === 'INR' ? `${(n / 100000).toFixed(n % 100000 ? 1 : 0)}L` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`)
  const range = a != null && b != null && a !== b ? `${f(a)}–${f(b)}` : f(a ?? b)
  return `${c ? `${c} ` : ''}${range}${p ? ` / ${p}` : ''}`
}

// local datetime-input helpers
export const toLocalInput = (iso) => {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}
export const fromLocalInput = (v) => (v ? new Date(v).toISOString() : '')
