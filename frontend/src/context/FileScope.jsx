import { useCallback, useMemo, useState } from 'react'
import { api } from '../api/client'
import { useApi } from '../hooks/useApi'
import { FileScopeContext } from './fileScopeContext'

const STORAGE_KEY = 'logsense.fileScope'

const isBusy = (page) => (page?.items ?? []).some((f) => f.status === 'pending' || f.status === 'processing')

/**
 * Provides the selected file (null = all processed files) and the file list.
 * The list is polled every 2 s while any file is still being processed.
 */
export function FileScopeProvider({ children }) {
  const [selectedId, setSelectedId] = useState(() => {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    return stored ? Number(stored) : null
  })
  const files = useApi((signal) => api.files.list({ page_size: 200 }, signal), [], {
    interval: (page) => (isBusy(page) ? 2000 : 0),
  })

  const setFileId = useCallback((id) => {
    setSelectedId(id)
    if (id === null) window.localStorage.removeItem(STORAGE_KEY)
    else window.localStorage.setItem(STORAGE_KEY, String(id))
  }, [])

  const value = useMemo(() => {
    const items = files.data?.items ?? []
    const completed = items.filter((f) => f.status === 'completed')
    // A stored selection that no longer exists (e.g. deleted file) falls back to "all".
    const fileId = files.data && !items.some((f) => f.id === selectedId) ? null : selectedId
    return {
      fileId,
      setFileId,
      files: items,
      completedFiles: completed,
      currentFile: items.find((f) => f.id === fileId) ?? null,
      filesLoading: files.loading && !files.data,
      filesError: files.error,
      refreshFiles: files.reload,
      // Changes whenever the set of processed files changes, so pages refetch.
      dataVersion: completed.map((f) => f.id).join(','),
    }
  }, [selectedId, setFileId, files.data, files.loading, files.error, files.reload])

  return <FileScopeContext.Provider value={value}>{children}</FileScopeContext.Provider>
}
