import { useState } from 'react'
import { FileText, Link2, Mail } from 'lucide-react'
import { api } from '../api'
import { Alert, Button, Modal, useToast } from '../components/ui'

export default function ImportDialog({ onClose, onDone, onOpenJob }) {
  const toast = useToast()
  const [mode, setMode] = useState('url')
  const [form, setForm] = useState({ url: '', text: '', title: '', company: '' })
  const [needsText, setNeedsText] = useState(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [file, setFile] = useState(null)
  const f = (k) => ({ value: form[k], onChange: (e) => setForm({ ...form, [k]: e.target.value }) })

  const submit = async () => {
    setBusy(true)
    try {
      let r
      if (mode === 'email') {
        const fd = new FormData()
        fd.append('file', file)
        r = await api.upload('/import/email', fd)
      } else if (mode === 'url' && !needsText) {
        r = await api.post('/import/url', { url: form.url, title: form.title || undefined, company: form.company || undefined })
      } else {
        r = await api.post('/import/text', { url: form.url || undefined, text: form.text, title: form.title || undefined, company: form.company || undefined })
      }
      setResult(r)
      onDone()
      toast(r.message || `${r.new} new, ${r.duplicates} already known`, 'success')
    } catch (e) {
      if (e.status === 422 && e.body?.needs_text) {
        setNeedsText(e.body.detail)
      } else toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title="Import a job, hiring post or job alerts" onClose={onClose} width={620}
      footer={result ? <Button variant="primary" onClick={onClose}>Done</Button> : (
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={busy} onClick={submit}
            disabled={(mode === 'url' && !form.url) || (mode === 'text' && form.text.length < 20) || (mode === 'email' && !file) || (needsText && form.text.length < 20 && !form.title)}>
            Import
          </Button>
        </>
      )}>
      {result ? (
        <div className="col-3">
          <Alert kind="success">{result.message || `Imported ${result.imported}: ${result.new} new, ${result.duplicates} already known (merged, not duplicated).`}</Alert>
          <div className="col">
            {result.jobs?.slice(0, 12).map((j) => (
              <div key={`${j.id}-${j.title}`} className="row between card" style={{ padding: '8px 12px' }}>
                <span className="truncate"><b>{j.title}</b> <span className="muted">{j.company || ''}</span></span>
                <span className="row"><span className={`badge ${j.outcome === 'new' ? 'green' : ''}`}>{j.outcome === 'new' ? 'new' : 'already known'}</span>
                  <Button size="sm" onClick={() => { onClose(); onOpenJob(j.id) }}>Open</Button></span>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="col-4">
          <div className="seg">
            <button className={mode === 'url' ? 'active' : ''} onClick={() => { setMode('url'); setNeedsText(null) }}><Link2 size={13} /> Link</button>
            <button className={mode === 'text' ? 'active' : ''} onClick={() => setMode('text')}><FileText size={13} /> Paste text</button>
            <button className={mode === 'email' ? 'active' : ''} onClick={() => setMode('email')}><Mail size={13} /> Alert e-mails</button>
          </div>
          {mode !== 'email' && (
            <div className="field"><label>Job or post URL {mode === 'text' && <span className="muted">(optional, kept as the original link)</span>}</label>
              <input className="input" placeholder="https://…" {...f('url')} />
            </div>
          )}
          {needsText && <Alert kind="warn">{needsText}</Alert>}
          {(mode === 'text' || needsText) && (
            <>
              <div className="field"><label>Job / post text</label><textarea className="textarea" rows={8} placeholder="Paste the job description or hiring post here" {...f('text')} /></div>
              <div className="grid-2">
                <div className="field"><label>Title (optional)</label><input className="input" {...f('title')} /></div>
                <div className="field"><label>Company (optional)</label><input className="input" {...f('company')} /></div>
              </div>
            </>
          )}
          {mode === 'email' && (
            <div className="col-3">
              <p className="text-2 small">
                Export job-alert e-mails from your mail app as <code>.eml</code> (single e-mail) or <code>.mbox</code> (folder) and import them here.
                Supported: LinkedIn, Naukri, Indeed, Glassdoor, Foundit, Instahyre, Wellfound, Cutshort, Hirist, iimjobs. Nothing is sent anywhere.
              </p>
              <input type="file" accept=".eml,.mbox,message/rfc822" onChange={(e) => setFile(e.target.files?.[0] || null)} />
            </div>
          )}
          {mode === 'url' && !needsText && (
            <p className="small muted">Pages that permit it are read for structured job data. LinkedIn and other restricted sites are never fetched automatically — you'll be asked to paste the text, and the original link is preserved.</p>
          )}
        </div>
      )}
    </Modal>
  )
}
