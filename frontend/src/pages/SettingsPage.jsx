import { Bot, Brain, Database, FolderOpen, Server, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api/client'
import { FileTable } from '../components/logs/FileTable'
import { Card, CardHeader, ErrorState, PageHeader, Select, Skeleton, Table, Td, Th } from '../components/ui'
import { useApi } from '../hooks/useApi'
import { formatDateTime, formatNumber, titleCase } from '../utils/format'

function Row({ label, children }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-line/60 py-2.5 text-sm last:border-0">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right text-ink">{children}</dd>
    </div>
  )
}

function Dot({ ok }) {
  return <span className={`mr-1.5 inline-block size-2 rounded-full ${ok ? 'bg-success' : 'bg-danger'}`} aria-hidden />
}

const pct = (v) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`)
const num = (v) => (v == null ? '—' : Number(v).toFixed(3))

const METHODS = [
  ['baseline_model', 'Trained model'],
  ['per_file_model', 'Per-file model'],
  ['rule_error_level', 'Rule: level ≥ ERROR'],
]

function ConfusionMatrix({ cm }) {
  if (!cm) return null
  const cell = (label, value, tone) => (
    <div className={`rounded-lg border p-3 text-center ${tone}`}>
      <p className="tabular text-lg font-semibold text-ink">{formatNumber(value)}</p>
      <p className="text-[11px] text-muted">{label}</p>
    </div>
  )
  return (
    <div>
      <div className="mb-1 grid grid-cols-[auto_1fr_1fr] gap-2 text-[11px] text-faint">
        <span className="w-16" />
        <span className="text-center">Predicted normal</span>
        <span className="text-center">Predicted anomaly</span>
      </div>
      <div className="grid grid-cols-[auto_1fr_1fr] items-center gap-2">
        <span className="w-16 text-right text-[11px] text-faint">Actual normal</span>
        {cell('true negatives', cm.tn, 'border-line bg-raised/40')}
        {cell('false positives', cm.fp, 'border-warning/30 bg-warning/5')}
        <span className="w-16 text-right text-[11px] text-faint">Actual anomaly</span>
        {cell('false negatives', cm.fn, 'border-danger/30 bg-danger/5')}
        {cell('true positives', cm.tp, 'border-success/30 bg-success/5')}
      </div>
    </div>
  )
}

function ModelCard() {
  const info = useApi((signal) => api.system.modelInfo(signal), [])
  const [split, setSplit] = useState('test')
  const m = info.data?.metrics
  const results = split === 'holdout' ? m?.holdout?.test : m?.test
  const main = results?.baseline_model

  return (
    <Card>
      <CardHeader
        title="Detection model"
        subtitle="Isolation Forest over message-pattern and context features"
        icon={Brain}
        actions={
          m?.holdout && (
            <Select
              value={split}
              onChange={setSplit}
              options={[
                { value: 'test', label: 'Test split (seed 42)' },
                { value: 'holdout', label: `Held-out dataset (seed ${m.holdout.seed})` },
              ]}
            />
          )
        }
      />
      {info.error ? (
        <ErrorState error={info.error} onRetry={info.reload} />
      ) : !info.data ? (
        <div className="p-5">
          <Skeleton className="h-40 w-full" />
        </div>
      ) : (
        <div className="grid gap-6 p-5 lg:grid-cols-2">
          <dl>
            <Row label="Version">{info.data.model_version}</Row>
            <Row label="Status">
              <Dot ok={info.data.trained} />
              {info.data.trained ? 'Trained model loaded' : 'No trained model (nothing will be flagged)'}
            </Row>
            <Row label="Scoring mode">{titleCase(info.data.scoring_mode)}</Row>
            <Row label="Decision threshold">{num(info.data.threshold)}</Row>
            <Row label="Trained">{formatDateTime(info.data.trained_at, { seconds: false })}</Row>
            <Row label="Training rows">{formatNumber(info.data.training_rows)}</Row>
            {m?.threshold_selection && <Row label="Threshold chosen by">{m.threshold_selection}</Row>}
          </dl>
          {main ? (
            <div>
              <p className="mb-3 text-xs text-muted">
                {split === 'holdout'
                  ? `Unseen synthetic dataset (${formatNumber(m.holdout.dataset?.events)} events, ${formatNumber(m.holdout.dataset?.anomalies)} labelled anomalies).`
                  : `Chronological test split (${formatNumber(m.dataset?.test?.events)} events, ${formatNumber(m.dataset?.test?.anomalies)} labelled anomalies).`}
              </p>
              <ConfusionMatrix cm={main.confusion_matrix} />
            </div>
          ) : (
            <p className="text-sm text-muted">No evaluation metrics are stored with this model.</p>
          )}
          {results && (
            <div className="lg:col-span-2">
              <Table>
                <thead>
                  <tr>
                    <Th>Method</Th>
                    <Th className="text-right">Precision</Th>
                    <Th className="text-right">Recall</Th>
                    <Th className="text-right">F1</Th>
                    <Th className="text-right">False-positive rate</Th>
                    <Th className="text-right">ROC-AUC</Th>
                    <Th className="text-right">PR-AUC</Th>
                  </tr>
                </thead>
                <tbody>
                  {METHODS.filter(([key]) => results[key]).map(([key, label]) => {
                    const r = results[key]
                    return (
                      <tr key={key} className={key === 'baseline_model' ? 'bg-primary/5' : ''}>
                        <Td className="text-sm text-ink">{label}</Td>
                        <Td className="tabular text-right">{pct(r.precision)}</Td>
                        <Td className="tabular text-right">{pct(r.recall)}</Td>
                        <Td className="tabular text-right font-semibold">{num(r.f1)}</Td>
                        <Td className="tabular text-right">{pct(r.false_positive_rate)}</Td>
                        <Td className="tabular text-right">{num(r.roc_auc)}</Td>
                        <Td className="tabular text-right">{num(r.pr_auc)}</Td>
                      </tr>
                    )
                  })}
                </tbody>
              </Table>
              <p className="mt-3 text-xs text-faint">
                Measured on synthetic, labelled logs; real-world performance depends on how closely your logs resemble the training data.
                {' '}Scores are uncalibrated and are not probabilities.
              </p>
            </div>
          )}
        </div>
      )}
    </Card>
  )
}

export default function SettingsPage() {
  const health = useApi((signal) => api.system.health(signal), [])
  const settings = useApi((signal) => api.system.settings(signal), [])
  const s = settings.data
  const h = health.data

  return (
    <>
      <PageHeader title="Settings" description="System status, detection model and data management. Configuration is read from server environment variables." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="System" icon={Server} />
          {health.error || settings.error ? (
            <ErrorState error={health.error ?? settings.error} onRetry={() => { health.reload(); settings.reload() }} />
          ) : (
            <dl className="px-5 py-2">
              <Row label="API">
                <Dot ok={h?.status === 'ok'} />
                {h ? `${h.status} · v${h.version}` : '…'}
              </Row>
              <Row label="Database">
                <Database size={13} className="mr-1.5 inline text-faint" aria-hidden />
                {h?.database ?? '…'}
              </Row>
              <Row label="Environment">{s?.environment ?? '…'}</Row>
              <Row label="Upload limit">{s ? `${s.max_upload_mb} MB` : '…'}</Row>
              <Row label="Accepted files">{s?.allowed_extensions.join(', ') ?? '…'}</Row>
            </dl>
          )}
        </Card>
        <Card>
          <CardHeader title="AI explanations" icon={Bot} />
          <dl className="px-5 py-2">
            <Row label="Provider">{s ? (s.llm_provider === 'none' ? 'None (rule-based only)' : titleCase(s.llm_provider)) : '…'}</Row>
            <Row label="API key">
              {s ? (
                <>
                  <Dot ok={s.llm_configured} />
                  {s.llm_configured ? 'Configured' : 'Not configured'}
                </>
              ) : (
                '…'
              )}
            </Row>
            <Row label="Model">{s?.llm_model ?? '—'}</Row>
          </dl>
          <div className="mx-5 mb-5 flex items-start gap-2 rounded-lg border border-line bg-raised/40 p-3 text-xs text-muted">
            <ShieldCheck size={15} className="mt-0.5 shrink-0 text-success" aria-hidden />
            <p>
              Keys are set on the server via environment variables and are never sent to the browser. Without one, explanations use the
              built-in rule-based engine. When enabled, only the evidence for the anomaly you explain is sent, after emails, IPs, user
              names, tokens and passwords are masked. Observed facts always come from your data, AI output that cites numbers not in
              the evidence is rejected, and suggested steps are never executed automatically.
            </p>
          </div>
        </Card>
      </div>

      <div className="mt-6">
        <ModelCard />
      </div>

      <Card className="mt-6">
        <CardHeader title="Data management" subtitle="Deleting a file removes its entries, anomalies and error patterns permanently." icon={FolderOpen} />
        <FileTable />
      </Card>
    </>
  )
}
