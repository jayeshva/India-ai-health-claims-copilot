/**
 * Shared pieces for the monitoring pages (Logs, Operations, Audit):
 * a date-range picker, a paged "feed" hook that loads older rows as you scroll
 * and merges fresh rows in at the top, and the small toolbar controls.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { CalendarDays, Check, Loader2, Pause, Play, Search, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { num, toDate } from '../lib/format'
import { CountBadge, PageHeader } from './ui'

/* ------------------------------------------------------------- dates */
export type Preset = 'today' | 'yesterday' | '7d' | '30d' | 'all' | 'custom'
export type Range = { preset: Preset; from: string; to: string }   // local YYYY-MM-DD, inclusive

const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const shift = (days: number) => { const d = new Date(); d.setDate(d.getDate() + days); return ymd(d) }

export function presetRange(p: Preset): Range {
  const t = ymd(new Date())
  switch (p) {
    case 'yesterday': return { preset: p, from: shift(-1), to: shift(-1) }
    case '7d': return { preset: p, from: shift(-6), to: t }
    case '30d': return { preset: p, from: shift(-29), to: t }
    case 'all': return { preset: p, from: '', to: '' }
    default: return { preset: 'today', from: t, to: t }
  }
}

/** Local calendar days -> UTC instants for the API (until is exclusive: midnight after `to`). */
export function rangeParams(r: Range): Record<string, string> {
  const out: Record<string, string> = {}
  if (r.from) out.since = new Date(`${r.from}T00:00:00`).toISOString()
  if (r.to) { const d = new Date(`${r.to}T00:00:00`); d.setDate(d.getDate() + 1); out.until = d.toISOString() }
  return out
}

const PRESETS: { v: Preset; label: string }[] = [
  { v: 'today', label: 'Today' }, { v: 'yesterday', label: 'Yesterday' }, { v: '7d', label: '7 days' }, { v: '30d', label: '30 days' }, { v: 'all', label: 'All' },
]

export function DateRange({ value, onChange }: { value: Range; onChange: (r: Range) => void }) {
  const [open, setOpen] = useState(value.preset === 'custom')
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="inline-flex p-[3px] rounded-[10px] bg-paper-3 border hair">
        {PRESETS.map(p => (
          <button key={p.v} type="button" onClick={() => { setOpen(false); onChange(presetRange(p.v)) }}
            className={`px-2.5 h-7 rounded-[7px] text-[12.5px] whitespace-nowrap transition-colors ${value.preset === p.v ? 'bg-paper text-ink font-medium shadow-[0_1px_2px_rgba(40,25,15,.12)]' : 'text-ink-3 hover:text-ink'}`}>
            {p.label}
          </button>
        ))}
        <button type="button" onClick={() => { setOpen(true); if (value.preset !== 'custom') onChange({ preset: 'custom', from: value.from || shift(-6), to: value.to || ymd(new Date()) }) }}
          className={`px-2.5 h-7 rounded-[7px] text-[12.5px] inline-flex items-center gap-1.5 transition-colors ${value.preset === 'custom' ? 'bg-paper text-ink font-medium shadow-[0_1px_2px_rgba(40,25,15,.12)]' : 'text-ink-3 hover:text-ink'}`}>
          <CalendarDays size={13} />Custom
        </button>
      </div>
      {open && value.preset === 'custom' && (
        <div className="inline-flex items-center gap-1.5 text-[12.5px] text-ink-3">
          <input type="date" className="field !h-8 !w-[148px]" value={value.from} max={value.to || undefined}
            onChange={e => onChange({ ...value, from: e.target.value })} />
          <span>to</span>
          <input type="date" className="field !h-8 !w-[148px]" value={value.to} min={value.from || undefined} max={ymd(new Date())}
            onChange={e => onChange({ ...value, to: e.target.value })} />
        </div>
      )}
    </div>
  )
}

const SELECT_LABEL: Record<string, string> = { today: 'Today', yesterday: 'Yesterday', '7d': 'Last 7 days', '30d': 'Last 30 days', all: 'All time' }
const shortDate = (d: string) => d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : ''

