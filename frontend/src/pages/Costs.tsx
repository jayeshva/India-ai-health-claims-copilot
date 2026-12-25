import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowUp, ChevronRight, Cpu, Download, FileText, IndianRupee, Layers, Receipt, TriangleAlert } from 'lucide-react'
import { useApi } from '../lib/api'
import { STEP_LABELS, cost, dateFmt, ms, num } from '../lib/format'
import { Kpi } from '../components/Kpi'
import { DateRangeSelect, SearchBox, presetRange, rangeParams, type Range } from '../components/LogKit'
import { CountBadge, Empty, PageHeader } from '../components/ui'

const TASKS: Record<string, string> = { read_page: 'Read pages', label_item: 'Label bill lines', officer_chat: 'Officer chat' }
const SOURCES: [string, string][] = [['', 'All sources'], ['upload,dataset,eval_hook', 'Live claims'], ['eval_run', 'Evaluation runs']]
const SRC_LABEL: Record<string, string> = { upload: 'Uploaded', dataset: 'Development pack', eval_hook: 'Eval hook', eval_run: 'Evaluation run', deleted: 'Deleted claim', none: 'Not linked' }
type SortKey = 'cost_inr' | 'calls' | 'input_tokens' | 'received_at'

function Share({ v, max }: { v: number; max: number }) {
  return <div className="h-1.5 rounded-full bg-paper-3 overflow-hidden w-full"><div className="h-full bg-ledger rounded-full" style={{ width: `${max ? Math.max(2, (v / max) * 100) : 0}%` }} /></div>
}

