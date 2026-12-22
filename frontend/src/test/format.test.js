import { describe, expect, it } from 'vitest'
import { formatBucket, formatBytes, formatDateTime, formatNumber, formatPercent, titleCase } from '../utils/format'

describe('format utils', () => {
  it('formats numbers and handles missing values', () => {
    expect(formatNumber(14347)).toBe('14,347')
    expect(formatNumber(null)).toBe('—')
    expect(formatPercent(4.5032, 2)).toBe('4.50%')
  })

  it('formats byte sizes', () => {
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(1536)).toBe('1.5 KB')
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB')
  })

  it('shows timestamps in UTC', () => {
    expect(formatDateTime('2024-05-06T13:04:05.123+02:00')).toBe('2024-05-06 11:04:05')
    expect(formatDateTime('2024-05-06T11:04:05Z', { seconds: false })).toBe('2024-05-06 11:04')
    expect(formatDateTime(null)).toBe('—')
    expect(formatDateTime('not a date')).toBe('—')
  })

  it('labels chart buckets by granularity', () => {
    expect(formatBucket('2024-05-06T11:00:00Z', 'hour')).toBe('05-06 11h')
    expect(formatBucket('2024-05-06T00:00:00Z', 'day')).toBe('05-06')
    expect(formatBucket('2024-05-06T11:15:00Z', 'minute')).toBe('11:15')
  })

  it('title-cases enum values', () => {
    expect(titleCase('acknowledged')).toBe('Acknowledged')
    expect(titleCase('per_file')).toBe('Per File')
  })
})

describe('fillTimeBuckets', () => {
  it('inserts zero rows for empty periods', async () => {
    const { fillTimeBuckets } = await import('../utils/format')
    const rows = [
      { bucket: '2024-05-01T00:00:00Z', total: 5, anomalies: 1, errors: 0 },
      { bucket: '2024-05-04T00:00:00Z', total: 7, anomalies: 0, errors: 2 },
    ]
    const filled = fillTimeBuckets(rows, 'day')
    expect(filled).toHaveLength(4)
    expect(filled[1]).toMatchObject({ total: 0, anomalies: 0, errors: 0 })
    expect(filled[3].total).toBe(7)
  })
})
