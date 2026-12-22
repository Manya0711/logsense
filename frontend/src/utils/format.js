const nf = new Intl.NumberFormat('en-US')
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 })

export const formatNumber = (n) => (n === null || n === undefined ? '—' : nf.format(n))
export const formatCompact = (n) => (n === null || n === undefined ? '—' : compact.format(n))
export const formatPercent = (n, digits = 1) =>
  n === null || n === undefined ? '—' : `${Number(n).toFixed(digits)}%`
export const formatScore = (n) => (n === null || n === undefined ? '—' : Number(n).toFixed(3))

export function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return '—'
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let i = 0
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024
    i += 1
  }
  return `${value.toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}

/** Log timestamps are shown in UTC to match the logs themselves. */
export function formatDateTime(iso, { seconds = true } = {}) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  const s = d.toISOString().replace('T', ' ')
  return seconds ? s.slice(0, 19) : s.slice(0, 16)
}

export function formatBucket(iso, bucket) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const iso16 = d.toISOString()
  if (bucket === 'day') return iso16.slice(5, 10)
  if (bucket === 'hour') return `${iso16.slice(5, 10)} ${iso16.slice(11, 13)}h`
  return iso16.slice(11, 16)
}

export function formatRelative(iso, now = Date.now()) {
  if (!iso) return '—'
  const diff = Math.round((now - new Date(iso).getTime()) / 1000)
  if (diff < 60) return 'just now'
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`
  return `${Math.floor(diff / 86400)} d ago`
}

export const titleCase = (text) =>
  (text ?? '').toLowerCase().replace(/(^|[_\s])(\w)/g, (_, sep, c) => `${sep ? ' ' : ''}${c.toUpperCase()}`)

const BUCKET_MS = { minute: 60_000, hour: 3_600_000, day: 86_400_000 }

/**
 * The API returns only non-empty buckets. Insert zero rows for the gaps so a
 * time axis never silently joins across periods with no logs.
 * Capped to avoid generating huge arrays for sparse, long ranges.
 */
export function fillTimeBuckets(rows, bucket, maxPoints = 2000) {
  const step = BUCKET_MS[bucket]
  if (!step || rows.length < 2) return rows
  const byTime = new Map(rows.map((r) => [new Date(r.bucket).getTime(), r]))
  const first = new Date(rows[0].bucket).getTime()
  const last = new Date(rows[rows.length - 1].bucket).getTime()
  if ((last - first) / step > maxPoints) return rows
  const out = []
  for (let t = first; t <= last; t += step) {
    out.push(byTime.get(t) ?? { bucket: new Date(t).toISOString(), total: 0, anomalies: 0, errors: 0 })
  }
  return out
}
