import { Crosshair, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api/client'
import { useFileScope } from '../../context/fileScopeContext'
import { formatBytes, formatDateTime, formatNumber } from '../../utils/format'
import { Button, ConfirmDialog, EmptyState, ErrorState, FileStatusPill, Table, TableSkeleton, Td, Th } from '../ui'

export function FileTable({ showActions = true }) {
  const { files, filesLoading, filesError, refreshFiles, fileId, setFileId } = useFileScope()
  const [pendingDelete, setPendingDelete] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState(null)

  const remove = async () => {
    setDeleting(true)
    setError(null)
    try {
      await api.files.remove(pendingDelete.id)
      if (fileId === pendingDelete.id) setFileId(null)
      refreshFiles()
      setPendingDelete(null)
    } catch (err) {
      setError(err)
      setPendingDelete(null)
    } finally {
      setDeleting(false)
    }
  }

  if (filesLoading) return <TableSkeleton rows={3} />
  if (filesError) return <ErrorState error={filesError} onRetry={refreshFiles} />
  if (!files.length) return <EmptyState title="No files uploaded yet" description="Uploaded files and their processing status appear here." />

  return (
    <>
      {error && <ErrorState error={error} compact />}
      <Table>
        <thead>
          <tr>
            <Th>File</Th>
            <Th>Status</Th>
            <Th className="text-right">Entries</Th>
            <Th className="text-right">Anomalies</Th>
            <Th className="text-right">Errors</Th>
            <Th className="hidden md:table-cell">Model</Th>
            <Th className="hidden xl:table-cell">Uploaded (UTC)</Th>
            {showActions && <Th className="text-right">Actions</Th>}
          </tr>
        </thead>
        <tbody>
          {files.map((f) => (
            <tr key={f.id} className={f.id === fileId ? 'bg-primary/5' : ''}>
              <Td>
                <p className="max-w-56 truncate font-medium text-ink" title={f.original_filename}>
                  #{f.id} · {f.original_filename}
                </p>
                <p className="text-xs text-faint">
                  {formatBytes(f.size_bytes)} · {f.detected_format ?? f.file_format}
                  {f.duplicate_count > 0 && ` · ${formatNumber(f.duplicate_count)} duplicates removed`}
                  {f.invalid_count > 0 && ` · ${formatNumber(f.invalid_count)} invalid`}
                </p>
                {f.status === 'failed' && <p className="mt-1 text-xs text-red-300">{f.error_message}</p>}
              </Td>
              <Td>
                <FileStatusPill status={f.status} />
              </Td>
              <Td className="tabular text-right">{formatNumber(f.parsed_count)}</Td>
              <Td className="tabular text-right">{formatNumber(f.anomaly_count)}</Td>
              <Td className="tabular text-right">{formatNumber(f.error_count)}</Td>
              <Td className="hidden whitespace-nowrap text-xs text-muted md:table-cell">{f.model_version ?? '—'}</Td>
              <Td className="tabular hidden whitespace-nowrap text-xs text-muted xl:table-cell">{formatDateTime(f.uploaded_at, { seconds: false })}</Td>
              {showActions && (
                <Td className="text-right">
                  <div className="flex justify-end gap-1">
                    {f.status === 'completed' && (
                      <Button size="sm" variant="ghost" icon={Crosshair} onClick={() => setFileId(f.id)} disabled={f.id === fileId} title="Scope the dashboard to this file">
                        {f.id === fileId ? 'In scope' : 'Focus'}
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={Trash2}
                      aria-label={`Delete ${f.original_filename}`}
                      disabled={f.status === 'processing'}
                      onClick={() => setPendingDelete(f)}
                    />
                  </div>
                </Td>
              )}
            </tr>
          ))}
        </tbody>
      </Table>
      <ConfirmDialog
        open={pendingDelete !== null}
        title="Delete file?"
        message={pendingDelete ? `"${pendingDelete.original_filename}" and all of its entries, anomalies and error patterns will be permanently deleted.` : ''}
        confirmLabel="Delete permanently"
        busy={deleting}
        onConfirm={remove}
        onCancel={() => setPendingDelete(null)}
      />
    </>
  )
}