/** Compact date-range picker for toolbars: one button that opens the presets and a custom from/to. */
export function DateRangeSelect({ value, onChange, label }: { value: Range; onChange: (r: Range) => void; label?: string }) {
  const [open, setOpen] = useState(false)
  const [from, setFrom] = useState(value.from || shift(-6))
  const [to, setTo] = useState(value.to || ymd(new Date()))
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    setFrom(value.from || shift(-6)); setTo(value.to || ymd(new Date()))
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('mousedown', close); window.addEventListener('keydown', esc)
    return () => { window.removeEventListener('mousedown', close); window.removeEventListener('keydown', esc) }
  }, [open])   // eslint-disable-line react-hooks/exhaustive-deps
  const text = value.preset === 'custom' ? `${shortDate(value.from)} – ${shortDate(value.to)}` : SELECT_LABEL[value.preset]
  const valid = from && to && from <= to
  return (
    <div ref={ref} className="relative">
      <button type="button" onClick={() => setOpen(!open)} aria-haspopup="dialog" aria-expanded={open}
        className={`btn !font-normal !text-[13px] !px-2.5 ${open ? '!border-ledger' : ''}`}>
        <CalendarDays size={14} className="text-ink-3" />
        {label && <span className="text-ink-3">{label}:</span>}
        <span className="font-medium text-ink">{text}</span>
        <svg width="10" height="10" viewBox="0 0 10 10" className={`text-ink-4 transition-transform ${open ? 'rotate-180' : ''}`}><path d="M2 3.5l3 3 3-3" fill="none" stroke="currentColor" strokeWidth="1.4" /></svg>
      </button>
      {open && (
        <div role="dialog" aria-label="Date range" className="absolute right-0 top-full mt-1.5 z-30 w-[264px] bg-paper border hair rounded-[6px] shadow-[var(--shadow-pop)] py-1">
          {(['today', 'yesterday', '7d', '30d', 'all'] as Preset[]).map(p => (
            <button key={p} type="button" onClick={() => { onChange(presetRange(p)); setOpen(false) }}
              className={`w-full flex items-center justify-between px-3 h-8 text-[13px] text-left ${value.preset === p ? 'text-ledger-2 font-medium' : 'text-ink hover:bg-paper-2'}`}>
              {SELECT_LABEL[p]}{value.preset === p && <Check size={14} className="text-ledger" />}
            </button>
          ))}
          <div className="border-t hair mt-1 px-3 pt-2.5 pb-2">
            <div className={`text-[12px] font-medium mb-2 ${value.preset === 'custom' ? 'text-ledger-2' : 'text-ink-3'}`}>Custom range</div>
            <div className="grid grid-cols-[36px_minmax(0,1fr)] items-center gap-x-2 gap-y-1.5 text-[12px] text-ink-3">
              <span>From</span><input type="date" className="field !h-8 !px-2 w-full text-[12.5px]" value={from} max={to || ymd(new Date())} onChange={e => setFrom(e.target.value)} />
              <span>To</span><input type="date" className="field !h-8 !px-2 w-full text-[12.5px]" value={to} min={from || undefined} max={ymd(new Date())} onChange={e => setTo(e.target.value)} />
            </div>
            <div className="flex justify-end mt-2.5">
              <button type="button" className="btn btn-primary !h-7 !text-[12.5px]" disabled={!valid}
                onClick={() => { onChange({ preset: 'custom', from, to }); setOpen(false) }}>Apply</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

/* -------------------------------------------------------------- feed */
type FeedOpts = { poll?: number; cap?: number; live?: boolean }
type Row = { id: number }

/**
 * Newest-first rows from a paged endpoint (`before_id` / `next_before`).
 * - Changing `params` starts over from the first page.
 * - `loadMore()` appends the next older page, up to `cap` rows in memory.
 * - While `live`, the first page is re-fetched every `poll` ms and merged in:
 *   new rows appear on top, rows already shown get their latest state.
 */
export function useFeed<T extends Row>(path: string, rowsKey: string, params: Record<string, string>, opts: FeedOpts = {}) {
  const { poll = 5000, cap = 1000, live = true } = opts
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== '' && v != null)).toString()
  const [rows, setRows] = useState<T[]>([])
  const [meta, setMeta] = useState<any>(null)       // everything else the first page returned (totals, facet counts)
  const [next, setNext] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [more, setMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [stamp, setStamp] = useState(0)             // when data last arrived
  const gen = useRef(0)                             // drops replies to an older query
  const rowsRef = useRef<T[]>([])
  rowsRef.current = rows

  const url = (extra = '') => `${path}?${qs}${qs && extra ? '&' : ''}${extra}`

  const head = useCallback(async (reset: boolean) => {
    const g = reset ? ++gen.current : gen.current
    if (reset) { setLoading(true); setRows([]); setNext(null) }
    try {
      const d = await api<any>(url())
      if (g !== gen.current) return
      const fresh: T[] = d[rowsKey] || []
      const { [rowsKey]: _, ...rest } = d
      setMeta(rest); setError(null); setStamp(Date.now())
      if (reset || !rowsRef.current.length) {
        setRows(fresh); setNext(d.next_before ?? null)
      } else {
        const lo = fresh.length ? fresh[fresh.length - 1].id : Infinity
        setRows(prev => [...fresh, ...prev.filter(r => r.id < lo)].slice(0, cap))
      }
    } catch (e: any) { if (g === gen.current) setError(e.message) }
    finally { if (g === gen.current) setLoading(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, qs, rowsKey, cap])

  useEffect(() => { head(true) }, [head])
  useEffect(() => {
    if (!live || !poll) return
    const t = setInterval(() => { if (!document.hidden) head(false) }, poll)
    return () => clearInterval(t)
  }, [head, live, poll])

  const loadMore = useCallback(async () => {
    if (more || next == null || rowsRef.current.length >= cap) return
    const g = gen.current
    setMore(true)
    try {
      const d = await api<any>(url(`before_id=${next}`))
      if (g !== gen.current) return
      setRows(prev => {
        const seen = new Set(prev.map(r => r.id))
        return [...prev, ...(d[rowsKey] || []).filter((r: T) => !seen.has(r.id))].slice(0, cap)
      })
      setNext(d.next_before ?? null)
    } catch (e: any) { setError(e.message) }
    finally { setMore(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [more, next, cap, path, qs, rowsKey])

  return { rows, meta, loading, more, error, stamp, hasMore: next != null && rows.length < cap, capped: next != null && rows.length >= cap, loadMore, refresh: () => head(false) }
}

/** Calls `onHit` when scrolled near; render it after the last row. */
export function Sentinel({ onHit, disabled }: { onHit: () => void; disabled?: boolean }) {
  const ref = useRef<HTMLDivElement>(null)
  const cb = useRef(onHit)
  cb.current = onHit
  useEffect(() => {
    if (disabled || !ref.current) return
    const io = new IntersectionObserver(es => { if (es[0].isIntersecting) cb.current() }, { rootMargin: '600px 0px' })
    io.observe(ref.current)
    return () => io.disconnect()
  }, [disabled])
  return <div ref={ref} className="h-px" />
}

export function FeedFooter({ feed, noun, cap = 1000 }: { feed: ReturnType<typeof useFeed<any>>; noun: string; cap?: number }) {
  const total = feed.meta?.total ?? feed.rows.length
  return (
    <>
      <Sentinel onHit={feed.loadMore} disabled={!feed.hasMore} />
      <div className="px-4 py-3 border-t hair text-[12px] text-ink-3 flex items-center justify-center gap-2 bg-paper-2/40 rounded-b-[inherit]">
        {feed.more ? <><Loader2 size={13} className="animate-spin" />Loading older {noun}…</>
          : feed.capped ? <>Showing the latest {num(cap)} of {num(total)} {noun}. Narrow the date range or filters to see older ones.</>
          : feed.hasMore ? <button type="button" className="link" onClick={feed.loadMore}>Load more</button>
          : feed.rows.length ? <>All {num(feed.rows.length)} {noun} in this range</> : null}
      </div>
    </>
  )
}

/* ---------------------------------------------------------- controls */
export function SearchBox({ value, onChange, placeholder, className = 'w-[260px]' }: { value: string; onChange: (v: string) => void; placeholder: string; className?: string }) {
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value])
  useEffect(() => { const t = setTimeout(() => v !== value && onChange(v), 300); return () => clearTimeout(t) }, [v])   // debounce
  return (
    <label className={`relative block ${className}`}>
      <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-4 pointer-events-none" />
      <input className="field !h-8 !pl-8 !pr-7 w-full" placeholder={placeholder} value={v} onChange={e => setV(e.target.value)} />
      {v && <button type="button" onClick={() => { setV(''); onChange('') }} className="absolute right-1.5 top-1/2 -translate-y-1/2 text-ink-4 hover:text-ink p-0.5"><X size={13} /></button>}
    </label>
  )
}

export function LiveToggle({ live, onChange, stamp }: { live: boolean; onChange: (v: boolean) => void; stamp: number }) {
  const [, tick] = useState(0)
  useEffect(() => { const t = setInterval(() => tick(x => x + 1), 1000); return () => clearInterval(t) }, [])
  const s = stamp ? Math.max(0, Math.round((Date.now() - stamp) / 1000)) : null
  return (
    <button type="button" onClick={() => onChange(!live)} title={live ? 'Pause auto-refresh' : 'Resume auto-refresh'}
      className="inline-flex items-center gap-2 h-8 px-2.5 rounded-lg border hair text-[12px] text-ink-3 hover:text-ink hover:bg-paper-2 transition-colors">
      {live
        ? <span className="w-2 h-2 rounded-full bg-good" />
        : <span className="w-2 h-2 rounded-full bg-ink-4" />}
      <span>{live ? 'Live' : 'Paused'}{s != null && <span className="num tabular-nums"> · {s}s ago</span>}</span>
      {live ? <Pause size={12} /> : <Play size={12} />}
    </button>
  )
}

/** Filter chip with a count; `tone` colours the dot. */
export function Chip({ on, onClick, label, n, dot }: { on: boolean; onClick: () => void; label: ReactNode; n?: number; dot?: string }) {
  return (
    <button type="button" onClick={onClick}
      className={`inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border text-[12px] transition-colors ${on ? 'bg-ledger-soft text-ledger-2 border-ledger font-medium' : 'bg-paper border-rule-strong text-ink-2 hover:border-ink-4'}`}>
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${dot}`} />}
      {label}
      {n != null && <CountBadge n={n} active={on} />}
    </button>
  )
}

/** Shared header for the three monitoring pages. */
export function MonitorHead({ title, sub, tabs, right }: { title: string; sub?: ReactNode; tabs?: { to: string; label: string; on: boolean }[]; right?: ReactNode }) {
  return (
    <PageHeader eyebrow="Monitoring" title={title} sub={sub} className="mb-5" actions={(right || tabs) && <>
      {right}
      {tabs && (
        <div className="inline-flex p-[3px] rounded-[6px] bg-paper-3 border hair">
          {tabs.map(t => (
            <Link key={t.to} to={t.to}
              className={`px-3 h-[28px] rounded-[4px] text-[13px] inline-flex items-center ${t.on ? 'bg-paper text-ink font-semibold shadow-[0_1px_2px_rgba(17,23,28,.08)]' : 'text-ink-3 hover:text-ink'}`}>
              {t.label}
            </Link>
          ))}
        </div>
      )}
    </>} />
  )
}

/** "14:03:22" with the day above it when it isn't today. */
export function When({ iso }: { iso: string }) {
  const d = toDate(iso)
  const today = new Date().toDateString() === d.toDateString()
  return (
    <div className="leading-tight whitespace-nowrap" title={d.toLocaleString('en-IN')}>
      <div className="num tabular-nums text-ink-2">{d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })}</div>
      {!today && <div className="text-[11px] text-ink-4">{d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</div>}
    </div>
  )
}
