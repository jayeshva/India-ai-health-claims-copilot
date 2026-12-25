import { useState } from 'react'
import { DateRangeSelect, presetRange, rangeParams, type Range } from '../../components/LogKit'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Check, GitCompare, Play, Trash2, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { ago, timeFmt } from '../../lib/format'
import { Bar, Empty, PageHeader, Pill } from '../../components/ui'
import PackNotice from '../../components/PackNotice'
import { ScoreChip } from './Parts'
import { RunForm } from './RunForm'
import { RunDetail } from './RunDetail'
import { Compare } from './Compare'

export default function Evals() {
  const { runId } = useParams()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const vs = params.get('vs')
  const [compare, setCompare] = useState<string[]>([])
  const [range, setRange] = useState<Range>(() => presetRange('7d'))
  const { data: runs, reload } = useApi<any[]>(`/api/evals/runs?${new URLSearchParams(rangeParams(range))}`, { poll: 3000, until: rs => !rs.some(r => r.status === 'running') })
  const selected = runId || runs?.[0]?.id
  const [showForm, setShowForm] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const formOpen = showForm || (runs !== null && runs.length === 0)

  async function remove(ids: string[]) {
    if (!ids.length) return
    if (!confirm(ids.length === 1 ? 'Delete this evaluation run? Its scores, report and the claim copies it created are removed.' : `Delete ${ids.length} evaluation runs? Their scores, reports and claim copies are removed.`)) return
    setDeleting(true)
    try {
      const r = await api<any>('/api/evals/runs/delete', { method: 'POST', json: { ids } })
      if (r.skipped?.length) alert(r.skipped.map((x: any) => `${x.id}: ${x.reason}`).join('\n'))
      setCompare([])
      if (selected && ids.includes(selected)) nav('/evals')
      reload()
    } finally { setDeleting(false) }
  }

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <PageHeader eyebrow="Quality" title="Evaluations"
        sub="Run a set of claims with known correct answers through the same pipeline officers use, and score every decision, amount, field, fraud flag and clause. Use it to prove a model or rule change is safe before it goes live."
        actions={!formOpen
          ? <button type="button" className="btn btn-primary" onClick={() => setShowForm(true)}><Play size={13} fill="currentColor" />New evaluation</button>
          : runs?.length ? <button type="button" className="btn" onClick={() => setShowForm(false)}><X size={14} />Close</button> : null} />
      <div className="mb-5 empty:hidden"><PackNotice compact /></div>

      {formOpen && <div className="mb-6"><RunForm onStarted={id => { setShowForm(false); reload(); nav(`/evals/${id}`) }} /></div>}

      <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[320px_minmax(0,1fr)] gap-6 items-start">
        <aside className="card overflow-hidden lg:sticky lg:top-[60px] lg:max-h-[calc(100vh-84px)] flex flex-col">
          <div className="card-head shrink-0">
            <h3 className="card-title">Runs <span className="text-ink-3 font-normal text-[13px]">· {runs?.length ?? 0}</span></h3>
            {compare.length ? (
              <div className="flex gap-1.5">
                {compare.length === 2 && <button type="button" className="btn h-8 text-[12.5px]" onClick={() => nav(`/evals/${compare[0]}?vs=${compare[1]}`)}><GitCompare size={13} />Compare</button>}
                <button type="button" className="btn btn-danger h-8 text-[12.5px]" disabled={deleting} onClick={() => remove(compare)} title="Delete the ticked runs"><Trash2 size={13} />{compare.length}</button>
              </div>
            ) : <span className="text-[12px] text-ink-3">tick to compare or delete</span>}
          </div>
          <div className="px-3 py-2 border-b hair shrink-0"><DateRangeSelect value={range} onChange={setRange} label="Started" /></div>
          <div className="overflow-y-auto overscroll-contain p-2">
            {!runs?.length && <div className="text-ink-3 px-3 py-6 text-[13px]">{range.preset === 'all' ? 'No runs yet. Start one above.' : 'No runs in this date range. Pick a longer range, or start one above.'}</div>}
            {runs?.map(r => {
              const on = r.id === selected && !vs
              const h = r.headline || {}
              const ticked = compare.includes(r.id)
              return (
                <div key={r.id} onClick={() => nav(`/evals/${r.id}`)}
                  className={`group rounded-xl px-3 py-3 mb-1 cursor-pointer transition-colors flex gap-3 ${on ? 'bg-ledger-soft ring-1 ring-inset ring-ledger/25' : 'hover:bg-paper-2'}`}>
                  <button type="button" aria-label="tick to compare" onClick={e => { e.stopPropagation(); setCompare(ticked ? compare.filter(x => x !== r.id) : [...compare, r.id]) }}
                    className={`mt-0.5 w-[18px] h-[18px] shrink-0 rounded-[5px] border grid place-items-center transition-colors ${ticked ? 'bg-ledger border-ledger text-paper' : 'border-rule-strong bg-paper opacity-60 group-hover:opacity-100'}`}>
                    {ticked && <Check size={12} strokeWidth={3} />}
                  </button>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline gap-2">
                      <span className="text-[13.5px] font-semibold truncate">{r.label || r.dataset}</span>
                      
                      <span className="ml-auto text-[11.5px] text-ink-3 shrink-0" title={timeFmt(r.created_at)}>{ago(r.created_at)} ago</span>
                    </div>
                    <div className="text-[11.5px] text-ink-3 truncate mt-0.5">{r.label ? `${r.dataset} · ` : ''}{r.profile} · rules {r.pack_version || 'in force'}</div>
                    {r.status === 'running' ? (
                      <div className="mt-2 flex items-center gap-2"><div className="flex-1"><Bar value={r.done} max={r.total} tone="ledger" /></div><span className="num text-[11.5px] text-ink-3">{r.done}/{r.total}</span></div>
                    ) : r.status === 'failed' || r.status === 'cancelled' ? (
                      <div className="mt-1.5"><Pill tone={r.status === 'failed' ? 'bad' : 'neutral'}>{r.status}</Pill></div>
                    ) : h.decision_accuracy != null && (
                      <div className="mt-2 grid grid-cols-3 gap-1.5">
                        <ScoreChip label="decision" v={h.decision_accuracy} />
                        <ScoreChip label="₹ exact" v={h.amount_exact_rate} />
                        <ScoreChip label="fields" v={h.field_f1_micro} />
                      </div>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </aside>
        <section className="min-w-0">
          {vs && selected ? <Compare a={selected} b={vs} />
            : selected ? <RunDetail id={selected} onChange={reload} onDelete={() => remove([selected])} />
              : <Empty title="Run an evaluation to see how the system scores.">Start with the gold set of 20 claims.</Empty>}
        </section>
      </div>
    </div>
  )
}
