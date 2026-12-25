import { Fragment, type ReactNode } from 'react'
import { ArrowUpRight, Check, Bot } from 'lucide-react'
import { FIELD_LABELS, FLAG_LABELS, pct, ms } from '../../lib/format'
import { Bar, Money, Mono } from '../../components/ui'
import { Verdict } from './Parts'

/** The agent scored the same way as the pipeline, then where the two disagree. The pipeline decides; the agent challenges. */
export function AgentVsPipeline({ m, cases, onOpen }: { m: any; cases: any[]; onOpen: (pk: string, claim: string) => void }) {
  const a = m.agent || {}
  const ag = m.agreement || {}
  const rows: [string, (x: any) => ReactNode, (x: any) => number | null | undefined][] = [
    ['Decision accuracy', x => pct(x.decision_accuracy), x => x.decision_accuracy],
    ['Payable exact', x => pct(x.amount_exact_rate), x => x.amount_exact_rate],
    ['Payable error', x => <Money v={x.amount_mae} />, x => (x.amount_mae == null ? null : -x.amount_mae)],
    ['Field accuracy', x => pct(x.field_f1_micro), x => x.field_f1_micro],
    ['Fraud recall', x => pct(x.fraud?.recall), x => x.fraud?.recall],
    ['Fraud precision', x => pct(x.fraud?.precision), x => x.fraud?.precision],
    ['Citations', x => pct(x.citation_accuracy), x => x.citation_accuracy],
    ['Cost per claim', x => <>₹{(x.cost_inr_per_claim || 0).toFixed(2)}</>, x => (x.cost_inr_per_claim == null ? null : -x.cost_inr_per_claim)],
    ['Latency (median)', x => ms(x.latency_ms_median), x => (x.latency_ms_median == null ? null : -x.latency_ms_median)],
  ]
  const better = (p: any, g: any) => (p == null || g == null || Math.abs(p - g) < 1e-9 ? null : g > p ? 'agent' : 'pipeline')
  const differ = cases.filter(c => c.compare && !c.compare.agree)
  const failed = cases.filter(c => c.agent_got?.error)
  return (
    <section className="card overflow-hidden">
      <div className="card-head">
        <h3 className="card-title flex items-center gap-2"><Bot size={16} className="text-ink-3" />Pipeline vs AI agent</h3>
        <span className="text-[12.5px] text-ink-3">{ag.n ?? 0} claims compared{failed.length ? ` · ${failed.length} agent run${failed.length > 1 ? 's' : ''} failed` : ''}</span>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] divide-y lg:divide-y-0 lg:divide-x divide-[var(--color-rule)]">
        <div className="p-5">
          <div className="grid grid-cols-[minmax(0,1fr)_100px_100px] gap-x-3 text-[12.5px]">
            <span className="kicker pb-2">Against the gold answers</span><span className="kicker pb-2 text-right">Pipeline</span><span className="kicker pb-2 text-right">AI agent</span>
            {rows.map(([label, show, score]) => {
              const b = better(score(m), score(a))
              return (
                <Fragment key={label}>
                  <span className="py-1.5 border-t hair text-ink-2">{label}</span>
                  <span className={`py-1.5 border-t hair text-right num ${b === 'pipeline' ? 'font-semibold text-ink' : 'text-ink-2'}`}>{show(m)}</span>
                  <span className={`py-1.5 border-t hair text-right num ${b === 'agent' ? 'font-semibold text-ink' : 'text-ink-2'}`}>{show(a)}</span>
                </Fragment>
              )
            })}
          </div>
          <div className="mt-2 text-[12px] text-ink-3">Bold: the better of the two. Cost and time are each side's own.</div>
        </div>
        <div className="p-5">
          <div className="kicker mb-3">How often they agree</div>
          {[['Same decision', ag.decision_rate], ['Same payable (±₹1)', ag.payable_rate], ['Same five fields', ag.fields_rate], ['Full agreement', ag.full_rate]].map(([l, v]: any) => (
            <div key={l} className="grid grid-cols-[130px_1fr_44px] gap-3 items-center py-1.5 text-[12.5px]">
              <span className="text-ink-2">{l}</span><Bar value={v || 0} max={1} tone="ledger" /><span className="num text-right font-medium">{pct(v)}</span>
            </div>
          ))}
          {ag.mean_abs_payable_delta != null && <div className="mt-2 text-[12px] text-ink-3">Payable differs by <Money v={ag.mean_abs_payable_delta} /> per claim on average.</div>}
          <div className="mt-2 text-[12px] text-ink-3">Full agreement: same decision, same payable and the same fraud flags.</div>
        </div>
      </div>
      {differ.length > 0 && (
        <div className="border-t hair overflow-x-auto">
          <table className="tbl text-[13px] min-w-[760px] [&_td]:align-middle">
            <thead><tr><th>Claim where they differ</th><th>Correct answer</th><th>Pipeline</th><th>AI agent</th><th>What differs</th><th /></tr></thead>
            <tbody>
              {differ.map(c => {
                const d = c.compare
                const what = [!d.same_decision && 'decision', !d.same_payable && 'payable', ...d.fields_differ.map((f: string) => FIELD_LABELS[f] || f),
                  ...d.flags.pipeline_only.map((f: string) => `pipeline flags ${FLAG_LABELS[f] || f}`), ...d.flags.agent_only.map((f: string) => `agent flags ${FLAG_LABELS[f] || f}`)].filter(Boolean)
                const right = (sc: any) => sc?.decision_ok && sc?.amount_ok
                return (
                  <tr key={c.claim_id}>
                    <td><Mono>{c.claim_id}</Mono></td>
                    <td><Verdict d={c.expected.decision} v={c.expected.payable_amount} /></td>
                    <td><span className="inline-flex items-center gap-1.5"><Verdict d={d.decision.pipeline} v={d.payable.pipeline} />{right(c.scores) && <Check size={13} className="text-good" />}</span></td>
                    <td><span className="inline-flex items-center gap-1.5"><Verdict d={d.decision.agent} v={d.payable.agent} />{right(c.agent_scores) && <Check size={13} className="text-good" />}</span></td>
                    <td className="text-[12px] text-ink-3">{what.join(', ')}</td>
                    <td className="text-right">{c.claim_pk && <button type="button" onClick={() => onOpen(c.claim_pk, c.claim_id)} title="Open the proof" className="text-ink-3 hover:text-ledger"><ArrowUpRight size={15} /></button>}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <div className="px-5 py-2 text-[12px] text-ink-3 border-t hair"><Check size={12} className="inline text-good" /> marks the side whose decision and payable match the correct answer.</div>
        </div>
      )}
    </section>
  )
}
