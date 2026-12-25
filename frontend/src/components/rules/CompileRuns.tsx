import { Fragment, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, Check, ChevronRight, CircleDashed, FileText, Loader2, MinusCircle, RotateCcw, Rocket, Trash2, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { DateRangeSelect, presetRange, rangeParams, type Range } from '../LogKit'
import { RULE_LABELS, ago, clock, cost, ms, toDate } from '../../lib/format'
import { EventRow, type LogEvent } from '../EventList'
import { CountBadge, DecisionMark, Empty, Money, Mono } from '../ui'
import { Chips, MiniSteps, RunPill, planName } from './shared'

const LIVE = (s: string) => s === 'queued' || s === 'running'

export default function CompileRuns({ names, runId, setRunId }: { names: Record<string, string>; runId: string | null; setRunId: (id: string | null) => void }) {
  const [range, setRange] = useState<Range>(() => presetRange('7d'))
  const { data: runs } = useApi<any[]>(`/api/policies/runs?${new URLSearchParams(rangeParams(range))}`, { poll: 2500 })
  const groups = useMemo(() => {
    const g: { id: string; at: string; runs: any[] }[] = []
    for (const r of runs || []) {
      const last = g[g.length - 1]
      if (last && last.id === r.group_id) last.runs.push(r)
      else g.push({ id: r.group_id, at: r.created_at, runs: [r] })
    }
    return g
  }, [runs])
  const [filter, setFilter] = useState<string>('all')


  if (runId) return (
    <div className="space-y-4">
      <button type="button" onClick={() => setRunId(null)} className="inline-flex items-center gap-1.5 text-[13px] text-ink-3 hover:text-ink">
        <ArrowLeft size={15} />All compile runs
      </button>
      <RunDetail id={runId} names={names} />
    </div>
  )

  const counts: Record<string, number> = {}
  for (const r of runs || []) counts[r.status] = (counts[r.status] || 0) + 1
  const FILTERS = [['all', 'All'], ['review', 'To review'], ['running', 'Running'], ['published', 'Published'], ['failed', 'Failed'], ['unchanged', 'No change']]
    .filter(([k]) => k === 'all' || counts[k] || (k === 'running' && counts.queued))
  const keep = (r: any) => filter === 'all' || r.status === filter || (filter === 'running' && r.status === 'queued')

  return (
    <section className="card overflow-hidden">
      <div className="card-head flex-wrap">
        <h3 className="card-title">All runs <span className="text-ink-3 font-normal text-[13px]">· {runs?.length ?? 0}</span></h3>
        <DateRangeSelect value={range} onChange={setRange} label="Started" />
        <div className="flex flex-wrap gap-1">
          {FILTERS.map(([k, l]) => (
            <button key={k} type="button" onClick={() => setFilter(k)}
              className={`h-7 px-2.5 rounded-lg text-[12.5px] transition-colors ${filter === k ? 'bg-ledger-soft text-ledger-2 font-medium' : 'text-ink-3 hover:bg-paper-2 hover:text-ink'}`}>
              {l}{k !== 'all' && <CountBadge n={k === 'running' ? (counts.running || 0) + (counts.queued || 0) : counts[k]} active={filter === k} color={({ review: 'amber', running: 'blue', published: 'green', failed: 'red', unchanged: 'grey' } as const)[k as 'review']} />}
            </button>
          ))}
        </div>
      </div>
      {runs && runs.length === 0 ? (
        <Empty title={range.preset === 'all' ? 'No compile runs yet' : 'No compile runs in this date range'}>
          {range.preset === 'all' ? 'Open the policy library, then compile one document or all of them.' : 'Pick a longer range to see older runs.'}</Empty>
      ) : <div className="overflow-x-auto">
        <table className="tbl text-[13px] min-w-[960px]">
          <thead>
            <tr>
              <th>Plan</th><th>Document</th><th>Compiler</th><th>Pipeline</th><th>Status</th><th>Result</th><th>Started</th><th className="text-right">Took</th><th />
            </tr>
          </thead>
          <tbody>
            {groups.map(g => {
              const rows = g.runs.filter(keep)
              if (!rows.length) return null
              return (
                <Fragment key={g.id}>
                  <tr>
                    <td colSpan={9} className="!bg-paper-2 !py-1.5">
                      <span className="section-label">{g.runs.length > 1 ? `Batch of ${g.runs.length}` : 'Single run'}</span>
                      <span className="ml-2 text-[11.5px] text-ink-4">{ago(g.at)} · by {g.runs[0].created_by}</span>
                    </td>
                  </tr>
                  {rows.map(r => (
                    <tr key={r.id} onClick={() => setRunId(r.id)} className="cursor-pointer group">
                      <td className="group-hover:!bg-paper-2"><span className="font-medium">{planName(r.plan, names)}</span></td>
                      <td className="group-hover:!bg-paper-2 max-w-[240px]"><span className="font-mono text-[12px] text-ink-3 mr-1.5">v{r.document?.doc_version}</span><span className="text-ink-2 truncate">{r.document?.filename}</span></td>
                      <td className="group-hover:!bg-paper-2 text-ink-2">{r.compiler ? (r.compiler === 'llm' ? 'Model' : 'Pattern') : '—'}<span className="text-ink-4 text-[11.5px]"> · {r.mode}</span></td>
                      <td className="group-hover:!bg-paper-2"><MiniSteps steps={r.steps} /></td>
                      <td className="group-hover:!bg-paper-2"><RunPill s={r.status} /></td>
                      <td className="group-hover:!bg-paper-2">
                        <div className="font-mono text-[12px] text-ink-2">{r.draft || r.base || '—'}</div>
                        {r.summary && <div className="text-[11.5px] text-ink-3">{r.summary.added + r.summary.changed + r.summary.removed
                          ? `${r.summary.added} added · ${r.summary.changed} changed · ${r.summary.removed} removed`
                          : 'same rules as live'}{r.replay ? ` · ${r.replay.changed}/${r.replay.claims} claims change` : ''}</div>}
                        {r.error && <div className="text-[11.5px] text-signal truncate max-w-[260px]">{r.error}</div>}
                      </td>
                      <td className="group-hover:!bg-paper-2 text-ink-3 whitespace-nowrap">{r.started_at ? clock(r.started_at) : 'waiting'}</td>
                      <td className="group-hover:!bg-paper-2 text-right font-mono text-ink-3">{r.started_at && r.finished_at ? ms(+toDate(r.finished_at) - +toDate(r.started_at)) : '—'}</td>
                      <td className="group-hover:!bg-paper-2 text-right"><ChevronRight size={15} className="inline text-ink-4 group-hover:text-ledger" /></td>
                    </tr>
                  ))}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>}
    </section>
  )
}

function StepIcon({ s }: { s: string }) {
  if (s === 'done') return <span className="w-7 h-7 rounded-full bg-good text-paper grid place-items-center"><Check size={14} strokeWidth={2.6} /></span>
  if (s === 'running') return <span className="w-7 h-7 rounded-full bg-info text-paper grid place-items-center"><Loader2 size={14} className="animate-spin" /></span>
  if (s === 'failed') return <span className="w-7 h-7 rounded-full bg-signal text-paper grid place-items-center"><X size={14} strokeWidth={2.6} /></span>
  if (s === 'skipped') return <span className="w-7 h-7 rounded-full bg-paper-3 text-ink-4 border hair grid place-items-center"><MinusCircle size={14} /></span>
  return <span className="w-7 h-7 rounded-full bg-paper text-ink-4 border hair grid place-items-center"><CircleDashed size={14} /></span>
}

function RunDetail({ id, names }: { id: string; names: Record<string, string> }) {
  const { data: r, reload } = useApi<any>(`/api/policies/runs/${id}`, { poll: 1500, until: d => !LIVE(d.status) })
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [step, setStep] = useState<string | null>(null)
  if (!r) return <div className="card p-8 text-ink-3 text-[13px]">Loading run…</div>
  const res = r.result || {}
  const d = res.diff
  const t0 = r.events?.[0] ? +toDate(r.events[0].at) : undefined
  const events: LogEvent[] = (r.events || []).filter((e: LogEvent) => !step || e.step === step)

  async function act(kind: 'publish' | 'discard' | 'retry') {
    if (kind === 'publish' && !confirm(`Publish ${r.draft}? It becomes the live rule version from its in-force date.`)) return
    if (kind === 'discard' && !confirm('Discard this draft? The draft version file is deleted.')) return
    setBusy(kind); setErr(null)
    try { await api(`/api/policies/runs/${id}/${kind}`, { method: 'POST' }); reload() } catch (e: any) { setErr(e.message) } finally { setBusy(null) }
  }

  return (
    <div className="min-w-0 space-y-6">
      {/* ---- header ---- */}
      <div className="card overflow-hidden">
        <div className="px-6 py-5 flex flex-col md:flex-row md:items-start gap-4 border-b hair bg-gradient-to-b from-paper-2 to-paper">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-[21px] font-semibold tracking-[-0.02em]">{planName(r.plan, names)}</h2>
              <RunPill s={r.status} />
              <span className="text-[12px] text-ink-3 font-mono">{r.mode} mode{res.compiler ? ` · ${res.compiler === 'llm' ? 'model' : 'pattern'} compiler` : ''}</span>
            </div>
            {r.document && (
              <a href={`/api/policies/documents/${r.document.id}/file`} target="_blank" rel="noreferrer" className="mt-1.5 inline-flex items-center gap-1.5 text-[13px] text-ink-2 hover:text-ledger">
                <FileText size={14} className="text-ink-3" />{r.document.filename} <span className="text-ink-3">· document v{r.document.doc_version}</span>
              </a>
            )}
            <div className="mt-1 text-[12px] text-ink-3">Started by {r.created_by} · {r.started_at ? clock(r.started_at) : 'waiting for a worker'}{r.finished_at && r.started_at ? ` · took ${ms(+toDate(r.finished_at) - +toDate(r.started_at))}` : ''}</div>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            {r.status === 'review' && <button type="button" className="btn btn-primary" disabled={!!busy} onClick={() => act('publish')}><Rocket size={14} />Publish {res.version}</button>}
            {['review', 'failed', 'unchanged'].includes(r.status) && <button type="button" className="btn" disabled={!!busy} onClick={() => act('discard')}><Trash2 size={14} />Discard</button>}
            {!LIVE(r.status) && <button type="button" className="btn" disabled={!!busy} onClick={() => act('retry')}><RotateCcw size={14} />Run again</button>}
          </div>
        </div>
        {err && <div className="px-6 py-2.5 text-[13px] text-signal bg-signal-soft border-b hair">{err}</div>}
        {r.error && <div className="px-6 py-3 text-[13px] text-signal bg-signal-soft border-b hair flex gap-2"><AlertTriangle size={15} className="shrink-0 mt-0.5" />{r.error}</div>}

        {/* ---- pipeline ---- */}
        <ol className="px-4 sm:px-6 py-5 grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-8 gap-y-5">
          {r.steps.map((s: any, i: number) => (
            <li key={s.key} className="relative">
              {i < r.steps.length - 1 && <span className={`hidden xl:block absolute top-3.5 left-[calc(50%+18px)] right-[calc(-50%+18px)] h-px ${s.status === 'done' ? 'bg-good/50' : 'bg-[var(--color-rule)]'}`} />}
              <button type="button" onClick={() => setStep(step === s.key ? null : s.key)} title="Show this step's log"
                className={`w-full flex flex-col items-center text-center px-1 rounded-lg py-1 ${step === s.key ? 'bg-paper-3' : 'hover:bg-paper-2'}`}>
                <StepIcon s={s.status} />
                <span className="mt-2 text-[12px] font-medium leading-tight">{s.label}</span>
                <span className="mt-0.5 font-mono text-[11px] text-ink-3">{s.ms != null ? ms(s.ms) : s.status}</span>
              </button>
            </li>
          ))}
        </ol>
      </div>

      {/* ---- outcome ---- */}
      {(d || res.replay) && (
        <div className="grid sm:grid-cols-3 gap-4">
          <div className="card px-5 py-4">
            <div className="kicker">Compared with</div>
            <div className="mt-1 font-mono text-[14px] font-medium">{res.base || 'nothing live'}</div>
            <div className="text-[12px] text-ink-3 mt-1">{res.draft ? <>draft <Mono>{res.draft}</Mono></> : 'no draft written'}</div>
          </div>
          <div className="card px-5 py-4">
            <div className="kicker">Rule changes</div>
            <div className="mt-1 text-[26px] font-semibold tracking-[-0.02em]">{d ? d.added.length + d.changed.length + d.removed.length : '—'}</div>
            {d && <div className="text-[12px] text-ink-3">{d.added.length} added · {d.changed.length} changed · {d.removed.length} removed · {d.unchanged} same</div>}
          </div>
          <div className="card px-5 py-4">
            <div className="kicker">Replay impact</div>
            {res.replay ? <>
              <div className="mt-1 text-[26px] font-semibold tracking-[-0.02em]">{res.replay.changed}<span className="text-[14px] font-normal text-ink-3"> of {res.replay.claims} claims</span></div>
              <div className="text-[12px] text-ink-3">net <Money v={res.replay.total_delta} sign /></div>
            </> : <div className="mt-1 text-[13px] text-ink-3">{r.status === 'unchanged' ? 'Not needed: rules identical' : 'Not run yet'}</div>}
          </div>
        </div>
      )}

      {d && d.has_changes && (
        <section className="card overflow-hidden">
          <div className="card-head"><h3 className="card-title">What changes</h3><span className="text-[12.5px] text-ink-3">draft vs live</span></div>
          <ul className="divide-y divide-[var(--color-rule)]">
            {d.changed.map((c: any) => (
              <li key={c.key} className="px-6 py-4">
                <div className="flex flex-wrap items-baseline gap-2"><span className="pill bg-ochre-soft text-ochre border-ochre/20">changed</span>
                  <span className="text-[14px] font-semibold">{RULE_LABELS[c.new.id] || RULE_LABELS[c.use] || c.use}</span><span className="font-mono text-[11.5px] text-ink-3">§{c.clause} · {c.fields.join(', ')}</span></div>
                <div className="mt-2.5 grid md:grid-cols-2 gap-3">
                  <div className="rounded-xl border hair bg-signal-soft/40 p-3"><div className="section-label mb-1.5">Live</div><Chips r={c.old} /></div>
                  <div className="rounded-xl border hair bg-good-soft/50 p-3"><div className="section-label mb-1.5">Draft</div><Chips r={c.new} /></div>
                </div>
              </li>
            ))}
            {d.added.map((x: any, i: number) => (
              <li key={`a${i}`} className="px-6 py-4"><div className="flex flex-wrap items-baseline gap-2 mb-2"><span className="pill bg-good-soft text-good border-good/15">added</span><span className="text-[14px] font-semibold">{RULE_LABELS[x.id] || RULE_LABELS[x.use] || x.use}</span><span className="font-mono text-[11.5px] text-ink-3">§{x.clause}</span></div><Chips r={x} /></li>
            ))}
            {d.removed.map((x: any, i: number) => (
              <li key={`r${i}`} className="px-6 py-4"><div className="flex flex-wrap items-baseline gap-2 mb-2"><span className="pill bg-signal-soft text-signal border-signal/15">removed</span><span className="text-[14px] font-semibold">{RULE_LABELS[x.id] || RULE_LABELS[x.use] || x.use}</span><span className="font-mono text-[11.5px] text-ink-3">§{x.clause}</span></div><Chips r={x} /></li>
            ))}
          </ul>
          {res.replay?.rows?.length > 0 && (
            <div className="border-t hair px-6 py-4">
              <div className="section-label mb-2">Claims that would change</div>
              <ul className="grid md:grid-cols-2 gap-x-6">
                {res.replay.rows.map((x: any) => (
                  <li key={x.claim_pk} className="py-1.5 flex items-center justify-between gap-3 text-[12.5px] border-b hair">
                    <Link to={`/claims/${x.claim_pk}`} className="font-mono text-ledger hover:underline">{x.claim_id}</Link>
                    <span className="text-ink-3"><Money v={x.old.payable} /> → <Money v={x.new.payable} className="text-ink" /> <Money v={x.delta} sign className={x.delta < 0 ? 'text-signal' : 'text-good'} /></span>
                    {x.old.decision !== x.new.decision && <DecisionMark d={x.new.decision} />}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {(res.warnings?.length > 0 || res.errors?.length > 0) && (
        <section className="card p-5 space-y-1.5">
          {(res.errors || []).map((w: string, i: number) => <div key={`e${i}`} className="text-[13px] text-signal flex gap-2"><X size={14} className="mt-0.5 shrink-0" />{w}</div>)}
          {(res.warnings || []).map((w: string, i: number) => <div key={`w${i}`} className="text-[13px] text-ochre flex gap-2"><AlertTriangle size={14} className="mt-0.5 shrink-0" />{w}</div>)}
        </section>
      )}

      {/* ---- full log ---- */}
      <section className="card overflow-hidden">
        <div className="card-head">
          <h3 className="card-title">Step-by-step log</h3>
          <div className="flex items-center gap-3 text-[12.5px] text-ink-3">
            {res.model?.cost_inr ? <span>model cost {cost(res.model.cost_inr)}</span> : null}
            {step ? <button type="button" onClick={() => setStep(null)} className="text-ledger hover:underline">showing {r.steps.find((s: any) => s.key === step)?.label} · show all</button> : <span>{r.events?.length || 0} events · click a step above to filter</span>}
          </div>
        </div>
        <ul className="px-5 py-2">
          {events.map(e => <EventRow key={e.id} e={e} t0={t0} showStep />)}
          {events.length === 0 && <li className="py-6 text-center text-[13px] text-ink-3">{LIVE(r.status) ? 'Waiting for the first event…' : 'No events for this step.'}</li>}
        </ul>
      </section>
    </div>
  )
}
