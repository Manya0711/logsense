import { Card } from './Card'

const TONES = {
  primary: 'bg-primary/10 text-primary',
  success: 'bg-success/10 text-success',
  warning: 'bg-warning/10 text-warning',
  danger: 'bg-danger/10 text-danger',
  critical: 'bg-critical/15 text-critical',
  neutral: 'bg-slate-500/10 text-muted',
}

export function StatCard({ label, value, hint, icon: Icon, tone = 'primary', loading = false }) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-muted">{label}</p>
        {Icon && (
          <span className={`rounded-lg p-1.5 ${TONES[tone]}`}>
            <Icon size={15} aria-hidden />
          </span>
        )}
      </div>
      {loading ? (
        <div className="mt-3 h-7 w-24 animate-pulse rounded bg-raised" />
      ) : (
        <p className="mt-2 text-2xl font-semibold tracking-tight text-ink">{value}</p>
      )}
      {hint && <p className="mt-1 text-xs text-faint">{hint}</p>}
    </Card>
  )
}
