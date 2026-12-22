export const LEVELS = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL', 'UNKNOWN']

/** Chart colours for severity, validated on the card surface (#172033); always paired with text labels. */
export const LEVEL_COLORS = {
  DEBUG: '#64748b',
  INFO: '#3b82f6',
  WARNING: '#d28e05',
  ERROR: '#ef4444',
  CRITICAL: '#9887ef',
  UNKNOWN: '#475569',
}

export const CATEGORIES = ['DB_CONNECTION', 'AUTH_FAILURE', 'HTTP_5XX', 'TIMEOUT', 'MEMORY', 'OTHER']

export const CATEGORY_LABELS = {
  DB_CONNECTION: 'Database connection',
  AUTH_FAILURE: 'Authentication',
  HTTP_5XX: 'HTTP 5xx',
  TIMEOUT: 'Timeout',
  MEMORY: 'Memory',
  OTHER: 'Other errors',
}

export const ANOMALY_STATUSES = ['open', 'acknowledged', 'resolved']

export const CHART = {
  grid: '#24304a',
  axis: '#33415f',
  tick: '#94a3b8',
  primary: '#3b82f6',
  danger: '#ef4444',
  surface: '#172033',
}
