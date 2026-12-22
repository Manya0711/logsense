import { AlertTriangle, Info, RotateCcw, ShieldCheck, Sparkles } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import {
  AnomalyStatusBadge,
  Button,
  Card,
  CategoryBadge,
  ChipToggleGroup,
  EmptyState,
  ErrorState,
  PageHeader,
  Pagination,
  ScoreBar,
  SearchInput,
  Select,
  SeverityBadge,
  Table,
  TableSkeleton,
  Td,
  Th,
} from '../components/ui'
import { useFileScope } from '../context/fileScopeContext'
import { useApi } from '../hooks/useApi'
import { useUrlFilters } from '../hooks/useUrlFilters'
import { ANOMALY_STATUSES, CATEGORIES, CATEGORY_LABELS, LEVELS } from '../utils/constants'
import { formatDateTime, formatNumber, titleCase } from '../utils/format'

const PAGE_SIZE = 25
const DEFAULTS = { search: '', level: [], category: [], service: '', status: '', sort: 'score_desc', page: 1 }
const SORTS = [
  { value: 'score_desc', label: 'Most unusual first' },
  { value: 'score_asc', label: 'Least unusual first' },
  { value: 'time_desc', label: 'Newest first' },
  { value: 'time_asc', label: 'Oldest first' },
]

function ScoreNote({ model }) {
  return (
    <div className="mb-6 flex items-start gap-3 rounded-xl border border-primary/25 bg-primary/5 px-4 py-3 text-sm text-muted">
      <Info size={17} className="mt-0.5 shrink-0 text-primary" aria-hidden />
      <p>
        Anomalies are ranked by an <strong className="text-ink">Isolation Forest anomaly score</strong>: higher means more
        unusual compared with normal traffic. Scores are <strong className="text-ink">not probabilities</strong> and are not
        calibrated; a high score is a reason to look, not proof of an incident.
        {model?.threshold != null && (
          <>
            {' '}The trained model ({model.model_version}) flags events scoring at or above{' '}
            <span className="tabular text-ink">{model.threshold.toFixed(3)}</span>. Files that look unlike its training data are scored by a
            model fitted to that file alone ({model.model_version}-file), which flags at most the 5% most unusual events.
          </>
        )}
      </p>
    </div>
  )
}

export default function AnomaliesPage() {
  const { fileId, dataVersion } = useFileScope()
  const navigate = useNavigate()
  const [f, update, reset] = useUrlFilters(DEFAULTS)
  const model = useApi((signal) => api.system.modelInfo(signal), [])
  const services = useApi((signal) => api.services(fileId, signal), [fileId, dataVersion])

  const params = {
    file_id: fileId,
    search: f.search,
    level: f.level,
    category: f.category,
    service: f.service || undefined,
    status: f.status || undefined,
    sort: f.sort,
    page: f.page,
    page_size: PAGE_SIZE,
  }
  const list = useApi((signal) => api.anomalies.list(params, signal), [JSON.stringify(params), dataVersion])
  const data = list.data
  const filtered = f.search || f.level.length || f.category.length || f.service || f.status

  return (
    <>
      <PageHeader
        title="Anomaly Detection"
        description={data ? `${formatNumber(data.total)} anomalies ${filtered ? 'match the filters' : 'detected in this scope'}` : 'Events the model scored as unusual.'}
      />
      <ScoreNote model={model.data} />

      <Card>
        <div className="space-y-3 border-b border-line px-5 py-4">
          <div className="flex flex-wrap items-center gap-3">
            <SearchInput value={f.search} onChange={(search) => update({ search })} placeholder="Search anomaly messages…" className="w-full sm:w-72" />
            <Select
              value={f.service}
              onChange={(service) => update({ service })}
              options={[{ value: '', label: 'All services' }, ...(services.data ?? []).map((s) => ({ value: s, label: s }))]}
            />
            <Select
              value={f.status}
              onChange={(status) => update({ status })}
              options={[{ value: '', label: 'Any status' }, ...ANOMALY_STATUSES.map((s) => ({ value: s, label: titleCase(s) }))]}
            />
            <Select value={f.sort} onChange={(sort) => update({ sort })} options={SORTS} />
            {filtered && (
              <Button size="sm" variant="ghost" icon={RotateCcw} onClick={reset}>
                Clear filters
              </Button>
            )}
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            <ChipToggleGroup label="Level" options={LEVELS.map((l) => ({ value: l, label: l }))} selected={f.level} onChange={(level) => update({ level })} />
            <ChipToggleGroup
              label="Category"
              options={CATEGORIES.map((c) => ({ value: c, label: CATEGORY_LABELS[c] }))}
              selected={f.category}
              onChange={(category) => update({ category })}
            />
          </div>
        </div>

        {list.error ? (
          <ErrorState error={list.error} onRetry={list.reload} />
        ) : list.loading && !data ? (
          <TableSkeleton rows={8} />
        ) : !data?.items.length ? (
          <EmptyState
            icon={filtered ? AlertTriangle : ShieldCheck}
            title={filtered ? 'No anomalies match these filters' : 'No anomalies detected'}
            description={filtered ? 'Broaden the filters to see more.' : 'Nothing in this scope scored above the detection threshold.'}
          />
        ) : (
          <div className={list.loading ? 'opacity-60 transition-opacity' : ''}>
            <Table>
              <thead>
                <tr>
                  <Th>Score</Th>
                  <Th>Time (UTC)</Th>
                  <Th>Level</Th>
                  <Th>Service</Th>
                  <Th>Message &amp; main reason</Th>
                  <Th className="hidden xl:table-cell">Category</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((a) => (
                  <tr
                    key={a.id}
                    className="cursor-pointer hover:bg-card-hover"
                    onClick={() => navigate(`/anomalies/${a.id}`)}
                  >
                    <Td>
                      <ScoreBar score={a.anomaly_score} />
                      {a.score_percentile != null && (
                        <p className="mt-1 text-[11px] text-faint">top {Math.max(0.01, 100 - a.score_percentile).toFixed(2)}% of file</p>
                      )}
                    </Td>
                    <Td className="tabular whitespace-nowrap text-xs text-muted">{formatDateTime(a.timestamp)}</Td>
                    <Td>
                      <SeverityBadge level={a.level} />
                    </Td>
                    <Td className="whitespace-nowrap text-xs text-muted">{a.service}</Td>
                    <Td className="w-full min-w-56 max-w-0">
                      <Link
                        to={`/anomalies/${a.id}`}
                        onClick={(e) => e.stopPropagation()}
                        className="block truncate font-mono text-xs text-ink hover:text-blue-200"
                        title={a.message}
                      >
                        {a.message}
                      </Link>
                      {a.top_reason && <p className="mt-1 line-clamp-1 text-xs text-muted">{a.top_reason}</p>}
                    </Td>
                    <Td className="hidden xl:table-cell">
                      <CategoryBadge category={a.error_category} />
                    </Td>
                    <Td>
                      <div className="flex items-center gap-1.5">
                        <AnomalyStatusBadge status={a.status} />
                        {a.has_explanation && <Sparkles size={13} className="text-primary" aria-label="Explanation available" />}
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onChange={(page) => update({ page }, { resetPage: false })} />
          </div>
        )}
      </Card>
    </>
  )
}
