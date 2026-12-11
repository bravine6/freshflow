// Small shared data-fetching hooks so every screen handles loading/error/real-data the
// same way, instead of each screen reinventing its own useEffect/useState dance. No
// caching, retry, or optimistic-update layer is added beyond what these screens actually
// need -- this is a pilot-scale UI over a handful of endpoints, not a general client.
import { useCallback, useEffect, useState } from 'react'
import { ApiError } from './client'
import { useIdentity } from './identity'

export interface AsyncState<T> {
  data: T | null
  error: ApiError | Error | null
  loading: boolean
  reload: () => void
}

/** Runs `fn(externalSubject)` whenever the active demo identity changes (or `deps` change),
 * and exposes loading/error/data plus a manual `reload()` for after a mutation. */
export function useApiQuery<T>(fn: (externalSubject: string) => Promise<T>, deps: unknown[] = []): AsyncState<T> {
  const { identity } = useIdentity()
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | Error | null>(null)
  const [loading, setLoading] = useState(true)
  const [reloadToken, setReloadToken] = useState(0)

  const reload = useCallback(() => setReloadToken((t) => t + 1), [])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    fn(identity.externalSubject)
      .then((result) => {
        if (!cancelled) setData(result)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err : new Error(String(err)))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [identity.externalSubject, reloadToken, ...deps])

  return { data, error, loading, reload }
}

export interface MutationState<Args extends unknown[], T> {
  run: (...args: Args) => Promise<T | null>
  loading: boolean
  error: ApiError | Error | null
  lastResult: T | null
}

/** Wraps a POST-style call for a button handler: tracks in-flight/error/result without
 * forcing every screen to repeat the same try/catch/setState boilerplate. Errors
 * (including real 409s) are captured, not swallowed -- callers read `.error` to render
 * the actual backend reason rather than a generic failure message. */
export function useApiMutation<Args extends unknown[], T>(
  fn: (externalSubject: string, ...args: Args) => Promise<T>,
): MutationState<Args, T> {
  const { identity } = useIdentity()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | Error | null>(null)
  const [lastResult, setLastResult] = useState<T | null>(null)

  const run = useCallback(
    async (...args: Args) => {
      setLoading(true)
      setError(null)
      try {
        const result = await fn(identity.externalSubject, ...args)
        setLastResult(result)
        return result
      } catch (err) {
        const asError = err instanceof Error ? err : new Error(String(err))
        setError(asError)
        return null
      } finally {
        setLoading(false)
      }
    },
    [fn, identity.externalSubject],
  )

  return { run, loading, error, lastResult }
}