/** Daily spend: one series, one hue, labelled axis, tooltip on each bar. */
function DayBars({ days }: { days: { day: string; cost_inr: number }[] }) {
  const [hover, setHover] = useState<number | null>(null)
  if (!days.length) return <div className="h-[150px] grid place-items-center text-[13px] text-ink-3">No model calls in this range.</div>
  const max = Math.max(...days.map(d => d.cost_inr), 0.0001)
  return (
    <div>
      <div className="relative h-[150px] flex items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
        <span className="absolute left-0 top-0 text-[11px] text-ink-4 num">{cost(max)}</span>
        <span className="absolute left-0 right-0 top-[7px] border-t border-dashed hair" />
        {days.map((d, i) => (
          <div key={d.day} className="relative flex-1 h-full flex items-end" onMouseEnter={() => setHover(i)}>
            <div className={`w-full rounded-t-[4px] ${hover === i ? 'bg-ledger-2' : 'bg-ledger'}`} style={{ height: `${Math.max(2, (d.cost_inr / max) * 100)}%` }} />
            {hover === i && (
              <div className="absolute bottom-full mb-1.5 left-1/2 -translate-x-1/2 z-10 whitespace-nowrap rounded-[4px] bg-ink text-white px-2 py-1 text-[11.5px] num shadow">
                {new Date(d.day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} · {cost(d.cost_inr)}
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-ink-4">
        <span>{new Date(days[0].day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>
        <span>{new Date(days[days.length - 1].day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>
      </div>
    </div>
  )
}

const VIEWS: [string, string, string][] = [
  ['all', 'All claims', 'Every claim with model calls in the range'],
  ['top', 'Top 10 by cost', 'The ten most expensive claims'],
  ['failed', 'With failed calls', 'Claims where at least one model call failed'],
  ['above_avg', 'Above average cost', 'Claims that cost more than the average claim in this range'],
  ['deleted', 'Deleted claims', 'Model calls for claims that were deleted since; their spend is kept'],
  ['unlinked', 'Not linked to a claim', 'Model calls never tied to a claim, e.g. policy compiles and embeddings'],
]

export default function Costs() {
  const [range, setRange] = useState<Range>(() => presetRange('7d'))
  const [view, setView] = useState<string>('all')
  const [source, setSource] = useState('')
  const [q, setQ] = useState('')
  const [sort, setSort] = useState<{ k: SortKey; desc: boolean }>({ k: 'cost_inr', desc: true })
  const [open, setOpen] = useState<string | null>(null)
  const [limit, setLimit] = useState(50)
  const filters = { ...rangeParams(range), ...(source ? { source } : {}), view, ...(q.trim() ? { q: q.trim() } : {}), sort: sort.k, desc: String(sort.desc) }
  const params = new URLSearchParams(filters).toString()
  const { data: d, loading } = useApi<any>(`/api/costs?${params}&limit=${limit}`)
  const t = d?.totals
  const rows: any[] = d?.claims || []
  const total: number = d?.claims_total ?? 0
  const counts = d?.claims_counts || {}
  const reset = () => setLimit(50)
  const maxClaim = rows.reduce((m: number, c: any) => Math.max(m, c.cost_inr), 0)
  const maxModel = Math.max(...(d?.by_model || []).map((m: any) => m.cost_inr), 0)

  const Th = ({ k, children, r = true }: { k: SortKey; children: string; r?: boolean }) => (
    <th className={r ? 'r' : ''}>
      <button type="button" onClick={() => { setSort(s => ({ k, desc: s.k === k ? !s.desc : true })); reset() }} className={`inline-flex items-center gap-1 hover:text-ink ${sort.k === k ? 'text-ink' : ''}`}>
        {children}{sort.k === k && (sort.desc ? <ArrowDown size={12} /> : <ArrowUp size={12} />)}
      </button>
    </th>
  )

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <PageHeader eyebrow="Admin" title="Model costs"
        sub="What the AI models cost, summed from every real model call: by claim, by model and task, and by day. Rules, fraud checks and the Starr sync cost nothing."
        actions={<a className="btn" href={`/api/costs/claims.csv?${params}`}><Download size={14} />Download CSV</a>} />

      <div className="flex flex-wrap items-center gap-2 mb-4">
        <DateRangeSelect value={range} onChange={r => { setRange(r); reset() }} label="Calls" />
        <div className="inline-flex rounded-[6px] border hair bg-paper p-0.5">
          {SOURCES.map(([v, l]) => (
            <button key={v} type="button" onClick={() => { setSource(v); reset() }}
              className={`h-7 px-2.5 rounded-[4px] text-[12.5px] ${source === v ? 'bg-ledger-soft text-ledger-2 font-medium' : 'text-ink-3 hover:text-ink'}`}>{l}</button>
          ))}
        </div>
        {loading && <span className="text-[12px] text-ink-3">Updating…</span>}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Kpi icon={IndianRupee} label="Total model spend" value={t ? cost(t.cost_inr) : '—'} note={t ? `${num(t.input_tokens + t.output_tokens)} tokens` : ' '} tone="info" />
        <Kpi icon={Receipt} label="Average per claim" value={t ? cost(t.avg_per_claim) : '—'} note={t ? `${t.claims} claims with model calls` : ' '} />
        <Kpi icon={Cpu} label="Model calls" value={t ? num(t.calls) : '—'} note={t ? `${t.failed} failed · avg ${ms(t.avg_latency_ms)}` : ' '} tone={t?.failed ? 'warn' : undefined} />
        <Kpi icon={TriangleAlert} label="Most expensive claim" value={t?.max_claim ? cost(t.max_claim.cost_inr) : '—'}
          note={t?.max_claim ? `${t.max_claim.claim_id} · ${t.max_claim.calls} calls` : ' '} to={t?.max_claim ? `/claims/${t.max_claim.claim_pk}` : undefined} />
      </div>

      <div className="mt-6 grid xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] gap-6 items-start">
        <section className="card overflow-hidden">
          <div className="card-head"><h3 className="card-title">Spend by day</h3><span className="text-[12px] text-ink-3">₹ per day</span></div>
          <div className="p-4">{d ? <DayBars days={d.by_day} /> : <div className="h-[150px]" />}</div>
          {d && d.by_source.length > 0 && (
            <div className="border-t hair px-4 py-3 flex flex-wrap gap-x-6 gap-y-1.5 text-[12.5px]">
              {d.by_source.map((s: any) => <span key={s.source} className="text-ink-3">{s.label} <span className="num text-ink font-medium">{cost(s.cost_inr)}</span></span>)}
            </div>
          )}
        </section>
        <section className="card overflow-hidden">
          <div className="card-head"><h3 className="card-title flex items-center gap-2"><Layers size={15} className="text-ink-3" />By model and task</h3></div>
          <table className="tbl [&_td]:align-middle">
            <thead><tr><th>Model</th><th className="r">Calls</th><th className="r">Tokens in / out</th><th className="r">Spend</th><th className="w-[90px]" /></tr></thead>
            <tbody>
              {(d?.by_model || []).map((m: any) => (
                <tr key={m.provider + m.model}>
                  <td><div className="font-mono text-[12px] text-ink">{m.model}</div><div className="text-[11.5px] text-ink-3">{m.provider}{m.failed ? ` · ${m.failed} failed` : ''}</div></td>
                  <td className="r num">{num(m.calls)}</td>
                  <td className="r num text-ink-3 text-[12px]">{num(m.input_tokens)} / {num(m.output_tokens)}</td>
                  <td className="r num font-medium">{cost(m.cost_inr)}</td>
                  <td><Share v={m.cost_inr} max={maxModel} /></td>
                </tr>
              ))}
              {d && !d.by_model.length && <tr><td colSpan={5} className="text-center text-ink-3 py-6">No model calls in this range.</td></tr>}
            </tbody>
          </table>
          {d && d.by_task.length > 0 && (
            <div className="border-t hair px-4 py-3 grid grid-cols-3 gap-3">
              {d.by_task.map((x: any) => (
                <div key={x.task}><div className="text-[11.5px] text-ink-3">{TASKS[x.task] || x.task}</div><div className="num text-[15px] font-semibold">{cost(x.cost_inr)}</div><div className="text-[11.5px] text-ink-4">{num(x.calls)} calls</div></div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="card overflow-hidden mt-6">
        <div className="card-head flex-wrap gap-y-2">
          <h3 className="card-title flex items-center gap-2"><FileText size={15} className="text-ink-3" />Cost of every claim</h3>
          <span className="text-[12px] text-ink-3">{total} {total === 1 ? 'claim' : 'claims'} · click a row for the breakdown</span>
          <SearchBox value={q} onChange={v => { setQ(v); reset() }} placeholder="Claim id or patient" className="ml-auto w-[240px]" />
        </div>
        <div className="px-4 py-2.5 border-b hair flex flex-wrap items-center gap-1.5">
          <span className="text-[12px] text-ink-3 mr-1">Show</span>
          {VIEWS.map(([v, l, note]) => (
            <button key={v} type="button" title={note} onClick={() => { setView(v); reset() }}
              className={`h-7 px-2.5 rounded-full border text-[12.5px] inline-flex items-center gap-1.5 ${view === v ? 'border-ledger/40 bg-ledger-soft text-ledger-2 font-medium' : 'hair text-ink-2 hover:bg-paper-2'}`}>
              {l}<CountBadge n={counts[v]} active={view === v} color={({ all: 'grey', top: 'teal', failed: 'red', above_avg: 'amber', deleted: 'grey', unlinked: 'blue' } as const)[v as 'all']} />
            </button>
          ))}
        </div>
        {!d ? <div className="p-6 text-[13px] text-ink-3">Loading…</div> : rows.length === 0 ? <Empty title={view === 'all' && !q ? 'No claims with model calls in this range' : 'No claims match these filters'} /> : (
          <div className="overflow-x-auto">
            <table className="tbl [&_td]:align-middle">
              <thead><tr>
                <th className="w-8" /><th>Claim</th><th>Source</th><Th k="received_at" r={false}>Received</Th>
                <Th k="calls">Calls</Th><Th k="input_tokens">Tokens in / out</Th><th className="r">Read pages</th><th className="r">Label lines</th>
                <Th k="cost_inr">Total</Th><th className="w-[110px]" />
              </tr></thead>
              <tbody>
                {rows.map((c: any) => {
                  const key = c.key || c.claim_pk || '_none'
                  const isOpen = open === key
                  return (
                    <Fragment key={key}>
                      <tr className="cursor-pointer group" onClick={() => setOpen(isOpen ? null : key)}>
                        <td className="group-hover:!bg-paper-2"><ChevronRight size={14} className={`text-ink-4 transition-transform ${isOpen ? 'rotate-90' : ''}`} /></td>
                        <td className="group-hover:!bg-paper-2">
                          {c.claim_pk ? <><div className="font-mono text-[12.5px] text-ledger">{c.claim_id}</div><div className="text-[12px] text-ink-3 truncate max-w-[200px]">{c.patient || '—'}</div></>
                            : c.source === 'deleted' ? <><div className="font-mono text-[12.5px] text-ink-2">{c.claim_id || 'Unknown ID'}</div><div className="text-[12px] text-ink-3">Claim deleted</div></>
                            : <span className="text-ink-3">Not linked to a claim</span>}
                        </td>
                        <td className="group-hover:!bg-paper-2 text-[12.5px] text-ink-2">{SRC_LABEL[c.source] || c.source}</td>
                        <td className="group-hover:!bg-paper-2 text-[12.5px] text-ink-3 whitespace-nowrap">{c.received_at ? dateFmt(c.received_at) : '—'}</td>
                        <td className="group-hover:!bg-paper-2 r num">{c.calls}{c.failed ? <span className="text-signal text-[11.5px]"> ({c.failed} failed)</span> : ''}</td>
                        <td className="group-hover:!bg-paper-2 r num text-[12px] text-ink-3">{num(c.input_tokens)} / {num(c.output_tokens)}</td>
                        <td className="group-hover:!bg-paper-2 r num text-ink-2">{cost(c.by_task.read_page || 0)}</td>
                        <td className="group-hover:!bg-paper-2 r num text-ink-2">{cost(c.by_task.label_item || 0)}</td>
                        <td className="group-hover:!bg-paper-2 r num font-semibold">{cost(c.cost_inr)}</td>
                        <td className="group-hover:!bg-paper-2"><Share v={c.cost_inr} max={maxClaim} /></td>
                      </tr>
                      {isOpen && (
                        <tr><td colSpan={10} className="!bg-paper-2 !p-0">
                          <div className="px-12 py-4 grid md:grid-cols-3 gap-6 text-[12.5px]">
                            <div>
                              <div className="section-label mb-1.5">By processing step</div>
                              <dl className="space-y-1">{Object.entries(c.by_step).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]: any) => (
                                <div key={k} className="flex justify-between gap-4"><dt className="text-ink-3">{STEP_LABELS[k] || k}</dt><dd className="num text-ink">{cost(v)}</dd></div>))}</dl>
                            </div>
                            <div>
                              <div className="section-label mb-1.5">By task</div>
                              <dl className="space-y-1">{Object.entries(c.by_task).map(([k, v]: any) => (
                                <div key={k} className="flex justify-between gap-4"><dt className="text-ink-3">{TASKS[k] || k}</dt><dd className="num text-ink">{cost(v)}</dd></div>))}</dl>
                            </div>
                            <div className="space-y-1.5">
                              <div className="section-label">Models</div>
                              {c.models.map((m: string) => <div key={m} className="font-mono text-[11.5px] text-ink-2">{m}</div>)}
                              <div className="text-ink-3">Average call {ms(c.avg_latency_ms)}</div>
                              {c.claim_pk && <Link to={`/claims/${c.claim_pk}?tab=log`} className="inline-block mt-1 text-ledger hover:underline">Open the claim's processing log →</Link>}
                            </div>
                          </div>
                        </td></tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {total > rows.length && <button type="button" disabled={loading} onClick={() => setLimit(l => l + 50)} className="block w-full border-t hair px-4 py-2.5 text-[13px] text-ledger hover:bg-paper-2">{loading ? 'Loading…' : `Show ${Math.min(50, total - rows.length)} more of ${total - rows.length}`}</button>}
      </section>
    </div>
  )
}
