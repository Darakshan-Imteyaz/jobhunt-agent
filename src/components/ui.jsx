import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react'

// ------------------------------------------------------------------ toasts
const ToastCtx = createContext(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((message, kind = 'info') => {
    const id = Math.random().toString(36).slice(2)
    setItems((xs) => [...xs, { id, message, kind }])
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), kind === 'error' ? 7000 : 4000)
  }, [])
  const Icon = { error: XCircle, success: CheckCircle2, info: Info }
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => {
          const I = Icon[t.kind] || Info
          return (
            <div key={t.id} className={`toast ${t.kind}`}>
              <I size={18} color={t.kind === 'error' ? 'var(--red)' : t.kind === 'success' ? 'var(--green)' : 'var(--brand)'} />
              <div className="grow">{t.message}</div>
              <button className="btn btn-ghost btn-sm btn-icon" onClick={() => setItems((xs) => xs.filter((x) => x.id !== t.id))} aria-label="Dismiss">
                <X size={14} />
              </button>
            </div>
          )
        })}
      </div>
    </ToastCtx.Provider>
  )
}

// ------------------------------------------------------------------ data hook
export function useAsync(fn, deps = [], { interval } = {}) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const fnRef = useRef(fn)
  fnRef.current = fn
  const run = useCallback(async (silent = false) => {
    if (!silent) setState((s) => ({ ...s, loading: true }))
    try {
      const data = await fnRef.current()
      setState({ data, error: null, loading: false })
      return data
    } catch (error) {
      setState((s) => ({ ...s, error, loading: false }))
      return null
    }
  }, [])
  useEffect(() => {
    run()
    if (!interval) return undefined
    const t = setInterval(() => run(true), interval)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return { ...state, reload: run, setData: (d) => setState((s) => ({ ...s, data: typeof d === 'function' ? d(s.data) : d })) }
}

// ------------------------------------------------------------------ primitives
export function Button({ variant, size, icon: Icon, loading, children, className = '', ...rest }) {
  const cls = ['btn', variant && `btn-${variant}`, size && `btn-${size}`, !children && 'btn-icon', className].filter(Boolean).join(' ')
  return (
    <button type="button" className={cls} disabled={loading || rest.disabled} {...rest}>
      {loading ? <span className="spinner" style={{ width: 14, height: 14 }} /> : Icon && <Icon size={size === 'sm' ? 14 : 16} />}
      {children}
    </button>
  )
}

export function Badge({ tone, children, title, icon: Icon }) {
  return (
    <span className={`badge ${tone || ''}`} title={title}>
      {Icon && <Icon size={12} />}
      {children}
    </span>
  )
}

export function Spinner({ lg }) {
  return <span className={`spinner ${lg ? 'lg' : ''}`} role="progressbar" aria-label="Loading" />
}

export function Loading({ label = 'Loading…' }) {
  return (
    <div className="empty">
      <Spinner lg />
      <span>{label}</span>
    </div>
  )
}

export function Skeleton({ h = 80, n = 3 }) {
  return (
    <div className="col-3">
      {Array.from({ length: n }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height: h }} />
      ))}
    </div>
  )
}

