import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, ChevronDown, ChevronRight, Clock, Coins, Cpu, History, IndianRupee, Layers, RotateCcw, Timer } from 'lucide-react'
import { api, useApi } from '../lib/api'
import { STEP_LABELS, clock, cost, ms, num, toDate } from '../lib/format'
import { EventRow, KINDS, KindFilter, useEventFilter, type LogEvent } from './EventList'
import { Empty, Mono, Pill, Stat } from './ui'

const EXTRA_LABELS: Record<string, string> = { review: 'Officer review', core_sync: 'Send decision to Starr', job: 'Job runner' }
const label = (s: string) => STEP_LABELS[s] || EXTRA_LABELS[s] || s.replace(/_/g, ' ')

const STATUS_TONE: Record<string, string> = {
  done: 'bg-ledger', needs_officer: 'bg-ochre', failed: 'bg-signal', running: 'bg-ledger/50 pulse-soft', pending: 'bg-rule-strong', skipped: 'bg-rule-strong', not_run: 'bg-rule-strong',
}

export default function ProcessLog({ pk, live, onRerun }: { pk: string; live: boolean; onRerun?: () => void }) {
  const [run, setRun] = useState<number | null>(null)          // null = always the latest run
  const { data, reload } = useApi<any>(`/api/claims/${pk}/logs${run ? `?run=${run}` : ''}`, { poll: live && !run ? 2000 : undefined, until: () => !live })
  const events: LogEvent[] = data?.events || []
  const f = useEventFilter(events)
  const [open, setOpen] = useState<Set<string>>(new Set(['__all']))

  const groups = useMemo(() => {
    if (!data) return []
    const steps: any[] = data.steps
    const order: string[] = steps.map(s => s.step)
    const by: Record<string, LogEvent[]> = {}
    for (const e of events) {
      const k = e.step || 'job'
      ;(by[k] ||= []).push(e)
      if (!order.includes(k)) order.push(k)
    }
    return order.map(k => ({ key: k, step: steps.find(s => s.step === k), events: by[k] || [] }))
  }, [data, events])

  if (!data) return <div className="p-10 text-ink-3">Loading log…</div>
  // the timeline covers the latest run: from the first step start to the last step end
  const starts = data.steps.filter((s: any) => s.started_at).map((s: any) => toDate(s.started_at).getTime())
  const runStart = starts.length ? Math.min(...starts) : toDate(data.claim.received_at).getTime()
  const offset = (s: any) => s.started_at ? toDate(s.started_at).getTime() - runStart : null
  const totalSpan = Math.max(1, ...data.steps.filter((s: any) => s.started_at).map((s: any) => (offset(s) as number) + (s.latency_ms || 0)))
  const isOpen = (k: string) => open.has('__all') ? !open.has('!' + k) : open.has(k)
  const flip = (k: string) => {
    const n = new Set(open)
    if (n.has('__all')) { n.has('!' + k) ? n.delete('!' + k) : n.add('!' + k) } else { n.has(k) ? n.delete(k) : n.add(k) }
    setOpen(n)
  }
  const noEvents = events.length === 0
  const retry = async () => {
    await api(`/api/claims/${pk}/retry?from_step=read`, { method: "POST" }); setRun(null); onRerun?.(); reload()
  }
  const busy = ['queued', 'processing'].includes(data?.claim?.status)
  const cur = data.run
  const runName = cur ? `Run ${cur.n}${cur.latest ? ' (latest)' : ''}` : 'Latest run'

  return (
    <div>
      <div className="max-w-[1560px] mx-auto px-5 lg:px-8 py-6">
        {data.runs?.length > 0 && <RunPicker runs={data.runs} cur={cur} onPick={n => setRun(n === data.runs[data.runs.length - 1].n ? null : n)} />}
        {/* ---- headline numbers ---- */}
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
          <Stat icon={Timer} label="Pipeline work" value={ms(data.steps.reduce((a: number, s: any) => a + (s.latency_ms || 0), 0))} note={`sum of step times, ${runName.toLowerCase()}`} />
          {cur?.n > 1
            ? <Stat icon={Clock} label="Run took" value={ms(data.end_to_end_ms)} note={cur.started_at ? `started ${clock(cur.started_at)}` : 'not started yet'} />
            : <Stat icon={Clock} label="Received → ready" value={ms(data.end_to_end_ms)} note={data.claim.ready_at ? `ready at ${clock(data.claim.ready_at)}` : 'not ready yet'} />}
          <Stat icon={Cpu} label="Model calls" value={num(data.ai.calls)} note={`${data.ai.errors} failed`} />
          <Stat icon={Coins} label="Tokens" value={num(data.ai.input_tokens + data.ai.output_tokens)} note={`${num(data.ai.input_tokens)} in → ${num(data.ai.output_tokens)} out`} />
          <Stat icon={IndianRupee} label="Model cost" value={cost(data.ai.cost_inr)} note={`${runName.toLowerCase()} · claim total ${cost(data.claim.cost_inr)}`} />
          <Stat icon={Layers} label="Jobs" value={num(data.jobs.length)} note={`${data.jobs.filter((j: any) => j.status === 'failed').length} failed`} />
        </div>

        {/* ---- waterfall ---- */}
        <section className="card p-4 mt-4">
          <div className="flex items-baseline justify-between mb-3">
            <h3 className="text-[14px] font-semibold">Step timeline</h3>
            <span className="text-[11.5px] text-ink-3">{runName} · bar starts when the step started, width is its duration</span>
          </div>
          <div className="space-y-[5px]">
            {data.steps.map((s: any) => {
              const off = offset(s)
              const left = off != null ? (off / totalSpan) * 100 : 0
              const width = off != null ? Math.max(0.6, ((s.latency_ms || 0) / totalSpan) * 100) : 0
              return (
                <div key={s.step} className="grid grid-cols-[130px_minmax(0,1fr)_86px_70px] items-center gap-3 text-[12px]">
                  <span className="text-ink-2 truncate">{label(s.step)}</span>
                  <div className="relative h-[14px] bg-paper-3 rounded">
                    {off != null && (
                      <div className={`absolute top-0 h-full rounded ${STATUS_TONE[s.status] || 'bg-ink-3'}`}
                        style={{ left: `${left}%`, width: `${width}%` }}
                        title={`${label(s.step)} · ${s.status} · ${ms(s.latency_ms)} · started +${ms(off)}${s.attempts > 1 ? ` · ${s.attempts} attempts` : ''}`} />
                    )}
                  </div>
                  <span className="font-mono text-[11.5px] text-right tabular-nums">{['pending', 'not_run'].includes(s.status) ? '—' : ms(s.latency_ms)}</span>
                  <span className="font-mono text-[11px] text-ink-3 text-right tabular-nums">{s.cost_inr ? cost(s.cost_inr) : ''}</span>
                </div>
              )
            })}
          </div>
          <div className="flex gap-4 mt-3 text-[11px] text-ink-3">
            {[['done', 'Done'], ['needs_officer', 'Needs officer'], ['failed', 'Failed'], ['running', 'Running']].map(([k, l]) => (
              <span key={k} className="flex items-center gap-1.5"><span className={`w-[10px] h-[8px] ${STATUS_TONE[k]}`} />{l}</span>
            ))}
            <span className="ml-auto font-mono">0 → {ms(totalSpan)}</span>
          </div>
        </section>

        {/* ---- step by step ---- */}
        <section className="card mt-4 overflow-hidden">
          <div className="flex items-baseline justify-between px-4 pt-4 mb-3">
            <h3 className="text-[14px] font-semibold">Step by step</h3>
            <div className="flex gap-2">
              <button className="btn btn-ghost !h-[26px] text-[12px]" onClick={() => setOpen(new Set(['__all']))}>Expand all</button>
              <button className="btn btn-ghost !h-[26px] text-[12px]" onClick={() => setOpen(new Set())}>Collapse all</button>
              <button className="btn !h-[26px] text-[12px]" disabled={busy} onClick={() => retry()} title={busy ? 'Already processing' : 'Read every page again with the model and re-assess'}>
                <RotateCcw size={12} />Re-run
              </button>
            </div>
          </div>
          {noEvents ? (
            <div className="mx-4 rounded-lg border border-ledger/20 bg-ledger-soft px-4 py-3 text-[12.5px] text-ink-2 mb-4 flex items-center gap-4">
              <span>This claim was processed before detailed logging was switched on, so only step timings are shown. Re-running the pipeline reads every page again and records every event.</span>
              <button className="btn shrink-0" onClick={() => retry()}><RotateCcw size={13} />Re-run with logging</button>
            </div>
          ) : (
            <div className="mb-3 px-4">
              <KindFilter kinds={KINDS} {...f} />
            </div>
          )}

          <ol className="border-t hair">
            {groups.map((g, i) => {
              const evs = g.events.filter(f.keep)
              const s = g.step
              const exp = isOpen(g.key)
              return (
                <li key={g.key} className="border-b hair">
                  <button type="button" onClick={() => flip(g.key)} className="w-full grid grid-cols-[24px_18px_minmax(0,1fr)_auto] items-baseline gap-3 px-4 py-3 text-left hover:bg-paper-2">
                    <span className="font-mono text-[11px] text-ink-4 text-right">{String(i + 1).padStart(2, '0')}</span>
                    <ChevronRight size={13} className={`self-center text-ink-3 transition-transform ${exp ? 'rotate-90' : ''}`} />
                    <span className="min-w-0">
                      <span className="text-[13.5px] font-medium">{label(g.key)}</span>
                      {s?.detail && <span className="text-[12.5px] text-ink-2"> — {s.detail}</span>}
                      {s?.error && <span className="text-[12.5px] text-signal"> — {s.error}</span>}
                    </span>
                    <span className="flex items-baseline gap-4 text-[11.5px] text-ink-3 font-mono tabular-nums">
                      {s?.attempts > 1 && <span className="text-ochre">{s.attempts} attempts</span>}
                      {s?.ai?.calls ? <span>{s.ai.calls} call{s.ai.calls > 1 ? 's' : ''}</span> : null}
                      <span>{g.events.length} event{g.events.length === 1 ? '' : 's'}</span>
                      {s && <span className="w-[64px] text-right text-ink-2">{ms(s.latency_ms)}</span>}
                      {s && <span className="w-[104px] text-right"><Pill tone={s.status === 'failed' ? 'bad' : s.status === 'needs_officer' ? 'warn' : s.status === 'done' ? 'good' : s.status === 'running' ? 'blue' : 'neutral'}>{s.status.replace('_', ' ')}</Pill></span>}
                    </span>
                  </button>
                  {exp && evs.length > 0 && (
                    <ul className="pb-3 pl-[58px] pr-4">
                      {evs.map(e => <EventRow key={e.id} e={e} />)}
                    </ul>
                  )}
                  {exp && g.events.length > 0 && evs.length === 0 && (
                    <div className="pb-2 pl-[54px] text-[12px] text-ink-4 ">All events hidden by the filters.</div>
                  )}
                </li>
              )
            })}
          </ol>
        </section>

        {/* ---- jobs ---- */}
        {data.jobs.length > 0 && (
          <section className="card mt-5 mb-8 overflow-hidden">
            <div className="card-head">
              <h3 className="card-title">Jobs in {runName.toLowerCase()}</h3>
              <span className="text-[12.5px] text-ink-3">{data.jobs.length} job{data.jobs.length === 1 ? '' : 's'}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="tbl text-[13px]">
                <thead>
                  <tr>
                    <th>Job</th><th>Kind</th><th>Status</th><th>Queued at</th>
                    <th className="text-right">Wait</th><th className="text-right">Run time</th><th className="text-right">Attempts</th><th>Error</th>
                  </tr>
                </thead>
                <tbody>
                  {data.jobs.map((j: any) => (
                    <tr key={j.id}>
                      <td><Link to={`/logs/jobs/${j.id}`} className="font-mono text-ledger hover:underline">#{j.id}</Link></td>
                      <td><Mono>{j.kind}</Mono></td>
                      <td><Pill tone={j.status === 'failed' ? 'bad' : j.status === 'done' ? 'good' : j.status === 'running' ? 'blue' : 'neutral'}>{j.status}</Pill></td>
                      <td className="font-mono text-ink-3">{j.created_at && clock(j.created_at)}</td>
                      <td className="text-right font-mono text-ink-3">{ms(j.wait_ms)}</td>
                      <td className="text-right font-mono">{ms(j.duration_ms)}</td>
                      <td className="text-right font-mono text-ink-3">{Math.min(j.attempts, j.max_attempts)} of {j.max_attempts}</td>
                      <td className="text-signal truncate max-w-[260px]">{j.error || <span className="text-ink-4">—</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
        {groups.length === 0 && <Empty title="Nothing has run yet" />}
      </div>
    </div>
  )
}

const TRIGGER = (r: any) => r.trigger === 'received' ? 'First processing'
  : `Re-run${r.from_step ? ` from ${label(r.from_step)}` : ' of the failed steps'}${r.by ? ` by ${String(r.by).split('@')[0]}` : ''}`
const RUN_TONE: Record<string, 'good' | 'bad' | 'blue' | 'neutral'> = { done: 'good', failed: 'bad', running: 'blue', queued: 'neutral' }
const when = (r: any) => r.started_at || r.queued_at
const whenText = (r: any) => when(r) ? `${toDate(when(r)).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} ${clock(when(r))}` : 'queued'

/** Pick which processing run of the claim to look at. Each re-run keeps its own log; the latest is shown by default. */
function RunPicker({ runs, cur, onPick }: { runs: any[]; cur: any; onPick: (n: number) => void }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('mousedown', close); window.addEventListener('keydown', esc)
    return () => { window.removeEventListener('mousedown', close); window.removeEventListener('keydown', esc) }
  }, [open])
  const last = runs[runs.length - 1].n
  return (
    <div className="card mb-4 px-4 py-3 flex flex-wrap items-center gap-3">
      <History size={15} className="text-ink-3" />
      <span className="text-[13px] font-medium">Processing runs</span>
      <span className="text-[12px] text-ink-3">{runs.length === 1 ? 'Processed once' : `Processed ${runs.length} times · each run keeps its own log`}</span>
      <span className="text-[12px] text-ink-3 hidden md:inline">· {TRIGGER(cur)}</span>
      <div ref={ref} className="relative ml-auto">
        <button type="button" onClick={() => setOpen(!open)} aria-haspopup="listbox" aria-expanded={open} disabled={runs.length < 2}
          className={`btn !font-normal !text-[13px] ${open ? '!border-ledger' : ''}`}>
          <span className="font-medium text-ink">Run {cur.n}</span>
          {cur.latest && <span className="text-ledger text-[12px]">latest</span>}
          <span className="text-ink-3 text-[12px]">· {whenText(cur)}</span>
          {runs.length > 1 && <ChevronDown size={13} className={`text-ink-4 transition-transform ${open ? 'rotate-180' : ''}`} />}
        </button>
        {open && (
          <ul role="listbox" className="absolute right-0 top-full mt-1.5 z-30 w-[460px] max-h-[360px] overflow-y-auto card !shadow-lg py-1">
            {[...runs].reverse().map(r => (
              <li key={r.n}>
                <button type="button" role="option" aria-selected={r.n === cur.n} onClick={() => { onPick(r.n); setOpen(false) }}
                  className={`w-full grid grid-cols-[18px_minmax(0,1fr)_auto] gap-2.5 items-start px-3 py-2 text-left hover:bg-paper-2 ${r.n === cur.n ? 'bg-ledger-soft/60' : ''}`}>
                  <span className="pt-0.5">{r.n === cur.n && <Check size={14} className="text-ledger" />}</span>
                  <span className="min-w-0">
                    <span className="block text-[13px] font-medium">Run {r.n}{r.n === last && <span className="ml-1.5 text-ledger text-[11.5px] font-normal">latest</span>}</span>
                    <span className="block text-[11.5px] text-ink-3 truncate">{TRIGGER(r)}</span>
                    <span className="block text-[11.5px] text-ink-4 font-mono">
                      {whenText(r)}{r.duration_ms != null && ` · ${ms(r.duration_ms)}`} · {r.events} events{r.cost_inr ? ` · ${cost(r.cost_inr)}` : ''}
                    </span>
                  </span>
                  <span className="flex flex-col items-end gap-1">
                    <Pill tone={RUN_TONE[r.status] || 'neutral'}>{r.status}</Pill>
                    {r.errors > 0 && <span className="text-[11px] text-signal">{r.errors} error{r.errors > 1 ? 's' : ''}</span>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
