/**
 * Thin fetch wrapper for the LogSense API.
 * Every failure becomes an ApiError carrying the backend's error envelope.
 */

export const API_BASE = (import.meta.env.VITE_API_URL ?? '/api').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(status, code, message, details = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

/** Build a query string; arrays repeat the key (level=ERROR&level=CRITICAL), empty values are dropped. */
export function buildQuery(params = {}) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) value.forEach((v) => search.append(key, String(v)))
    else search.append(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export async function parseError(response) {
  let body = null
  try {
    body = await response.json()
  } catch {
    /* non-JSON error body */
  }
  const err = body?.error
  return new ApiError(
    response.status,
    err?.code ?? 'http_error',
    err?.message ?? `Request failed with status ${response.status}`,
    err?.details ?? null,
  )
}

export async function request(path, { params, method = 'GET', body, signal } = {}) {
  let response
  try {
    response = await fetch(`${API_BASE}${path}${buildQuery(params)}`, {
      method,
      signal,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError(0, 'network_error', 'Cannot reach the LogSense API. Is the backend running?')
  }
  if (!response.ok) throw await parseError(response)
  if (response.status === 204) return null
  return response.json()
}

/** Upload with progress events (fetch has no upload progress). */
export function uploadLogFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const form = new FormData()
    form.append('file', file)
    xhr.open('POST', `${API_BASE}/logs/upload`)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100))
    }
    xhr.onload = () => {
      let body = null
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body)
      else {
        const err = body?.error
        reject(new ApiError(xhr.status, err?.code ?? 'http_error', err?.message ?? `Upload failed (${xhr.status})`))
      }
    }
    xhr.onerror = () => reject(new ApiError(0, 'network_error', 'Upload failed: cannot reach the API.'))
    xhr.send(form)
  })
}

export function filenameFromDisposition(header, fallback) {
  const match = /filename="?([^";]+)"?/i.exec(header ?? '')
  return match ? match[1] : fallback
}

/** Download a report and hand it to the browser as a file. */
export async function downloadReport(params) {
  let response
  try {
    response = await fetch(`${API_BASE}/reports/export${buildQuery(params)}`)
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the LogSense API.')
  }
  if (!response.ok) throw await parseError(response)
  const blob = await response.blob()
  const name = filenameFromDisposition(
    response.headers.get('Content-Disposition'),
    `logsense_${params.type}.${params.format}`,
  )
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return name
}

export const api = {
  files: {
    list: (params, signal) => request('/logs/files', { params, signal }),
    get: (id, signal) => request(`/logs/files/${id}`, { signal }),
    remove: (id) => request(`/logs/files/${id}`, { method: 'DELETE' }),
  },
  entries: {
    list: (params, signal) => request('/logs/entries', { params, signal }),
    get: (id, signal) => request(`/logs/entries/${id}`, { signal }),
  },
  services: (fileId, signal) => request('/logs/services', { params: { file_id: fileId }, signal }),
  dashboard: (params, signal) => request('/dashboard/summary', { params, signal }),
  anomalies: {
    list: (params, signal) => request('/anomalies', { params, signal }),
    get: (id, params, signal) => request(`/anomalies/${id}`, { params, signal }),
    setStatus: (id, status) => request(`/anomalies/${id}`, { method: 'PATCH', body: { status } }),
    explain: (id, forceRefresh = false) =>
      request(`/anomalies/${id}/explain`, { method: 'POST', params: { force_refresh: forceRefresh || undefined } }),
  },
  errors: {
    patterns: (params, signal) => request('/errors/patterns', { params, signal }),
    categories: (params, signal) => request('/errors/categories', { params, signal }),
  },
  system: {
    health: (signal) => request('/health', { signal }),
    settings: (signal) => request('/settings', { signal }),
    modelInfo: (signal) => request('/model/info', { signal }),
  },
}
