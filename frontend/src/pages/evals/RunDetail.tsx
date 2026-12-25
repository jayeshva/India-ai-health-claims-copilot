import { Fragment, useState } from 'react'
import { ArrowUpRight, Check, ChevronRight, Bot, Info, Loader2, Trash2, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { FIELD_LABELS, FIELDS, STEP_LABELS, pct, rupees, timeFmt, toDate, ms } from '../../lib/format'
import { Bar, CountBadge, Money, Mono, Pill } from '../../components/ui'
import { Confusion, FraudFlag, Kpi, Verdict, tone } from './Parts'
import { AgentVsPipeline } from './AgentVsPipeline'
import { ProofPanel } from './ProofPanel'

export type Filter = 'all' | 'misses' | 'decision' | 'amount' | 'fields'

export function RunDetail({ id, onChange, onDelete }: { id: string; onChange: () => void; onDelete: () => void }) {
  const { data: r } = useApi<any>(`/api/evals/runs/${id}`, { poll: 2500, until: d => d.status !== 'running' })
  const [open, setOpen] = useState<string | null>(null)
  const [proof, setProof] = useState<{ pk: string; claim: string } | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  if (!r) return <div className="card p-8 text-ink-3 text-[13px]">Loading run…</div>
  const m = r.metrics || {}
  const running = r.status === 'running'
  const done = r.cases.filter((c: any) => c.scores)
  const miss = {
    decision: (c: any) => c.scores && !c.scores.decision_ok,
    amount: (c: any) => c.scores && !c.scores.amount_ok,
    fields: (c: any) => c.scores && Object.values(c.scores.fields || {}).some(v => !v),
  }
  const isMiss = (c: any) => miss.decision(c) || miss.amount(c) || miss.fields(c) || c.status === 'failed'
  const counts = { all: r.cases.length, misses: r.cases.filter(isMiss).length, decision: done.filter(miss.decision).length, amount: done.filter(miss.amount).length, fields: done.filter(miss.fields).length }
  const cases = r.cases.filter((c: any) => filter === 'all' ? true : filter === 'misses' ? isMiss(c) : miss[filter](c))
  const took = r.finished_at ? +toDate(r.finished_at) - +toDate(r.created_at) : null
  const wrongDecisions = Object.entries(m.confusion || {}).flatMap(([e, row]: any) => Object.entries(row).filter(([g, n]: any) => g !== e && n).map(([g, n]: any) => `${n} ${e} → ${g}`))

  return (
    <div className="space-y-6">
      {/* ---- header ---- */}
      <div className="card overflow-hidden">
        <div className="px-6 py-5 bg-gradient-to-b from-paper-2 to-paper flex flex-col md:flex-row md:items-start gap-4">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-[21px] font-semibold tracking-[-0.02em]">{r.label || r.dataset}</h2>
              <Pill tone={running ? 'info' : r.status === 'done' ? 'good' : r.status === 'failed' ? 'bad' : 'neutral'}>{running ? 'Running' : r.status === 'done' ? 'Complete' : r.status}</Pill>
              
            </div>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[12.5px] text-ink-3">
              <span>Dataset <span className="text-ink-2 font-mono">{r.dataset}</span></span>
              <span>Profile <span className="text-ink-2 font-mono">{r.profile}</span></span>
              <span>Rules <span className="text-ink-2 font-mono">{r.pack_version || 'in force'}</span></span>
              {r.agent_review && <span className="inline-flex items-center gap-1 text-ink-2"><Bot size={12} />with AI agent</span>}
              <span>{timeFmt(r.created_at)}{took != null ? ` · took ${ms(took)}` : ''}</span>
              <span className="font-mono text-ink-4">{r.id}</span>
            </div>
          </div>
          {running
            ? <button type="button" className="btn shrink-0" onClick={async () => { await api(`/api/evals/runs/${id}/cancel`, { method: 'POST' }); onChange() }}><X size={14} />Cancel</button>
            : <button type="button" className="btn btn-ghost shrink-0 text-ink-3 hover:!text-signal" onClick={onDelete}><Trash2 size={14} />Delete run</button>}
        </div>
        {running && (
          <div className="px-6 py-4 border-t hair flex items-center gap-4">
            <div className="flex-1"><Bar value={r.done} max={r.total} tone="ledger" /></div>
            <span className="num text-[13px] text-ink-2">{r.done} of {r.total} claims scored</span>
          </div>
        )}
        {m.n > 0 && (
          <div className="px-6 py-4 border-t hair flex items-start gap-3 text-[13.5px] text-ink-2">
            <span className={`mt-0.5 w-6 h-6 rounded-full grid place-items-center shrink-0 ${m.decision_accuracy >= 0.9 ? 'bg-good-soft text-good' : 'bg-ochre-soft text-ochre'}`}>{m.decision_accuracy >= 0.9 ? <Check size={14} strokeWidth={2.6} /> : <Info size={14} />}</span>
            <p className="leading-relaxed">
              <b className="text-ink">{Math.round(m.decision_accuracy * m.n)} of {m.n}</b> decisions match the correct answer{wrongDecisions.length ? <> (miss: {wrongDecisions.join(', ')})</> : null}.{' '}
              <b className="text-ink">{Math.round(m.amount_exact_rate * m.n)}</b> payable amounts are exact to the rupee{counts.amount ? <>; the other {counts.amount} are off by <Money v={m.amount_mae * m.n / Math.max(1, counts.amount)} /> on average</> : null}.{' '}
              Fields are read {pct(m.field_f1_micro)} correctly{m.fraud?.recall != null ? <>, and {pct(m.fraud.recall)} of planted fraud was caught with {m.fraud.fp} false alarm{m.fraud.fp === 1 ? '' : 's'}</> : null}.
            </p>
          </div>
        )}
      </div>

      {m.n > 0 && (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
            <Kpi label="Decision accuracy" value={pct(m.decision_accuracy)} cls={tone(m.decision_accuracy)} note={`${Math.round(m.decision_accuracy * m.n)} of ${m.n} match`} help="Share of claims where approve / partial / reject / query equals the gold answer." />
            <Kpi label="Payable exact" value={pct(m.amount_exact_rate)} cls={tone(m.amount_exact_rate)} note="within ₹1 of the gold amount" help="Share of claims whose payable amount is within ₹1 of the gold answer." />
            <Kpi label="Payable error" value={<Money v={m.amount_mae} />} note={`mean per claim · ${m.amount_error_pct?.toFixed(2)}% of billed`} help="Average rupee difference from the gold payable, across all claims (exact ones count as ₹0)." />
            <Kpi label="Field accuracy" value={pct(m.field_f1_micro)} cls={tone(m.field_f1_micro)} note="5 fields, micro F1" help="How often patient name, dates, diagnosis and total billed were read correctly." />
            <Kpi label="Fraud recall" value={pct(m.fraud?.recall)} cls={tone(m.fraud?.recall)} note={`precision ${pct(m.fraud?.precision)} · ${m.fraud?.fp ?? 0} false alarms`} help="Recall: share of planted fraud flags that were raised. Precision: share of raised flags that were real." />
            <Kpi label="Citations" value={pct(m.citation_accuracy)} cls={tone(m.citation_accuracy)} note="clause set matches gold" help="Share of claims where the policy clauses cited are exactly the gold clauses." />
            <Kpi label="Cost per claim" value={<>₹{(m.cost_inr_per_claim || 0).toFixed(2)}</>} note="model spend per claim" help="Average model spend per claim in rupees. Every page is read by the model on each run." />
            <Kpi label="Latency" value={ms(m.latency_ms_median)} note={`median · slowest ${ms(m.latency_ms_max)}`} help="Time from intake to recommendation per claim." />
          </div>

          <div className="card grid grid-cols-[minmax(0,1fr)] lg:grid-cols-3 divide-y lg:divide-y-0 lg:divide-x divide-[var(--color-rule)]">
            <div className="p-5">
              <div className="card-title text-[14px] mb-3">Field accuracy</div>
              {FIELDS.map(f => {
                const v = m.fields?.[f]?.accuracy
                return (
                  <div key={f} className="grid grid-cols-[110px_1fr_44px] gap-3 items-center py-1.5 text-[12.5px]">
                    <span className="text-ink-2">{FIELD_LABELS[f]}</span>
                    <Bar value={v || 0} max={1} tone={v === 1 ? 'ledger' : v < 0.8 ? 'signal' : 'ochre'} />
                    <span className={`num text-right font-medium ${tone(v)}`}>{pct(v)}</span>
                  </div>
                )
              })}
            </div>
            <div className="p-5">
              <div className="card-title text-[14px] mb-1">Decisions</div>
              <div className="text-[12px] text-ink-3 mb-3">Rows: correct answer · columns: system. The diagonal is right.</div>
              <Confusion c={m.confusion || {}} />
            </div>
            <div className="p-5">
              <div className="card-title text-[14px] mb-3">Time per step <span className="font-normal text-ink-3 text-[12px]">· average</span></div>
              {(() => {
                const st = Object.entries(m.step_latency || {}).filter(([k]) => k !== 'receive').sort((a: any, b: any) => b[1].avg_ms - a[1].avg_ms)
                const max = Math.max(1, ...st.map(([, v]: any) => v.avg_ms))
                return st.map(([k, v]: any) => (
                  <div key={k} className="grid grid-cols-[96px_1fr_52px] gap-3 items-center py-[5px] text-[12.5px]">
                    <span className="text-ink-2">{STEP_LABELS[k] || k}</span>
                    <Bar value={v.avg_ms} max={max} />
                    <span className="num text-right text-ink-2">{ms(v.avg_ms)}</span>
                  </div>
                ))
              })()}
            </div>
          </div>
        </>
      )}

      {m.agent && <AgentVsPipeline m={m} cases={r.cases} onOpen={(pk, claim) => setProof({ pk, claim })} />}

      {/* ---- claims ---- */}
      <section className="card overflow-hidden">
        <div className="card-head flex-wrap">
          <h3 className="card-title">Claims</h3>
          <div className="flex flex-wrap gap-1">
            {([['all', 'All'], ['misses', 'Any miss'], ['decision', 'Wrong decision'], ['amount', 'Amount off'], ['fields', 'Field misread']] as [Filter, string][]).map(([k, l]) => (
              <button key={k} type="button" onClick={() => setFilter(k)}
                className={`h-7 px-2.5 rounded-lg text-[12.5px] transition-colors ${filter === k ? 'bg-ledger-soft text-ledger-2 font-medium' : 'text-ink-3 hover:bg-paper-2 hover:text-ink'}`}>
                {l}<CountBadge n={counts[k]} active={filter === k} tone={k !== 'all' ? 'bad' : undefined} />
              </button>
            ))}
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="tbl text-[13px] min-w-[900px] [&_td]:align-middle">
            <thead>
              <tr><th className="w-[120px]">Claim</th><th>Correct answer</th><th>System</th><th className="text-right">Δ ₹</th><th>Fields</th><th>Fraud flags</th><th className="text-right">Time</th><th /></tr>
            </thead>
            <tbody>
              {cases.map((c: any) => {
                const s = c.scores || {}
                const g = c.got || {}
                const ok = s.decision_ok && s.amount_ok
                const isOpen = open === c.claim_id
                return (
                  <Fragment key={c.claim_id}>
                    <tr className="cursor-pointer group" onClick={() => setOpen(isOpen ? null : c.claim_id)}>
                      <td className="group-hover:!bg-paper-2">
                        <span className="flex items-center gap-2">
                          <ChevronRight size={13} className={`text-ink-4 transition-transform ${isOpen ? 'rotate-90' : ''}`} />
                          {c.status !== 'done' && c.status !== 'failed' ? <Loader2 size={13} className="animate-spin text-ink-4" />
                            : ok ? <span className="w-4 h-4 rounded-full bg-good-soft text-good grid place-items-center"><Check size={10} strokeWidth={3} /></span>
                              : <span className="w-4 h-4 rounded-full bg-signal-soft text-signal grid place-items-center"><X size={10} strokeWidth={3} /></span>}
                          <Mono>{c.claim_id}</Mono>
                        </span>
                      </td>
                      <td className="group-hover:!bg-paper-2"><Verdict d={c.expected.decision} v={c.expected.payable_amount} /></td>
                      <td className="group-hover:!bg-paper-2">{c.status === 'failed' ? <span className="text-signal text-[12px]">{(g.error || 'failed').slice(0, 60)}</span>
                        : g.decision ? <Verdict d={g.decision} v={g.payable_amount} cls={s.amount_ok ? '' : 'text-signal'} />
                          : <span className="text-ink-4 text-[12px]">{c.status}…</span>}</td>
                      <td className="group-hover:!bg-paper-2 text-right num">{s.amount_err ? <span className="text-signal">₹{rupees(s.amount_err)}</span> : s.amount_ok ? <span className="text-good">exact</span> : ''}</td>
                      <td className="group-hover:!bg-paper-2"><span className="flex gap-1">{FIELDS.map(f => s.fields?.[f] === undefined ? null :
                        <span key={f} title={`${FIELD_LABELS[f]}: ${s.fields[f] ? 'correct' : 'wrong'}`} className={`w-2.5 h-2.5 rounded-full ${s.fields[f] ? 'bg-good' : 'bg-signal'}`} />)}</span></td>
                      <td className="group-hover:!bg-paper-2 text-[12px]">
                        <span className="flex flex-wrap gap-1.5">
                          {(s.flags_tp || []).map((f: string) => <FraudFlag key={f} flag={f} verdict="caught" />)}
                          {(s.flags_fp || []).map((f: string) => <FraudFlag key={f} flag={f} verdict="false_alarm" />)}
                          {(s.flags_fn || []).map((f: string) => <FraudFlag key={f} flag={f} verdict="missed" />)}
                        </span>
                        {!s.flags_tp?.length && !s.flags_fn?.length && !s.flags_fp?.length && <span className="text-ink-4">—</span>}
                      </td>
                      <td className="group-hover:!bg-paper-2 text-right num text-ink-3">{c.latency_ms ? ms(c.latency_ms) : ''}</td>
                      <td className="group-hover:!bg-paper-2 text-right">{c.claim_pk && <button type="button" onClick={e => { e.stopPropagation(); setProof({ pk: c.claim_pk, claim: c.claim_id }) }} title="Open the proof" className="text-ink-3 hover:text-ledger"><ArrowUpRight size={15} /></button>}</td>
                    </tr>
                    {isOpen && (
                      <tr><td colSpan={8} className="!bg-paper-2 !p-0">
                        <div className="px-6 py-5 grid md:grid-cols-2 gap-6 text-[13px]">
                          <div className="rounded-xl border hair bg-paper overflow-hidden">
                            <div className="grid grid-cols-[120px_1fr_1fr] gap-3 px-4 py-2 border-b hair section-label"><span>Field</span><span>Correct</span><span>System</span></div>
                            {FIELDS.map(f => (
                              <div key={f} className="grid grid-cols-[120px_1fr_1fr] gap-3 px-4 py-2 border-b hair last:border-0">
                                <span className="text-ink-3">{FIELD_LABELS[f]}</span>
                                <span>{String(c.expected.fields?.[f] ?? '—')}</span>
                                <span className={s.fields?.[f] === false ? 'text-signal font-medium' : ''}>{String(g.fields?.[f] ?? '—')}</span>
                              </div>
                            ))}
                            <div className="grid grid-cols-[120px_1fr_1fr] gap-3 px-4 py-2">
                              <span className="text-ink-3">Clauses</span>
                              <span className="font-mono">{(c.expected.policy_clauses || []).map((x: string) => `§${x}`).join(', ') || '—'}</span>
                              <span className={`font-mono ${s.clauses_ok === false ? 'text-signal' : ''}`}>{(g.clauses || []).map((x: string) => `§${x}`).join(', ') || '—'}</span>
                            </div>
                          </div>
                          <div className="space-y-4">
                            <div><div className="section-label mb-1">Why, per the correct answer</div><p className="text-ink-2">{c.expected.reason}</p></div>
                            <div><div className="section-label mb-1">Why, per the system</div>
                              <ul className="text-ink-2 space-y-1">{(g.reasons || []).map((x: string, i: number) => <li key={i} className="flex gap-2"><span className="text-ink-4">·</span>{x}</li>)}</ul></div>
                            {g.pack && <div className="text-[12px] text-ink-3">Priced with <Mono>{g.pack}</Mono></div>}
                            {c.claim_pk && <button type="button" onClick={() => setProof({ pk: c.claim_pk, claim: c.claim_id })} className="inline-flex items-center gap-1 text-[13px] font-medium text-ledger hover:underline">Open the proof<ArrowUpRight size={14} /></button>}
                          </div>
                        </div>
                      </td></tr>
                    )}
                  </Fragment>
                )
              })}
              {cases.length === 0 && <tr><td colSpan={8} className="text-center text-ink-3 py-8">No claims in this filter.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
      {proof && <ProofPanel pk={proof.pk} claim={proof.claim} run={r.label || 'evaluation'} onClose={() => setProof(null)} />}
    </div>
  )
}
