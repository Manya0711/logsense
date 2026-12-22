import {
  ArrowLeft,
  CheckCircle2,
  ClipboardList,
  Eye,
  FileSearch,
  FlaskConical,
  Gauge,
  History,
  Lightbulb,
  ListChecks,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
} from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import {
  AnomalyStatusBadge,
  Button,
  Card,
  CardHeader,
  CategoryBadge,
  EmptyState,
  ErrorState,
  Select,
  SeverityBadge,
  Skeleton,
  Table,
  Td,
  Th,
} from '../components/ui'
import { useApi } from '../hooks/useApi'
import { formatDateTime, formatNumber, formatScore, titleCase } from '../utils/format'

const CONTEXT_WINDOWS = [2, 5, 15, 30, 60].map((m) => ({ value: String(m), label: `±${m} min` }))

function Fact({ label, children }) {
  return (
    <div>
      <dt className="text-xs text-faint">{label}</dt>
      <dd className="mt-0.5 text-sm text-ink">{children}</dd>
    </div>
  )
}

function StatusActions({ detail, onChange }) {
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState(null)
  const set = async (status) => {
    setBusy(status)
    setError(null)
    try {
      onChange(await api.anomalies.setStatus(detail.id, status))
    } catch (err) {
      setError(err)
    } finally {
      setBusy(null)
    }
  }
  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap gap-2">
        {detail.status !== 'acknowledged' && detail.status !== 'resolved' && (
          <Button size="sm" icon={Eye} loading={busy === 'acknowledged'} onClick={() => set('acknowledged')}>
            Acknowledge
          </Button>
        )}
        {detail.status !== 'resolved' ? (
          <Button size="sm" variant="primary" icon={CheckCircle2} loading={busy === 'resolved'} onClick={() => set('resolved')}>
            Mark resolved
          </Button>
        ) : (
          <Button size="sm" icon={RefreshCw} loading={busy === 'open'} onClick={() => set('open')}>
            Reopen
          </Button>
        )}
      </div>
      {error && <ErrorState error={error} compact />}
    </div>
  )
}

