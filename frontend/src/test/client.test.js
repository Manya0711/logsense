import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, buildQuery, filenameFromDisposition, request } from '../api/client'

afterEach(() => vi.restoreAllMocks())

describe('buildQuery', () => {
  it('repeats array keys and drops empty values', () => {
    expect(buildQuery({ level: ['ERROR', 'CRITICAL'], search: '', file_id: null, page: 2, x: undefined })).toBe(
      '?level=ERROR&level=CRITICAL&page=2',
    )
    expect(buildQuery({})).toBe('')
  })

  it('encodes special characters', () => {
    expect(buildQuery({ search: 'a&b=c' })).toBe('?search=a%26b%3Dc')
  })
})

describe('request', () => {
  it('returns parsed JSON on success', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ ok: 1 }), { status: 200 }))
    await expect(request('/health')).resolves.toEqual({ ok: 1 })
    expect(fetch).toHaveBeenCalledWith('/api/health', expect.objectContaining({ method: 'GET' }))
  })

  it('maps the backend error envelope to ApiError', async () => {
    const body = { error: { code: 'not_found', message: 'Log file 9 not found', details: null } }
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(body), { status: 404 }))
    const err = await request('/logs/files/9').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.status).toBe(404)
    expect(err.code).toBe('not_found')
    expect(err.message).toBe('Log file 9 not found')
  })

  it('falls back gracefully for non-JSON errors', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('<html>bad gateway</html>', { status: 502 }))
    const err = await request('/x').catch((e) => e)
    expect(err.code).toBe('http_error')
    expect(err.message).toMatch(/502/)
  })

  it('reports network failures clearly', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    const err = await request('/x').catch((e) => e)
    expect(err.code).toBe('network_error')
  })

  it('sends JSON bodies for PATCH', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{}', { status: 200 }))
    await request('/anomalies/1', { method: 'PATCH', body: { status: 'resolved' } })
    const [, init] = fetch.mock.calls[0]
    expect(init.body).toBe('{"status":"resolved"}')
    expect(init.headers['Content-Type']).toBe('application/json')
  })
})

describe('filenameFromDisposition', () => {
  it('extracts the filename or falls back', () => {
    expect(filenameFromDisposition('attachment; filename="logsense_errors_all.csv"', 'x')).toBe('logsense_errors_all.csv')
    expect(filenameFromDisposition(null, 'fallback.pdf')).toBe('fallback.pdf')
  })
})
