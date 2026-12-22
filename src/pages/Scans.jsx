import { useState } from 'react'
import { Activity, Pause, Play, Radar, ShieldCheck, Square } from 'lucide-react'
import { api } from '../api'
import { Alert, Badge, Button, Drawer, Empty, Loading, useAsync, useToast } from '../components/ui'
import { fmtDateTime, sourceLabel, timeAgo } from '../components/format'

const TONE = { completed: 'green', partial: 'amber', failed: 'red', running: 'brand', interrupted: 'amber', cancelled: '', ok: 'green', skipped: '', needs_config: 'blue' }

export default function Scans({ scan, onScan, refreshKey, onChanged }) {
  const toast = useToast()
  const { data, reload } = useAsync(() => api.get('/scans'), [refreshKey], { interval: scan?.running ? 3000 : 20000 })
  const [open, setOpen] = useState(null)
  const [monitoring, setMonitoring] = useState(false)
  const cur = scan?.current
  return (
    <div className="col-4">
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div><h1>Scan activity</h1><p>Every scan, per-source results and errors. One failing source never stops the others.</p></div>
        <div className="row">
          <Button icon={ShieldCheck} loading={monitoring} onClick={async () => {
            setMonitoring(true)
            try { const r = await api.post('/monitor/run', { limit: 25 }); toast(`Checked ${r.checked} listings: ${r.changed} status change(s), ${r.unverifiable} could not be verified`, 'success'); onChanged?.() }
            catch (e) { toast(e.message, 'error') } finally { setMonitoring(false) }
          }}>Check job statuses</Button>
          {scan?.paused ? <Button icon={Play} onClick={async () => { await api.post('/pause', { paused: false }); onChanged?.() }}>Resume background work</Button>
            : <Button icon={Pause} onClick={async () => { await api.post('/pause', { paused: true }); onChanged?.() }}>Pause background work</Button>}
          {scan?.running ? <Button variant="danger" icon={Square} onClick={() => api.post('/scans/cancel')}>Stop scan</Button>
            : <Button variant="primary" icon={Radar} onClick={onScan} disabled={scan?.paused}>Scan now</Button>}
        </div>
      </div>
      {scan?.paused && <Alert kind="warn">Background operations are paused. Scheduled scans and status checks will not run until you resume.</Alert>}
      {scan?.running && cur && (
        <div className="card card-body col-3">
          <div className="row between"><b>Scanning “{cur.search_profile}” — {cur.phase}</b><span className="small muted">started {timeAgo(new Date(cur.started * 1000).toISOString())}</span></div>
          <div className="progress indeterminate"><div /></div>
          <div className="chips">
            {Object.entries(cur.sources || {}).map(([s, st]) => <Badge key={s} tone={st === 'done' ? 'green' : st === 'failed' ? 'red' : 'brand'}>{sourceLabel(s)}: {st}</Badge>)}
          </div>
        </div>
      )}
      {!data ? <Loading /> : data.length === 0 ? <Empty icon={Activity} title="No scans yet" action={<Button variant="primary" onClick={onScan}>Run first scan</Button>}>Scans also run automatically on the schedule set in Search preferences.</Empty> : (
        <div className="card">
          <table className="table">
            <thead><tr><th>Status</th><th>Started</th><th>Search</th><th>Trigger</th><th>Fetched</th><th>New</th><th>Already known</th><th>Filtered</th><th>Errors</th></tr></thead>
            <tbody>
              {data.map((s) => (
                <tr key={s.id} className="clickable" onClick={() => setOpen(s.id)}>
                  <td><Badge tone={TONE[s.status]}>{s.status}</Badge></td>
                  <td className="small">{fmtDateTime(s.started_at)}</td>
                  <td className="small">{s.search_profile || '—'}</td>
                  <td className="small">{s.trigger}</td>
                  <td>{s.fetched}</td><td><b>{s.new_jobs}</b></td><td>{s.duplicates}</td><td className="muted">{s.filtered_out}</td>
                  <td>{s.errors ? <Badge tone="red">{s.errors}</Badge> : 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {open && <ScanDetail id={open} onClose={() => { setOpen(null); reload(true) }} />}
    </div>
  )
}

function ScanDetail({ id, onClose }) {
  const { data } = useAsync(() => api.get(`/scans/${id}`), [id])
  return (
    <Drawer onClose={onClose} head={<h2>Scan #{id}</h2>}>
      {!data ? <Loading /> : (
        <div className="col-4">
          <p className="text-2">{fmtDateTime(data.started_at)} → {fmtDateTime(data.finished_at)} · <Badge tone={TONE[data.status]}>{data.status}</Badge></p>
          <div className="card">
            <table className="table">
              <thead><tr><th>Source</th><th>Result</th><th>Fetched</th><th>New</th><th>Known</th><th>Filtered</th><th>Details</th></tr></thead>
              <tbody>
                {data.sources.map((s) => (
                  <tr key={s.id}>
                    <td><b>{sourceLabel(s.source)}</b></td><td><Badge tone={TONE[s.status] || 'red'}>{s.status}</Badge></td>
                    <td>{s.fetched}</td><td>{s.new_jobs}</td><td>{s.duplicates}</td><td>{s.filtered_out}</td>
                    <td className="small text-2" style={{ maxWidth: 320 }}>{s.error || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <div className="section-title">Log</div>
            <div className="card card-body mono" style={{ maxHeight: 380, overflow: 'auto', whiteSpace: 'pre-wrap' }}>
              {data.log.length === 0 ? 'No log entries.' : data.log.map((l, i) => (
                <div key={i} style={{ color: l.level === 'error' ? 'var(--red)' : l.level === 'warn' ? 'var(--amber)' : undefined }}>
                  {l.t?.slice(11, 19)} {l.source ? `[${l.source}] ` : ''}{l.msg}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </Drawer>
  )
}
