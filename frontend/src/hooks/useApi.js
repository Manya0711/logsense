import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

/**
 * Run `fetcher(signal)` whenever `deps` change; stale requests are aborted.
 *
 * `loading` is derived (the last settled request key differs from the current one),
 * so previous data stays visible while a refetch runs.
 * Options:
 *   interval: ms between refetches, or a function (data) => ms (0 = no polling)
 *   enabled:  skip fetching while false
 */
export function useApi(fetcher, deps, { interval = 0, enabled = true } = {}) {
  const [tick, setTick] = useState(0)
  const [state, setState] = useState({ data: null, error: null, settledKey: null })
  const fetcherRef = useRef(fetcher)
  useLayoutEffect(() => {
    fetcherRef.current = fetcher
  })

  const key = JSON.stringify([...deps, tick])

  useEffect(() => {
    if (!enabled) return undefined
    const controller = new AbortController()
    fetcherRef
      .current(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, error: null, settledKey: key })
      })
      .catch((error) => {
        if (error?.name === 'AbortError' || controller.signal.aborted) return
        setState((s) => ({ ...s, error, settledKey: key }))
      })
    return () => controller.abort()
  }, [key, enabled])

  const pollMs = typeof interval === 'function' ? interval(state.data) : interval
  useEffect(() => {
    if (!pollMs || !enabled) return undefined
    const id = setInterval(() => setTick((t) => t + 1), pollMs)
    return () => clearInterval(id)
  }, [pollMs, enabled])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  const setData = useCallback((updater) => {
    setState((s) => ({ ...s, data: typeof updater === 'function' ? updater(s.data) : updater }))
  }, [])

  return {
    data: state.data,
    error: state.error,
    loading: enabled && state.settledKey !== key,
    reload,
    setData,
  }
}
