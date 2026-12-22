import { AlertCircle, Inbox, RefreshCw } from 'lucide-react'
import { Button } from './Button'

export function EmptyState({ icon: Icon = Inbox, title, description, action }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <span className="rounded-full bg-raised p-3 text-muted">
        <Icon size={22} aria-hidden />
      </span>
      <h3 className="mt-4 text-sm font-semibold text-ink">{title}</h3>
      {description && <p className="mt-1 max-w-md text-sm text-muted">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, onRetry, compact = false }) {
  return (
    <div role="alert" className={`flex items-start gap-3 rounded-lg border border-danger/30 bg-danger/10 text-sm ${compact ? 'p-3' : 'm-5 p-4'}`}>
      <AlertCircle size={18} className="mt-0.5 shrink-0 text-danger" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-red-200">{error?.message ?? 'Something went wrong.'}</p>
        {error?.code && <p className="mt-0.5 text-xs text-red-300/70">Code: {error.code}</p>}
      </div>
      {onRetry && (
        <Button size="sm" variant="ghost" icon={RefreshCw} onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  )
}

export function Skeleton({ className = 'h-4 w-full', ...rest }) {
  return <div className={`animate-pulse rounded bg-raised ${className}`} {...rest} />
}

export function TableSkeleton({ rows = 6 }) {
  return (
    <div className="space-y-3 p-5">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-5 w-full" />
      ))}
    </div>
  )
}
