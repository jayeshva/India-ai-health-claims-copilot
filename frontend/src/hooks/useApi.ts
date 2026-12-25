import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'

/** Fetch once, optionally poll while `until` returns false. */
export function useApi<T = any>(path: string | null, opts: { poll?: number; until?: (d: T) => boolean } = {}) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [kick, setKick] = useState(0)   // reload() restarts polling, e.g. after a retry
  const untilRef = useRef(opts.until)
  untilRef.current = opts.until

  const load = useCallback(async () => {
    if (!path) return
    setLoading(true)
    try { const d = await api<T>(path); setData(d); setError(null); return d }
    catch (e: any) { setError(e.message) }
    finally { setLoading(false) }
  }, [path])

  useEffect(() => {
    let stop = false
    let t: any
    const tick = async () => {
      const d = await load()
      if (stop) return
      if (opts.poll && !(d && untilRef.current?.(d))) t = setTimeout(tick, opts.poll)
    }
    tick()
    return () => { stop = true; clearTimeout(t) }
  }, [load, opts.poll, kick])

  const reload = useCallback(() => { if (opts.poll) setKick(k => k + 1); else return load() }, [load, opts.poll])
  return { data, error, loading, reload, setData }
}
