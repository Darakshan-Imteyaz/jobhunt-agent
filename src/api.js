// Thin client for the local backend. The per-launch token arrives in the window URL
// (?token=...) and is kept in sessionStorage; it never leaves this machine.
const params = new URLSearchParams(window.location.search)
const urlToken = params.get('token')
if (urlToken) {
  sessionStorage.setItem('agentToken', urlToken)
  window.history.replaceState(null, '', window.location.pathname + window.location.hash)
}
const TOKEN = sessionStorage.getItem('agentToken') || import.meta.env.VITE_DEV_TOKEN || ''

export class ApiError extends Error {
  constructor(message, status, body) {
    super(message)
    this.status = status
    this.body = body
  }
}

async function request(method, path, body, isForm = false) {
  const headers = { 'X-Agent-Token': TOKEN }
  let payload
  if (body !== undefined) {
    if (isForm) payload = body
    else {
      headers['Content-Type'] = 'application/json'
      payload = JSON.stringify(body)
    }
  }
  let res
  try {
    res = await fetch(`/api${path}`, { method, headers, body: payload })
  } catch {
    throw new ApiError('Cannot reach the local service. Is JobHunt Agent still running?', 0)
  }
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!res.ok) {
    const msg = (data && (data.detail || data.message)) || `Request failed (${res.status})`
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), res.status, data)
  }
  return data
}

export const api = {
  get: (p) => request('GET', p),
  post: (p, b = {}) => request('POST', p, b),
  put: (p, b = {}) => request('PUT', p, b),
  del: (p) => request('DELETE', p),
  upload: (p, form) => request('POST', p, form, true),
}

// Desktop: the backend opens the system browser. Android: the backend asks the client to navigate,
// and the app shell hands any non-local URL to the phone's browser.
export const openUrl = (url) => api.post('/open', { url })
  .then((r) => { if (r && r.open_in_client) window.location.assign(url) })
  .catch(() => window.open(url, '_blank', 'noopener'))
export const openFolder = (folder) => api.post('/open', { folder })

export function qs(obj) {
  const p = new URLSearchParams()
  Object.entries(obj).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '' && v !== false) p.set(k, v)
  })
  const s = p.toString()
  return s ? `?${s}` : ''
}
