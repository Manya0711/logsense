import { CheckCircle2, FileUp, Loader2, UploadCloud, XCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, uploadLogFile } from '../../api/client'
import { useFileScope } from '../../context/fileScopeContext'
import { formatBytes, formatNumber } from '../../utils/format'

const DEFAULT_EXTENSIONS = ['.log', '.txt', '.csv']

/** Client-side checks mirror the server's (the server remains authoritative). */
export function validateFile(file, { extensions = DEFAULT_EXTENSIONS, maxMb = 50 } = {}) {
  const ext = file.name.includes('.') ? `.${file.name.split('.').pop().toLowerCase()}` : ''
  if (!extensions.includes(ext)) return `Unsupported file type "${ext || 'none'}". Allowed: ${extensions.join(', ')}.`
  if (file.size === 0) return 'The file is empty.'
  if (file.size > maxMb * 1024 * 1024) return `File is ${formatBytes(file.size)}; the limit is ${maxMb} MB.`
  return null
}

function UploadRow({ item }) {
  const { files } = useFileScope()
  const server = item.fileId ? files.find((f) => f.id === item.fileId) : null
  const status = item.error ? 'error' : !item.fileId ? 'uploading' : (server?.status ?? 'pending')
  const icon = {
    uploading: <Loader2 size={16} className="animate-spin text-primary" />,
    pending: <Loader2 size={16} className="animate-spin text-primary" />,
    processing: <Loader2 size={16} className="animate-spin text-primary" />,
    completed: <CheckCircle2 size={16} className="text-success" />,
    failed: <XCircle size={16} className="text-danger" />,
    error: <XCircle size={16} className="text-danger" />,
  }[status]
  const text = {
    uploading: `Uploading… ${item.progress}%`,
    pending: 'Queued for processing…',
    processing: 'Parsing, scoring and grouping errors…',
    completed: server && `Processed ${formatNumber(server.parsed_count)} entries · ${formatNumber(server.anomaly_count)} anomalies`,
    failed: server?.error_message ?? 'Processing failed.',
    error: item.error,
  }[status]
  return (
    <li className="flex items-center gap-3 rounded-lg border border-line bg-raised/50 px-3 py-2.5">
      {icon}
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-ink">{item.name}</p>
        <p className={`text-xs ${status === 'failed' || status === 'error' ? 'text-red-300' : 'text-muted'}`}>{text}</p>
        {status === 'uploading' && (
          <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-line">
            <div className="h-full bg-primary transition-all" style={{ width: `${item.progress}%` }} />
          </div>
        )}
      </div>
      <span className="text-xs text-faint">{formatBytes(item.size)}</span>
    </li>
  )
}

export function UploadDropzone() {
  const inputRef = useRef(null)
  const [dragging, setDragging] = useState(false)
  const [uploads, setUploads] = useState([])
  const [limits, setLimits] = useState({ extensions: DEFAULT_EXTENSIONS, maxMb: 50 })
  const { refreshFiles } = useFileScope()

  useEffect(() => {
    api.system
      .settings()
      .then((s) => setLimits({ extensions: s.allowed_extensions, maxMb: s.max_upload_mb }))
      .catch(() => {})
  }, [])

  const patch = (key, changes) => setUploads((list) => list.map((u) => (u.key === key ? { ...u, ...changes } : u)))

  const start = (fileList) => {
    for (const file of Array.from(fileList)) {
      const key = `${file.name}-${file.size}-${Date.now()}-${Math.random()}`
      const problem = validateFile(file, limits)
      setUploads((list) => [{ key, name: file.name, size: file.size, progress: 0, error: problem, fileId: null }, ...list].slice(0, 6))
      if (problem) continue
      uploadLogFile(file, (progress) => patch(key, { progress }))
        .then((created) => {
          patch(key, { fileId: created.id, progress: 100 })
          refreshFiles()
        })
        .catch((err) => patch(key, { error: err.message }))
    }
  }

  return (
    <div>
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload log files: drop files here or press Enter to browse"
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          start(e.dataTransfer.files)
        }}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
          dragging ? 'border-primary bg-primary/10' : 'border-line-strong hover:border-primary/60 hover:bg-white/[0.02]'
        }`}
      >
        <span className="rounded-full bg-primary/10 p-3 text-primary">
          {dragging ? <FileUp size={24} /> : <UploadCloud size={24} />}
        </span>
        <p className="mt-3 text-sm font-medium text-ink">
          Drag & drop log files, or <span className="text-primary">browse</span>
        </p>
        <p className="mt-1 text-xs text-muted">
          {limits.extensions.join(', ')} · up to {limits.maxMb} MB · structured or unstructured
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={limits.extensions.join(',')}
          className="hidden"
          onChange={(e) => {
            start(e.target.files)
            e.target.value = ''
          }}
        />
      </div>
      {uploads.length > 0 && (
        <ul className="mt-4 space-y-2" aria-live="polite">
          {uploads.map((u) => (
            <UploadRow key={u.key} item={u} />
          ))}
        </ul>
      )}
    </div>
  )
}
