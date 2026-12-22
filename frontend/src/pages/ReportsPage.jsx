import { AlertTriangle, Bug, CheckCircle2, Download, FileSpreadsheet, FileText, LayoutDashboard } from 'lucide-react'
import { useState } from 'react'
import { downloadReport } from '../api/client'
import { Button, Card, ErrorState, PageHeader } from '../components/ui'
import { useFileScope } from '../context/fileScopeContext'

const REPORTS = [
  {
    type: 'anomalies',
    title: 'Anomaly report',
    icon: AlertTriangle,
    description: 'Every flagged event with its score, threshold, detection reasons, triage status and potential impact.',
  },
  {
    type: 'errors',
    title: 'Error pattern report',
    icon: Bug,
    description: 'Recurring error templates by category with occurrence counts, affected services and first/last seen.',
  },
  {
    type: 'summary',
    title: 'Summary report',
    icon: LayoutDashboard,
    description: 'Headline KPIs, severity and service breakdowns, top errors and the model used for scoring.',
  },
]

function ReportCard({ report, fileId, disabled }) {
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState(null)
  const [done, setDone] = useState(null)
  const Icon = report.icon

  const download = async (format) => {
    setBusy(format)
    setError(null)
    setDone(null)
    try {
      setDone(await downloadReport({ type: report.type, format, file_id: fileId }))
    } catch (err) {
      setError(err)
    } finally {
      setBusy(null)
    }
  }

  return (
    <Card className="flex flex-col p-5">
      <span className="w-fit rounded-lg bg-primary/10 p-2 text-primary">
        <Icon size={18} aria-hidden />
      </span>
      <h2 className="mt-4 text-sm font-semibold text-ink">{report.title}</h2>
      <p className="mt-1 flex-1 text-sm text-muted">{report.description}</p>
      <div className="mt-5 flex flex-wrap gap-2">
        <Button icon={FileSpreadsheet} loading={busy === 'csv'} disabled={disabled || busy !== null} onClick={() => download('csv')}>
          CSV
        </Button>
        <Button icon={FileText} loading={busy === 'pdf'} disabled={disabled || busy !== null} onClick={() => download('pdf')}>
          PDF
        </Button>
      </div>
      {done && (
        <p className="mt-3 flex items-center gap-1.5 text-xs text-green-300" role="status">
          <CheckCircle2 size={13} /> Downloaded {done}
        </p>
      )}
      {error && (
        <div className="mt-3">
          <ErrorState error={error} compact />
        </div>
      )}
    </Card>
  )
}

export default function ReportsPage() {
  const { fileId, currentFile, completedFiles } = useFileScope()
  const none = completedFiles.length === 0
  return (
    <>
      <PageHeader
        title="Reports"
        description={`Export data for ${currentFile ? `file #${currentFile.id} (${currentFile.original_filename})` : 'all processed files'}. Change the scope in the top bar.`}
      />
      {none && (
        <div className="mb-6 flex items-center gap-2 rounded-xl border border-line bg-card px-4 py-3 text-sm text-muted">
          <Download size={16} /> Upload and process a log file first; reports are generated from processed data only.
        </div>
      )}
      <div className="grid gap-6 md:grid-cols-3">
        {REPORTS.map((r) => (
          <ReportCard key={r.type} report={r} fileId={fileId} disabled={none} />
        ))}
      </div>
      <p className="mt-6 text-xs text-faint">
        CSV files are UTF-8 with a byte-order mark for Excel; cells that start with =, +, - or @ are escaped to prevent formula injection.
        Anomaly scores in reports are uncalibrated and are not probabilities.
      </p>
    </>
  )
}
