import { ChevronLeft, ChevronRight } from 'lucide-react'
import { formatNumber } from '../../utils/format'
import { Button } from './Button'

export function Pagination({ page, pages, total, pageSize, onChange }) {
  if (!total) return null
  const first = (page - 1) * pageSize + 1
  const last = Math.min(total, page * pageSize)
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3 text-xs text-muted">
      <span className="tabular">
        {formatNumber(first)}–{formatNumber(last)} of {formatNumber(total)}
      </span>
      <div className="flex items-center gap-2">
        <Button size="sm" variant="ghost" icon={ChevronLeft} disabled={page <= 1} onClick={() => onChange(page - 1)} aria-label="Previous page">
          Prev
        </Button>
        <span className="tabular">
          Page {page} / {pages}
        </span>
        <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => onChange(page + 1)} aria-label="Next page">
          Next <ChevronRight size={14} aria-hidden />
        </Button>
      </div>
    </div>
  )
}
