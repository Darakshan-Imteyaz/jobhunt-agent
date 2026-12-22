import { Bell, CheckCheck, Trash2 } from 'lucide-react'
import { api } from '../api'
import { Badge, Button, Empty, Loading, useAsync } from '../components/ui'
import { timeAgo } from '../components/format'

const TYPE = { new_jobs: ['New jobs', 'brand'], high_match: ['High match', 'green'], status_change: ['Status change', 'amber'], broken_link: ['Broken link', 'red'],
  scan_complete: ['Scan', ''], source_failure: ['Source failure', 'red'], contact_found: ['Contact', 'blue'], follow_up: ['Follow-up', 'teal'] }

export function NotificationList({ items, onOpenJob, onRead, compact }) {
  if (!items.length) return <Empty icon={Bell} title="You're all caught up">Notifications appear for genuinely new matches, status changes, reminders and source problems.</Empty>
  return items.map((n) => (
    <div key={n.id} className={`list-item ${n.read_at ? '' : 'unread'}`} style={{ cursor: 'pointer' }}
      onClick={() => { onRead(n); if (n.job_id) onOpenJob(n.job_id) }}>
      <div className="grow" style={{ minWidth: 0 }}>
        <div className="row"><Badge tone={TYPE[n.type]?.[1]}>{TYPE[n.type]?.[0] || n.type}</Badge><span className="tiny muted">{timeAgo(n.created_at)}</span></div>
        <div className={compact ? 'truncate' : ''} style={{ fontWeight: 600, marginTop: 4 }}>{n.title}</div>
        {n.body && <div className="small text-2">{n.body}</div>}
      </div>
    </div>
  ))
}

export default function Notifications({ onOpenJob, refreshKey, onChanged }) {
  const { data, reload } = useAsync(() => api.get('/notifications?limit=300'), [refreshKey])
  const read = async (n) => {
    if (!n.read_at) {
      await api.post(`/notifications/${n.id}/read`)
      reload(true)
      onChanged?.()
    }
  }
  return (
    <div>
      <div className="page-head">
        <div><h1>Notifications</h1><p>Duplicates of jobs you've already seen never trigger notifications. Configure types in Settings.</p></div>
        <div className="row">
          <Button icon={CheckCheck} onClick={async () => { await api.post('/notifications/read-all'); reload(true); onChanged?.() }}>Mark all read</Button>
          <Button variant="ghost" icon={Trash2} onClick={async () => { await api.del('/notifications'); reload(true) }}>Clear read</Button>
        </div>
      </div>
      {!data ? <Loading /> : <div className="card"><NotificationList items={data.items} onOpenJob={onOpenJob} onRead={read} /></div>}
    </div>
  )
}
