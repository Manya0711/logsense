import { AlertOctagon, AlertTriangle, Bug, CheckCircle2, CircleDot, Info, Loader2, XCircle, Eye, HelpCircle } from 'lucide-react'
import { CATEGORY_LABELS } from '../../utils/constants'

const base = 'inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap ring-1 ring-inset'

const LEVEL_STYLE = {
  DEBUG: ['bg-slate-500/10 text-slate-300 ring-slate-500/30', Bug],
  INFO: ['bg-primary/10 text-blue-300 ring-primary/30', Info],
  WARNING: ['bg-warning/10 text-amber-300 ring-warning/30', AlertTriangle],
  ERROR: ['bg-danger/10 text-red-300 ring-danger/30', XCircle],
  CRITICAL: ['bg-critical/15 text-violet-200 ring-critical/40', AlertOctagon],
  UNKNOWN: ['bg-slate-500/10 text-slate-400 ring-slate-500/30', HelpCircle],
}

/** Severity always shows icon + text, never colour alone. */
export function SeverityBadge({ level }) {
  const [cls, Icon] = LEVEL_STYLE[level] ?? LEVEL_STYLE.UNKNOWN
  return (
    <span className={`${base} ${cls}`}>
      <Icon size={11} aria-hidden />
      {level}
    </span>
  )
}

const FILE_STATUS = {
  pending: ['bg-slate-500/10 text-slate-300 ring-slate-500/30', CircleDot, 'Pending'],
  processing: ['bg-primary/10 text-blue-300 ring-primary/30', Loader2, 'Processing'],
  completed: ['bg-success/10 text-green-300 ring-success/30', CheckCircle2, 'Completed'],
  failed: ['bg-danger/10 text-red-300 ring-danger/30', XCircle, 'Failed'],
}

export function FileStatusPill({ status }) {
  const [cls, Icon, label] = FILE_STATUS[status] ?? FILE_STATUS.pending
  return (
    <span className={`${base} ${cls}`}>
      <Icon size={11} className={status === 'processing' ? 'animate-spin' : ''} aria-hidden />
      {label}
    </span>
  )
}

const ANOMALY_STATUS = {
  open: ['bg-danger/10 text-red-300 ring-danger/30', CircleDot, 'Open'],
  acknowledged: ['bg-warning/10 text-amber-300 ring-warning/30', Eye, 'Acknowledged'],
  resolved: ['bg-success/10 text-green-300 ring-success/30', CheckCircle2, 'Resolved'],
}

export function AnomalyStatusBadge({ status }) {
  const [cls, Icon, label] = ANOMALY_STATUS[status] ?? ANOMALY_STATUS.open
  return (
    <span className={`${base} ${cls}`}>
      <Icon size={11} aria-hidden />
      {label}
    </span>
  )
}

export function CategoryBadge({ category }) {
  if (!category) return <span className="text-xs text-faint">—</span>
  return (
    <span className={`${base} bg-raised text-muted ring-line-strong`}>{CATEGORY_LABELS[category] ?? category}</span>
  )
}

export function Tag({ children }) {
  return <span className={`${base} bg-raised font-medium text-muted ring-line`}>{children}</span>
}
