import { formatScore } from '../../utils/format'

/**
 * Uncalibrated anomaly score (0-1 scale of Isolation Forest). The bar spans
 * 0.4-0.8 where practically all scores fall; it is a visual aid, not a probability.
 */
export function ScoreBar({ score, threshold }) {
  const pct = Math.max(0, Math.min(100, ((score - 0.4) / 0.4) * 100))
  const above = threshold !== undefined && score >= threshold
  return (
    <div className="flex items-center gap-2" title="Uncalibrated anomaly score (higher = more unusual); not a probability">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-raised">
        <div className={`h-full rounded-full ${above || threshold === undefined ? 'bg-danger' : 'bg-primary'}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular text-xs text-ink">{formatScore(score)}</span>
    </div>
  )
}
