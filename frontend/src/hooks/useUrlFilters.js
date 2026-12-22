import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

/**
 * Filters stored in the URL so they survive navigation (e.g. list -> detail -> back)
 * and can be shared. `defaults` defines keys; array defaults mark multi-value keys.
 */
export function useUrlFilters(defaults) {
  const [params, setParams] = useSearchParams()

  const filters = useMemo(() => {
    const out = {}
    for (const [key, def] of Object.entries(defaults)) {
      if (Array.isArray(def)) out[key] = params.getAll(key)
      else if (typeof def === 'number') out[key] = params.has(key) ? Number(params.get(key)) : def
      else if (typeof def === 'boolean') out[key] = params.has(key) ? params.get(key) === 'true' : def
      else out[key] = params.get(key) ?? def
    }
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params])

  const update = useCallback(
    (changes, { resetPage = true } = {}) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          for (const [key, value] of Object.entries(changes)) {
            next.delete(key)
            const def = defaults[key]
            if (Array.isArray(value)) value.forEach((v) => next.append(key, v))
            else if (value !== '' && value !== null && value !== undefined && value !== def) next.set(key, String(value))
          }
          if (resetPage && !('page' in changes)) next.delete('page')
          return next
        },
        { replace: true },
      )
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [setParams],
  )

  const reset = useCallback(() => setParams(new URLSearchParams(), { replace: true }), [setParams])
  return [filters, update, reset]
}
