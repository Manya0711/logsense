import { createContext, useContext } from 'react'

export const FileScopeContext = createContext(null)

/** Global data scope: the selected file (or all files) and the file list. */
export function useFileScope() {
  const ctx = useContext(FileScopeContext)
  if (!ctx) throw new Error('useFileScope must be used inside FileScopeProvider')
  return ctx
}
