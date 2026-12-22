import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  BarChart3,
  Bug,
  CheckCircle2,
  FileText,
  Layers,
  Percent,
  TrendingUp,
  Upload,
  XCircle,
} from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { ChartCard } from '../components/charts/ChartCard'
import { AnomalyTrendChart, ServiceAnomalyChart, SeverityChart, VolumeChart } from '../components/charts/charts'
import { Card, CardHeader, CategoryBadge, EmptyState, ErrorState, PageHeader, StatCard } from '../components/ui'
import { useFileScope } from '../context/fileScopeContext'
import { useApi } from '../hooks/useApi'
import { fillTimeBuckets, formatDateTime, formatNumber, formatPercent } from '../utils/format'

function TopErrors({ errors, loading }) {
  const max = Math.max(1, ...errors.map((e) => e.count))
  return (
    <Card>
      <CardHeader
        title="Most common errors"
        subtitle="Grouped by message pattern (variable parts masked)"
        icon={Bug}
        actions={
          <Link to="/errors" className="text-xs font-medium text-primary hover:underline">
            View all
          </Link>
        }
      />
      {loading ? (
        <div className="h-40 animate-pulse" />
      ) : errors.length === 0 ? (
        <EmptyState title="No errors found" description="No ERROR/CRITICAL events or known failure patterns in this scope." />
      ) : (
        <ul className="divide-y divide-line/60">
          {errors.map((e) => (
            <li key={`${e.category}-${e.template}`} className="px-5 py-3">
              <div className="flex items-center justify-between gap-3">
                <div className="flex min-w-0 items-center gap-2">
                  <CategoryBadge category={e.category} />
                  <code className="truncate font-mono text-xs text-ink" title={e.template}>
                    {e.template}
                  </code>
                </div>
                <span className="tabular shrink-0 text-sm font-semibold text-ink">{formatNumber(e.count)}</span>
              </div>
              <div className="mt-2 flex items-center gap-3">
                <div className="h-1 flex-1 overflow-hidden rounded-full bg-raised">
                  <div className="h-full rounded-full bg-primary" style={{ width: `${(e.count / max) * 100}%` }} />
                </div>
                <span className="shrink-0 text-[11px] text-faint">last {formatDateTime(e.last_seen, { seconds: false })}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

export default function OverviewPage() {
  const { fileId, dataVersion, completedFiles, filesLoading, currentFile } = useFileScope()
  const summary = useApi((signal) => api.dashboard({ file_id: fileId }, signal), [fileId, dataVersion])
  const d = summary.data
  const k = d?.kpis
  const loading = summary.loading && !d
  const series = useMemo(() => fillTimeBuckets(d?.volume_over_time ?? [], d?.bucket), [d])

  if (!filesLoading && completedFiles.length === 0) {
    return (
      <>
        <PageHeader title="Overview" description="System health across your processed log files." />
        <Card>
          <EmptyState
            icon={Upload}
            title="No processed logs yet"
            description="Upload a .log, .txt or .csv file to see volume, anomalies and recurring errors here. Every number on this page is computed from your data."
            action={
              <Link to="/logs" className="inline-flex h-9 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-medium text-white hover:bg-primary-strong">
                <Upload size={16} /> Upload logs
              </Link>
            }
          />
        </Card>
      </>
    )
  }

  const range = d?.time_range_start
    ? `${formatDateTime(d.time_range_start, { seconds: false })} → ${formatDateTime(d.time_range_end, { seconds: false })} UTC`
    : null
  const bucketLabel = d ? `per ${d.bucket}` : ''

  return (
    <>
      <PageHeader
        title="Overview"
        description={
          <>
            {currentFile ? `File #${currentFile.id} · ${currentFile.original_filename}` : 'All processed files'}
            {range && <span className="text-faint"> · {range}</span>}
          </>
        }
      />

      {summary.error && <ErrorState error={summary.error} onRetry={summary.reload} />}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <StatCard label="Total logs" value={formatNumber(k?.total_logs)} icon={FileText} loading={loading} hint={k && `${formatNumber(k.files_processed)} file(s)`} />
        <StatCard label="Normal events" value={formatNumber(k?.normal_events)} icon={CheckCircle2} tone="success" loading={loading} />
        <StatCard label="Anomalies" value={formatNumber(k?.anomalies)} icon={AlertTriangle} tone="danger" loading={loading} hint={currentFile ? (currentFile.model_version ? `model ${currentFile.model_version}` : 'no model') : `across ${formatNumber(k?.files_processed)} file(s)`} />
        <StatCard label="Errors" value={formatNumber(k?.error_count)} icon={XCircle} tone="warning" loading={loading} hint={k && `${formatNumber(k.warning_count)} warnings`} />
        <StatCard label="Critical events" value={formatNumber(k?.critical_count)} icon={AlertOctagon} tone="critical" loading={loading} />
        <StatCard label="Anomaly rate" value={formatPercent(k?.anomaly_percentage, 2)} icon={Percent} tone="neutral" loading={loading} hint="share of events flagged" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <ChartCard
          title="Log volume over time"
          subtitle={`Events ${bucketLabel} (UTC)`}
          icon={Activity}
          loading={loading}
          empty={!loading && !d?.volume_over_time?.length}
          table={{
            columns: [
              { key: 'bucket', label: 'Time (UTC)', format: (v) => formatDateTime(v, { seconds: false }) },
              { key: 'total', label: 'Events', align: 'right', format: formatNumber },
              { key: 'errors', label: 'Errors', align: 'right', format: formatNumber },
            ],
            rows: d?.volume_over_time ?? [],
          }}
        >
          <VolumeChart data={series} bucket={d?.bucket} />
        </ChartCard>
        <ChartCard
          title="Anomaly trend"
          subtitle={`Anomalies ${bucketLabel} (UTC)`}
          icon={TrendingUp}
          loading={loading}
          empty={!loading && !d?.volume_over_time?.length}
          table={{
            columns: [
              { key: 'bucket', label: 'Time (UTC)', format: (v) => formatDateTime(v, { seconds: false }) },
              { key: 'anomalies', label: 'Anomalies', align: 'right', format: formatNumber },
              { key: 'total', label: 'Events', align: 'right', format: formatNumber },
            ],
            rows: (d?.volume_over_time ?? []).filter((r) => r.anomalies > 0),
          }}
        >
          <AnomalyTrendChart data={series} bucket={d?.bucket} />
        </ChartCard>

        <ChartCard
          title="Severity distribution"
          subtitle="Events by normalised log level"
          icon={BarChart3}
          height={220}
          loading={loading}
          empty={!loading && !d?.severity_distribution?.length}
          table={{
            columns: [
              { key: 'level', label: 'Level' },
              { key: 'count', label: 'Events', align: 'right', format: formatNumber },
            ],
            rows: d?.severity_distribution ?? [],
          }}
        >
          <SeverityChart data={d?.severity_distribution ?? []} />
        </ChartCard>
        <ChartCard
          title="Anomalies by service"
          subtitle="Top services by anomaly count"
          icon={Layers}
          height={220}
          loading={loading}
          empty={!loading && !d?.service_distribution?.some((s) => s.anomalies > 0)}
          emptyText="No anomalies detected in this scope."
          table={{
            columns: [
              { key: 'service', label: 'Service' },
              { key: 'anomalies', label: 'Anomalies', align: 'right', format: formatNumber },
              { key: 'errors', label: 'Errors', align: 'right', format: formatNumber },
              { key: 'total', label: 'Events', align: 'right', format: formatNumber },
            ],
            rows: d?.service_distribution ?? [],
          }}
        >
          <ServiceAnomalyChart data={(d?.service_distribution ?? []).filter((s) => s.anomalies > 0)} />
        </ChartCard>
      </div>

      <div className="mt-6">
        <TopErrors errors={d?.top_errors ?? []} loading={loading} />
      </div>
    </>
  )
}