function ReasonsCard({ detail }) {
  return (
    <Card>
      <CardHeader title="Why it was flagged" subtitle="Features where this event sits in the extreme tail of normal traffic" icon={Gauge} />
      <div className="p-5">
        <div className="mb-4 grid grid-cols-3 gap-4 rounded-lg border border-line bg-raised/40 p-3">
          <Fact label="Anomaly score">
            <span className="tabular font-semibold">{formatScore(detail.anomaly_score)}</span>
          </Fact>
          <Fact label="Threshold">
            <span className="tabular">{formatScore(detail.threshold)}</span>
          </Fact>
          <Fact label="Rank in file">
            <span className="tabular">top {Math.max(0.01, 100 - detail.score_percentile).toFixed(2)}%</span>
          </Fact>
        </div>
        {detail.detection_reasons.length === 0 ? (
          <p className="text-sm text-muted">No single feature stood out; the score comes from the overall combination of features.</p>
        ) : (
          <ul className="space-y-2.5">
            {detail.detection_reasons.map((r) => (
              <li key={r.feature} className="flex gap-3 text-sm">
                <span className="mt-2 size-1.5 shrink-0 rounded-full bg-danger" aria-hidden />
                <div>
                  <p className="text-ink">{r.description}</p>
                  <p className="text-[11px] text-faint">feature: {r.feature}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-4 text-xs text-faint">
          The score is uncalibrated: it ranks how isolated the event is, it is not the probability of an incident.
        </p>
      </div>
    </Card>
  )
}

function Section({ icon: Icon, title, tone = 'text-muted', badge, children }) {
  return (
    <div>
      <h3 className={`mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide ${tone}`}>
        <Icon size={14} aria-hidden />
        {title}
        {badge && <span className="rounded bg-raised px-1.5 py-0.5 text-[10px] font-medium normal-case tracking-normal text-muted">{badge}</span>}
      </h3>
      {children}
    </div>
  )
}

function ExplanationCard({ anomalyId, initial }) {
  const [state, setState] = useState({ data: initial, loading: false, error: null })
  const generate = async (forceRefresh) => {
    setState((s) => ({ ...s, loading: true, error: null }))
    try {
      setState({ data: await api.anomalies.explain(anomalyId, forceRefresh), loading: false, error: null })
    } catch (error) {
      setState((s) => ({ ...s, loading: false, error }))
    }
  }
  const out = state.data
  const e = out?.explanation
  const sourceLabel = out ? (out.source === 'llm' ? `AI · ${out.model ?? 'LLM'}` : `Rule-based · ${out.model ?? 'rules'}`) : null

  return (
    <Card>
      <CardHeader
        title="Explanation"
        subtitle={out ? `${sourceLabel} · generated ${formatDateTime(out.generated_at, { seconds: false })} UTC` : 'Plain-language summary of what was observed and what might explain it'}
        icon={Sparkles}
        actions={
          out ? (
            <Button size="sm" variant="ghost" icon={RefreshCw} loading={state.loading} onClick={() => generate(true)}>
              Regenerate
            </Button>
          ) : null
        }
      />
      {state.error && <ErrorState error={state.error} onRetry={() => generate(false)} />}
      {out?.notice && (
        <div role="status" className="mx-5 mt-5 flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/5 p-3 text-sm text-amber-100">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden />
          <p>{out.notice}</p>
        </div>
      )}
      {!out ? (
        <EmptyState
          icon={Sparkles}
          title="No explanation yet"
          description="Generate a summary that separates observed facts from possible causes. Suggested steps are read-only checks and are never run automatically."
          action={
            <Button variant="primary" icon={Sparkles} loading={state.loading} onClick={() => generate(false)}>
              Generate explanation
            </Button>
          }
        />
      ) : (
        <div className={`space-y-6 p-5 ${state.loading ? 'opacity-60' : ''}`}>
          <Section icon={FileSearch} title="Observed facts" tone="text-green-300" badge="from the logs">
            <ul className="space-y-1.5 rounded-lg border border-success/20 bg-success/5 p-3 text-sm text-ink">
              {e.observed_facts.map((fact) => (
                <li key={fact} className="flex gap-2">
                  <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-success" aria-hidden />
                  {fact}
                </li>
              ))}
            </ul>
          </Section>

          <div className="grid gap-6 md:grid-cols-2">
            <Section icon={ClipboardList} title="What happened">
              <p className="text-sm leading-relaxed text-ink">{e.what_happened}</p>
            </Section>
            <Section icon={TriangleAlert} title="Why it is unusual">
              <p className="text-sm leading-relaxed text-ink">{e.why_unusual}</p>
            </Section>
          </div>

          <Section icon={Lightbulb} title="Possible causes" tone="text-amber-300" badge="hypotheses, not confirmed">
            <ul className="space-y-2">
              {e.possible_causes.map((c) => (
                <li key={c.cause} className="rounded-lg border border-warning/20 bg-warning/5 p-3 text-sm">
                  <p className="font-medium text-ink">{c.cause}</p>
                  <p className="mt-0.5 text-xs text-muted">{c.rationale}</p>
                </li>
              ))}
            </ul>
          </Section>

          <Section icon={ShieldAlert} title="Potential impact" badge="assessment">
            <p className="text-sm leading-relaxed text-ink">{e.potential_impact}</p>
          </Section>

          <Section icon={ListChecks} title="Suggested troubleshooting steps" badge="never executed automatically">
            <ol className="list-decimal space-y-1.5 pl-5 text-sm text-ink marker:text-faint">
              {e.troubleshooting_steps.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ol>
          </Section>

          {e.limitations && (
            <Section icon={FlaskConical} title="Limitations">
              <p className="text-xs leading-relaxed text-muted">{e.limitations}</p>
            </Section>
          )}
        </div>
      )}
    </Card>
  )
}

function RelatedCard({ detail, windowMinutes, onWindowChange }) {
  const r = detail.related
  return (
    <Card>
      <CardHeader
        title="Surrounding activity"
        subtitle={`Same service within ±${r.window_minutes} min · ${formatNumber(r.same_service_error_count)} errors · ${formatNumber(r.same_template_count)} events with the same pattern`}
        icon={History}
        actions={<Select value={String(windowMinutes)} onChange={(v) => onWindowChange(Number(v))} options={CONTEXT_WINDOWS} />}
      />
      {r.same_service_events.length === 0 ? (
        <EmptyState title="No other events from this service in the window" />
      ) : (
        <div className="max-h-96 overflow-y-auto">
          <Table>
            <thead className="sticky top-0 bg-card">
              <tr>
                <Th>Time (UTC)</Th>
                <Th>Level</Th>
                <Th>Message</Th>
                <Th className="text-right">Score</Th>
              </tr>
            </thead>
            <tbody>
              {r.same_service_events.map((ev) => {
                const self = ev.id === detail.entry.id
                return (
                  <tr key={ev.id} className={self ? 'bg-primary/10' : ev.is_anomaly ? 'bg-danger/[0.06]' : ''}>
                    <Td className="tabular whitespace-nowrap text-xs text-muted">
                      {formatDateTime(ev.timestamp)}
                      {self && <span className="ml-2 rounded bg-primary/20 px-1 text-[10px] font-semibold text-blue-200">THIS</span>}
                    </Td>
                    <Td>
                      <SeverityBadge level={ev.level} />
                    </Td>
                    <Td className="w-full min-w-56 max-w-0">
                      <p className="truncate font-mono text-xs text-ink" title={ev.message}>
                        {ev.message}
                      </p>
                    </Td>
                    <Td className={`tabular text-right text-xs ${ev.is_anomaly ? 'font-semibold text-red-300' : 'text-faint'}`}>
                      {formatScore(ev.anomaly_score)}
                      {ev.is_anomaly && <span className="sr-only"> (flagged)</span>}
                    </Td>
                  </tr>
                )
              })}
            </tbody>
          </Table>
        </div>
      )}
    </Card>
  )
}

export default function AnomalyDetailsPage() {
  const { anomalyId } = useParams()
  const [windowMinutes, setWindowMinutes] = useState(5)
  const detail = useApi((signal) => api.anomalies.get(anomalyId, { context_minutes: windowMinutes }, signal), [anomalyId, windowMinutes])
  const d = detail.data

  const back = (
    <Link to="/anomalies" className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink">
      <ArrowLeft size={15} /> Back to anomalies
    </Link>
  )

  if (detail.error) {
    return (
      <>
        {back}
        <Card>
          {detail.error.status === 404 ? (
            <EmptyState title="Anomaly not found" description="It may have been removed together with its log file." />
          ) : (
            <ErrorState error={detail.error} onRetry={detail.reload} />
          )}
        </Card>
      </>
    )
  }
  if (!d) {
    return (
      <>
        {back}
        <div className="space-y-4">
          <Skeleton className="h-32 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </>
    )
  }

  const entry = d.entry
  return (
    <>
      {back}
      <Card className="mb-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-semibold text-ink">Anomaly #{d.id}</h1>
              <AnomalyStatusBadge status={d.status} />
              <SeverityBadge level={entry.level} />
              <CategoryBadge category={entry.error_category} />
            </div>
            <p className="mt-1 text-sm text-muted">
              {entry.service} · {formatDateTime(entry.timestamp)} UTC · {d.file_name}, line {entry.line_number}
            </p>
          </div>
          <StatusActions detail={d} onChange={(updated) => detail.setData(updated)} />
        </div>
        <div className="space-y-4 p-5">
          <div>
            <p className="mb-1 text-xs font-semibold text-muted">Original log line</p>
            <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg border border-line bg-sidebar p-3 font-mono text-[12px] text-ink">{d.raw_line}</pre>
          </div>
          <dl className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <Fact label="HTTP status">{entry.http_status ?? '—'}</Fact>
            <Fact label="Latency">{entry.latency_ms != null ? `${formatNumber(Math.round(entry.latency_ms))} ms` : '—'}</Fact>
            <Fact label="Triage status">{titleCase(d.status)}</Fact>
            <Fact label="Detected">{formatDateTime(d.created_at, { seconds: false })} UTC</Fact>
          </dl>
          <div>
            <p className="mb-1 text-xs font-semibold text-muted">Message pattern</p>
            <code className="break-all font-mono text-xs text-blue-200">{d.template}</code>
          </div>
          {d.potential_impact && (
            <div className="flex items-start gap-2 rounded-lg border border-warning/25 bg-warning/5 p-3 text-sm">
              <ShieldAlert size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden />
              <p className="text-ink">
                <span className="font-medium">Potential impact (assessment): </span>
                {d.potential_impact}
              </p>
            </div>
          )}
        </div>
      </Card>

      <div className="grid gap-6 xl:grid-cols-5">
        <div className="space-y-6 xl:col-span-2">
          <ReasonsCard detail={d} />
        </div>
        <div className="xl:col-span-3">
          <ExplanationCard key={d.id} anomalyId={d.id} initial={d.explanation ? { ...d.explanation, cached: true } : null} />
        </div>
      </div>

      <div className="mt-6">
        <RelatedCard detail={d} windowMinutes={windowMinutes} onWindowChange={setWindowMinutes} />
      </div>
    </>
  )
}
