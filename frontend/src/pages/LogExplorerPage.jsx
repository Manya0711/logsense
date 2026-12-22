import { ChevronDown, ChevronRight, FolderOpen, ScrollText, Upload } from 'lucide-react'
import { Fragment, useState } from 'react'
import { api } from '../api/client'
import { FileTable } from '../components/logs/FileTable'
import { UploadDropzone } from '../components/logs/UploadDropzone'
import {
  Card,
  CardHeader,
  ChipToggleGroup,
  EmptyState,
  ErrorState,
  PageHeader,
  Pagination,
  ScoreBar,
  SearchInput,
  Select,
  SeverityBadge,
  Switch,
  Table,
  TableSkeleton,
  Td,
  Th,
} from '../components/ui'
import { useFileScope } from '../context/fileScopeContext'
import { useApi } from '../hooks/useApi'
import { useUrlFilters } from '../hooks/useUrlFilters'
import { LEVELS } from '../utils/constants'
import { formatDateTime } from '../utils/format'

const PAGE_SIZE = 50
const DEFAULTS = { search: '', level: [], service: '', anomalies: false, sort: 'time_asc', page: 1 }
const SORTS = [
  { value: 'time_asc', label: 'Oldest first' },
  { value: 'time_desc', label: 'Newest first' },
  { value: 'score_desc', label: 'Highest anomaly score' },
  { value: 'line_asc', label: 'File order' },
]

function EntryDetail({ entry }) {
  const detail = useApi((signal) => api.entries.get(entry.id, signal), [entry.id])
  const d = detail.data
  return (
    <div className="space-y-3 bg-bg/60 px-6 py-4 text-xs">
      {detail.error && <ErrorState error={detail.error} compact />}
      <div>
        <p className="mb-1 font-semibold text-muted">Original log line</p>
        <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg border border-line bg-sidebar p-3 font-mono text-[12px] text-ink">
          {d?.raw_line ?? '…'}
        </pre>
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 md:grid-cols-4">
        <div>
          <dt className="text-faint">Line</dt>
          <dd className="tabular text-ink">{entry.line_number}</dd>
        </div>
        <div>
          <dt className="text-faint">HTTP status</dt>
          <dd className="text-ink">{entry.http_status ?? '—'}</dd>
        </div>
        <div>
          <dt className="text-faint">Latency</dt>
          <dd className="text-ink">{entry.latency_ms != null ? `${Math.round(entry.latency_ms)} ms` : '—'}</dd>
        </div>
        <div>
          <dt className="text-faint">Timestamp</dt>
          <dd className="text-ink">{entry.timestamp_inferred ? 'inferred from previous line' : 'from log line'}</dd>
        </div>
      </dl>
      {d?.template && (
        <div>
          <p className="mb-1 font-semibold text-muted">Message pattern (template)</p>
          <code className="font-mono text-[12px] text-blue-200">{d.template}</code>
        </div>
      )}
    </div>
  )
}

function EntriesCard() {
  const { fileId, dataVersion } = useFileScope()
  const [f, update] = useUrlFilters(DEFAULTS)
  const [expanded, setExpanded] = useState(null)
  const services = useApi((signal) => api.services(fileId, signal), [fileId, dataVersion])
  const params = {
    file_id: fileId,
    search: f.search,
    level: f.level,
    service: f.service || undefined,
    is_anomaly: f.anomalies ? true : undefined,
    sort: f.sort,
    page: f.page,
    page_size: PAGE_SIZE,
  }
  const entries = useApi((signal) => api.entries.list(params, signal), [JSON.stringify(params), dataVersion])
  const data = entries.data

  return (
    <Card>
      <CardHeader title="Log entries" subtitle="Parsed, normalised and scored entries. Click a row for the original line." icon={ScrollText} />
      <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
        <SearchInput value={f.search} onChange={(search) => update({ search })} placeholder="Search messages…" className="w-full sm:w-64" />
        <Select
          value={f.service}
          onChange={(service) => update({ service })}
          options={[{ value: '', label: 'All services' }, ...(services.data ?? []).map((s) => ({ value: s, label: s }))]}
        />
        <Select value={f.sort} onChange={(sort) => update({ sort })} options={SORTS} />
        <Switch label="Anomalies only" checked={f.anomalies} onChange={(anomalies) => update({ anomalies })} />
        <ChipToggleGroup label="Level" options={LEVELS.map((l) => ({ value: l, label: l }))} selected={f.level} onChange={(level) => update({ level })} />
      </div>

      {entries.error ? (
        <ErrorState error={entries.error} onRetry={entries.reload} />
      ) : entries.loading && !data ? (
        <TableSkeleton />
      ) : !data?.items.length ? (
        <EmptyState icon={FolderOpen} title="No entries match" description="Try removing filters, or upload a file above." />
      ) : (
        <div className={entries.loading ? 'opacity-60 transition-opacity' : ''}>
          <Table>
            <thead>
              <tr>
                <Th className="w-8" />
                <Th>Time (UTC)</Th>
                <Th>Level</Th>
                <Th>Service</Th>
                <Th>Message</Th>
                <Th>Score</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((e) => {
                const open = expanded === e.id
                return (
                  <Fragment key={e.id}>
                    <tr
                      className={`cursor-pointer hover:bg-card-hover ${e.is_anomaly ? 'bg-danger/[0.06]' : ''}`}
                      onClick={() => setExpanded(open ? null : e.id)}
                      aria-expanded={open}
                    >
                      <Td className="text-faint">{open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</Td>
                      <Td className="tabular whitespace-nowrap text-xs text-muted">{formatDateTime(e.timestamp)}</Td>
                      <Td>
                        <SeverityBadge level={e.level} />
                      </Td>
                      <Td className="whitespace-nowrap text-xs text-muted">{e.service}</Td>
                      <Td className="w-full min-w-56 max-w-0">
                        <p className="truncate font-mono text-xs text-ink" title={e.message}>
                          {e.message}
                        </p>
                      </Td>
                      <Td>{e.is_anomaly ? <ScoreBar score={e.anomaly_score} /> : <span className="tabular text-xs text-faint">{e.anomaly_score.toFixed(3)}</span>}</Td>
                    </tr>
                    {open && (
                      <tr>
                        <td colSpan={6} className="border-b border-line p-0">
                          <EntryDetail entry={e} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </Table>
          <Pagination page={data.page} pages={data.pages} total={data.total} pageSize={data.page_size} onChange={(page) => update({ page }, { resetPage: false })} />
        </div>
      )}
    </Card>
  )
}

export default function LogExplorerPage() {
  return (
    <>
      <PageHeader title="Log Explorer" description="Upload log files, track processing, and search individual entries." />
      <div className="grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-2">
          <CardHeader title="Upload logs" subtitle="Files are parsed, cleaned and scored in the background." icon={Upload} />
          <div className="p-5">
            <UploadDropzone />
          </div>
        </Card>
        <Card className="xl:col-span-3">
          <CardHeader title="Uploaded files" subtitle="Processing status updates automatically." icon={FolderOpen} />
          <FileTable />
        </Card>
      </div>
      <div className="mt-6">
        <EntriesCard />
      </div>
    </>
  )
}
