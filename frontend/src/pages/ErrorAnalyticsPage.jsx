import { Bug, Layers, ListTree } from 'lucide-react'
import { api } from '../api/client'
import { ChartCard } from '../components/charts/ChartCard'
import { CategoryChart } from '../components/charts/charts'
import {
  Card,
  CardHeader,
  CategoryBadge,
  EmptyState,
  ErrorState,
  PageHeader,
  Pagination,
  SearchInput,
  Select,
  StatCard,
  Table,
  TableSkeleton,
  Tag,
  Td,
  Th,
} from '../components/ui'
import { useFileScope } from '../context/fileScopeContext'
import { useApi } from '../hooks/useApi'
import { useUrlFilters } from '../hooks/useUrlFilters'
import { CATEGORIES, CATEGORY_LABELS } from '../utils/constants'
import { formatDateTime, formatNumber } from '../utils/format'

const PAGE_SIZE = 25
const DEFAULTS = { search: '', category: '', sort: 'count_desc', page: 1 }
const SORTS = [
  { value: 'count_desc', label: 'Most frequent' },
  { value: 'last_seen_desc', label: 'Most recent' },
  { value: 'first_seen_asc', label: 'First seen' },
]

export default function ErrorAnalyticsPage() {
  const { fileId, dataVersion } = useFileScope()
  const [f, update] = useUrlFilters(DEFAULTS)
  const categories = useApi((signal) => api.errors.categories({ file_id: fileId }, signal), [fileId, dataVersion])
  const params = { file_id: fileId, category: f.category || undefined, search: f.search, sort: f.sort, page: f.page, page_size: PAGE_SIZE }
  const patterns = useApi((signal) => api.errors.patterns(params, signal), [JSON.stringify(params), dataVersion])

  const cats = [...(categories.data ?? [])].sort((a, b) => b.occurrences - a.occurrences)
  const totalOccurrences = cats.reduce((s, c) => s + c.occurrences, 0)
  const totalPatterns = cats.reduce((s, c) => s + c.patterns, 0)
  const loadingCats = categories.loading && !categories.data
  const data = patterns.data

  return (
    <>
      <PageHeader title="Error Analytics" description="Recurring errors grouped into patterns by masking variable parts (IDs, numbers, IPs) of each message." />
      {categories.error && <ErrorState error={categories.error} onRetry={categories.reload} />}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-1">
          <StatCard label="Error occurrences" value={formatNumber(totalOccurrences)} icon={Bug} tone="danger" loading={loadingCats} hint="ERROR/CRITICAL events and known failure patterns" />
          <StatCard label="Distinct patterns" value={formatNumber(totalPatterns)} icon={ListTree} tone="primary" loading={loadingCats} />
          <StatCard
            label="Top category"
            value={cats[0] ? CATEGORY_LABELS[cats[0].category] ?? cats[0].category : '—'}
            icon={Layers}
            tone="warning"
            loading={loadingCats}
            hint={cats[0] && `${((cats[0].occurrences / Math.max(totalOccurrences, 1)) * 100).toFixed(1)}% of occurrences`}
          />
        </div>
        <div className="lg:col-span-2">
          <ChartCard
            title="Errors by category"
            subtitle="Occurrences per category (rule-based classification)"
            icon={Layers}
            height={250}
            loading={loadingCats}
            empty={!loadingCats && cats.length === 0}
            emptyText="No errors found in this scope."
            table={{
              columns: [
                { key: 'category', label: 'Category', format: (v) => CATEGORY_LABELS[v] ?? v },
                { key: 'occurrences', label: 'Occurrences', align: 'right', format: formatNumber },
                { key: 'patterns', label: 'Patterns', align: 'right', format: formatNumber },
              ],
              rows: cats,
            }}
          >
            <CategoryChart data={cats} />
          </ChartCard>
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader title="Error patterns" subtitle="Each row is one message template; counts are within the selected scope." icon={ListTree} />
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-5 py-3">
          <SearchInput value={f.search} onChange={(search) => update({ search })} placeholder="Search patterns…" className="w-full sm:w-72" />
          <Select
            value={f.category}
            onChange={(category) => update({ category })}
            options={[{ value: '', label: 'All categories' }, ...CATEGORIES.map((c) => ({ value: c, label: CATEGORY_LABELS[c] }))]}
          />
          <Select value={f.sort} onChange={(sort) => update({ sort })} options={SORTS} />
        </div>
        {patterns.error ? (
          <ErrorState error={patterns.error} onRetry={patterns.reload} />
        ) : patterns.loading && !data ? (
          <TableSkeleton />
        ) : !data?.items.length ? (
          <EmptyState title="No error patterns match" />
        ) : (
          <div className={patterns.loading ? 'opacity-60' : ''}>
            <Table>
              <thead>
                <tr>
                  <Th>Category</Th>
                  <Th>Pattern &amp; example</Th>
                  <Th className="text-right">Count</Th>
                  <Th className="hidden lg:table-cell">Services</Th>
                  <Th className="hidden md:table-cell">First / last seen (UTC)</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((p) => (
                  <tr key={p.id}>
                    <Td>
                      <CategoryBadge category={p.category} />
                    </Td>
                    <Td className="w-full min-w-56 max-w-0">
                      <code className="block truncate font-mono text-xs text-blue-200" title={p.template}>
                        {p.template}
                      </code>
                      <p className="mt-1 truncate font-mono text-[11px] text-faint" title={p.sample_message}>
                        e.g. {p.sample_message}
                      </p>
                    </Td>
                    <Td className="tabular text-right font-semibold text-ink">{formatNumber(p.occurrence_count)}</Td>
                    <Td className="hidden lg:table-cell">
                      <div className="flex max-w-56 flex-wrap gap-1">
                        {p.services.slice(0, 3).map((s) => (
                          <Tag key={s}>{s}</Tag>
                        ))}
                        {p.services.length > 3 && <Tag>+{p.services.length - 3}</Tag>}
                      </div>
                    </Td>
                    <Td className="tabular hidden whitespace-nowrap text-xs text-muted md:table-cell">
                      {formatDateTime(p.first_seen, { seconds: false })}
                      <br />
                      {formatDateTime(p.last_seen, { seconds: false })}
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
