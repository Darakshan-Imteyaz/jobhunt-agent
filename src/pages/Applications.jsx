import { useState } from 'react'
import { Calendar, KanbanSquare, List, Send } from 'lucide-react'
import { api } from '../api'
import { Badge, Empty, ErrorBox, ScoreRing, Skeleton, useAsync, useToast } from '../components/ui'
import { APP_STATUS, JOB_STATUS, fmtDate, fmtDateTime, timeAgo } from '../components/format'

const COLUMNS = ['saved', 'interested', 'applied', 'assessment', 'interview', 'offer', 'selected', 'rejected']

export default function Applications({ onOpenJob, refreshKey }) {
  const toast = useToast()
  const [mode, setMode] = useState('board')
  const { data, error, loading, reload } = useAsync(() => api.get('/applications'), [refreshKey])
  const move = async (a, status) => {
    try {
      await api.put(`/applications/${a.id}`, { status })
      reload(true)
    } catch (e) {
      toast(e.message, 'error')
    }
  }
  if (loading && !data) return <Skeleton h={120} n={3} />
  return (
    <div>
      <div className="page-head">
        <div><h1>Applications</h1><p>Your pipeline. Background scans never change these statuses or notes.</p></div>
        <div className="seg">
          <button className={mode === 'board' ? 'active' : ''} onClick={() => setMode('board')}><KanbanSquare size={13} /> Board</button>
          <button className={mode === 'list' ? 'active' : ''} onClick={() => setMode('list')}><List size={13} /> List</button>
        </div>
      </div>
      <ErrorBox error={error} onRetry={reload} />
      {data && data.length === 0 ? (
        <Empty icon={Send} title="No tracked jobs yet">Open any job and choose “Track job” to start your pipeline.</Empty>
      ) : data && mode === 'board' ? (
        <div className="kanban">
          {[...COLUMNS, 'not_interested', 'expired'].filter((c) => COLUMNS.includes(c) || data.some((a) => a.status === c)).map((col) => {
            const items = data.filter((a) => a.status === col)
            return (
              <div key={col} className="kanban-col" onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => { const id = Number(e.dataTransfer.getData('text/plain')); const a = data.find((x) => x.id === id); if (a && a.status !== col) move(a, col) }}>
                <h4><span>{APP_STATUS[col].label}</span><span>{items.length}</span></h4>
                {items.map((a) => (
                  <div key={a.id} className="kanban-card" draggable onDragStart={(e) => e.dataTransfer.setData('text/plain', String(a.id))} onClick={() => onOpenJob(a.job_id)}>
                    <div className="row between" style={{ alignItems: 'flex-start' }}>
                      <div style={{ minWidth: 0 }}>
                        <b className="truncate" style={{ display: 'block' }}>{a.title}</b>
                        <span className="small muted">{a.company_name || '—'}</span>
                      </div>
                      {a.match_score != null && <Badge tone="brand">{Math.round(a.match_score)}%</Badge>}
                    </div>
                    <div className="row wrap mt-2" style={{ gap: 6 }}>
                      {a.job_status !== 'active' && <Badge tone={JOB_STATUS[a.job_status]?.tone}>{JOB_STATUS[a.job_status]?.label}</Badge>}
                      {a.interview_at && <Badge tone="amber" icon={Calendar}>{fmtDate(a.interview_at)}</Badge>}
                      {a.follow_up_at && <Badge tone="blue">Follow up {fmtDate(a.follow_up_at)}</Badge>}
                    </div>
                    <select className="select mt-2" style={{ height: 28, fontSize: 12 }} value={a.status} onClick={(e) => e.stopPropagation()} onChange={(e) => move(a, e.target.value)} aria-label="Change status">
                      {Object.entries(APP_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                    </select>
                  </div>
                ))}
              </div>
            )
          })}
        </div>
      ) : data && (
        <div className="card">
          <table className="table">
            <thead><tr><th>Job</th><th>Status</th><th>Match</th><th>Applied</th><th>Interview</th><th>Follow-up</th><th>Updated</th></tr></thead>
            <tbody>
              {data.map((a) => (
                <tr key={a.id} className="clickable" onClick={() => onOpenJob(a.job_id)}>
                  <td><b>{a.title}</b><div className="small muted">{a.company_name} · {a.location_text}</div></td>
                  <td><Badge tone={APP_STATUS[a.status]?.tone}>{APP_STATUS[a.status]?.label}</Badge></td>
                  <td><ScoreRing score={a.match_score != null ? Math.round(a.match_score) : null} /></td>
                  <td className="small">{fmtDate(a.applied_at)}</td>
                  <td className="small">{a.interview_at ? fmtDateTime(a.interview_at) : '—'}</td>
                  <td className="small">{a.follow_up_at ? fmtDateTime(a.follow_up_at) : '—'}</td>
                  <td className="small muted">{timeAgo(a.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
