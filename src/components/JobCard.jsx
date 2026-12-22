import { AlertTriangle, Bookmark, BookmarkCheck, Briefcase, Building2, Clock, ExternalLink, Layers, MapPin, Megaphone, Wallet } from 'lucide-react'
import { openUrl } from '../api'
import { Badge, Button, Logo, ScoreRing } from './ui'
import { APP_STATUS, EMP_TYPE, JOB_STATUS, WORK_MODE, fmtExperience, fmtSalary, sourceLabel, timeAgo } from './format'

export default function JobCard({ job, onOpen, onSave }) {
  const st = JOB_STATUS[job.status] || JOB_STATUS.unknown
  const closed = ['closed', 'expired', 'unavailable'].includes(job.status)
  const salary = fmtSalary(job)
  const exp = fmtExperience(job.experience_min, job.experience_max)
  const saved = !!job.application_status
  return (
    <article className={`job-card ${job.is_new ? 'is-new' : ''} ${closed ? 'closed' : ''}`} onClick={() => onOpen(job.id)}
      tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && onOpen(job.id)} aria-label={`${job.title} at ${job.company_name || 'unknown company'}`}>
      <Logo name={job.company_name || job.author_name} url={job.logo_url} />
      <div style={{ minWidth: 0 }}>
        <div className="row wrap" style={{ gap: 6 }}>
          <span className="job-title">{job.title}</span>
          {job.is_new && <Badge tone="brand">New</Badge>}
          {job.kind === 'post' && <Badge tone="blue" icon={Megaphone}>Hiring post</Badge>}
          {job.application_status && <Badge tone={APP_STATUS[job.application_status]?.tone}>{APP_STATUS[job.application_status]?.label}</Badge>}
          {job.warnings?.length > 0 && (
            <Badge tone={job.warnings.some((w) => w.severity === 'high') ? 'red' : 'amber'} icon={AlertTriangle} title={job.warnings.map((w) => w.message).join('\n')}>
              {job.warnings.length} warning{job.warnings.length > 1 ? 's' : ''}
            </Badge>
          )}
        </div>
        <div className="job-meta">
          <span><Building2 size={13} />{job.company_name || job.author_name || 'Company not stated'}</span>
          {job.location_text && <span><MapPin size={13} />{job.location_text}</span>}
          {job.work_mode && <span>{WORK_MODE[job.work_mode]}</span>}
          {job.employment_type && <span><Briefcase size={13} />{EMP_TYPE[job.employment_type] || job.employment_type}</span>}
          {exp && <span>{exp}</span>}
          {salary && <span><Wallet size={13} />{salary}</span>}
        </div>
        <div className="job-meta" style={{ marginTop: 8 }}>
          <span title={`First discovered ${job.first_seen_at}`}><Clock size={13} />Found {timeAgo(job.first_seen_at)}{job.posted_at ? ` · posted ${timeAgo(job.posted_at)}` : ''}</span>
          <span><Layers size={13} />{(job.sources || []).map(sourceLabel).join(', ')}{job.source_count > 1 ? ` (${job.source_count} links)` : ''}</span>
          <span className={`status-pill`} style={{ color: `var(--${st.tone || 'text-3'})` }} title={job.status_reason || ''}>
            <span className="dot" />{st.label}
          </span>
          {job.data_completeness === 'partial' && <span title="Only a snippet is available from this source">Partial details</span>}
        </div>
      </div>
      <div className="job-actions" onClick={(e) => e.stopPropagation()}>
        <ScoreRing score={job.match_score} />
        <div className="row">
          <Button size="sm" variant="ghost" icon={saved ? BookmarkCheck : Bookmark} onClick={() => onSave(job)} title={saved ? 'Tracked' : 'Save job'}
            aria-label={saved ? 'Tracked' : 'Save job'} />
          {(job.apply_url || job.original_url) && (
            <Button size="sm" icon={ExternalLink} onClick={() => openUrl(job.apply_url || job.original_url)}>
              {job.kind === 'post' ? 'Open post' : 'Apply'}
            </Button>
          )}
        </div>
      </div>
    </article>
  )
}