export function Empty({ icon: Icon = Info, title, children, action }) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Icon size={26} />
      </div>
      <h3>{title}</h3>
      {children && <div style={{ maxWidth: 480 }}>{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null
  return (
    <div className="alert error">
      <AlertTriangle size={18} color="var(--red)" />
      <div className="grow">{error.message || String(error)}</div>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  )
}

export function Alert({ kind = 'info', icon: Icon = Info, children }) {
  return (
    <div className={`alert ${kind}`}>
      <Icon size={17} />
      <div className="grow">{children}</div>
    </div>
  )
}

export function Switch({ checked, onChange, disabled, label }) {
  return (
    <label className="row" style={{ cursor: disabled ? 'not-allowed' : 'pointer' }}>
      <span className="switch">
        <input type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
        <span />
      </span>
      {label && <span>{label}</span>}
    </label>
  )
}

export function Field({ label, hint, children }) {
  return (
    <div className="field">
      {label && <label>{label}</label>}
      {children}
      {hint && <span className="hint">{hint}</span>}
    </div>
  )
}

export function Modal({ title, children, onClose, footer, width }) {
  useEffect(() => {
    const k = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  return (
    <>
      <div className="overlay" onClick={onClose} />
      <div className="modal" role="dialog" aria-modal="true" style={width ? { width } : undefined}>
        <div className="modal-head row between">
          <h2>{title}</h2>
          <Button variant="ghost" size="sm" icon={X} onClick={onClose} aria-label="Close" />
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </>
  )
}

export function Drawer({ children, onClose, head }) {
  useEffect(() => {
    const k = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  return (
    <>
      <div className="overlay" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">{head}</div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>
  )
}

export function TagInput({ value = [], onChange, placeholder = 'Type and press Enter', suggestions = [], tone }) {
  const [text, setText] = useState('')
  const add = (v) => {
    const t = (v ?? text).trim()
    if (!t) return
    if (!value.some((x) => x.toLowerCase() === t.toLowerCase())) onChange([...value, t])
    setText('')
  }
  const listId = useRef(`dl-${Math.random().toString(36).slice(2)}`).current
  return (
    <div className="col">
      <div className="chips">
        {value.map((v) => (
          <span key={v} className={`chip ${tone || 'on'}`}>
            {v}
            <button onClick={() => onChange(value.filter((x) => x !== v))} aria-label={`Remove ${v}`}>
              <X size={12} />
            </button>
          </span>
        ))}
      </div>
      <input
        className="input"
        value={text}
        list={suggestions.length ? listId : undefined}
        placeholder={placeholder}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault()
            add()
          } else if (e.key === 'Backspace' && !text && value.length) onChange(value.slice(0, -1))
        }}
        onBlur={() => text && add()}
      />
      {suggestions.length > 0 && (
        <datalist id={listId}>
          {suggestions.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      )}
    </div>
  )
}

export function ToggleChips({ options, value = [], onChange }) {
  return (
    <div className="chips">
      {options.map(([v, label]) => {
        const on = value.includes(v)
        return (
          <span key={v} className={`chip toggle-chip ${on ? 'on' : ''}`} role="checkbox" aria-checked={on} tabIndex={0}
            onClick={() => onChange(on ? value.filter((x) => x !== v) : [...value, v])}
            onKeyDown={(e) => e.key === ' ' && (e.preventDefault(), onChange(on ? value.filter((x) => x !== v) : [...value, v]))}>
            {label}
          </span>
        )
      })}
    </div>
  )
}

export function ScoreRing({ score, lg, title }) {
  if (score === null || score === undefined) {
    return (
      <div className={`score na ${lg ? 'lg' : ''}`} title="Not scored yet">
        <b>n/a</b>
      </div>
    )
  }
  const c = score >= 75 ? 'var(--green)' : score >= 60 ? 'var(--teal)' : score >= 45 ? 'var(--amber)' : 'var(--red)'
  return (
    <div className={`score ${lg ? 'lg' : ''}`} style={{ '--v': score, '--c': c }} title={title || `${score}% match`}>
      <b>{score}%</b>
    </div>
  )
}

export function Logo({ name, url, size }) {
  const [broken, setBroken] = useState(false)
  const initials = (name || '?').split(/\s+/).map((w) => w[0]).join('').slice(0, 2).toUpperCase()
  return (
    <div className="logo" style={size ? { width: size, height: size } : undefined}>
      {url && !broken ? <img src={url} alt="" onError={() => setBroken(true)} referrerPolicy="no-referrer" /> : initials}
    </div>
  )
}

export function Pager({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  if (pages <= 1) return null
  return (
    <div className="row center mt-4">
      <Button size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        Previous
      </Button>
      <span className="muted small">
        Page {page} of {pages} · {total} results
      </span>
      <Button size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        Next
      </Button>
    </div>
  )
}

export function Confirm({ title, message, confirmLabel = 'Confirm', danger, onConfirm, onClose, typeToConfirm }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Modal title={title} onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant={danger ? 'danger' : 'primary'} loading={busy} disabled={typeToConfirm && text !== typeToConfirm}
            onClick={async () => {
              setBusy(true)
              try {
                await onConfirm()
                onClose()
              } finally {
                setBusy(false)
              }
            }}>
            {confirmLabel}
          </Button>
        </>
      }>
      <p className="text-2">{message}</p>
      {typeToConfirm && (
        <div className="field mt-3">
          <label>
            Type <code>{typeToConfirm}</code> to confirm
          </label>
          <input className="input" value={text} onChange={(e) => setText(e.target.value)} autoFocus />
        </div>
      )}
    </Modal>
  )
}
