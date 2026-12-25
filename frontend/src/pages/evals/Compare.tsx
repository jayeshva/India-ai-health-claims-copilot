import { Link } from 'react-router-dom'
import { ArrowLeft, GitCompare } from 'lucide-react'
import { useApi } from '../../lib/api'
import { pct, rupees } from '../../lib/format'
import { Money, Mono } from '../../components/ui'
import { Verdict } from './Parts'

/* =========================== compare =========================== */
export function Compare({ a, b }: { a: string; b: string }) {
  const { data } = useApi<any>(`/api/evals/compare?a=${a}&b=${b}`)
  if (!data) return <div className="card p-8 text-ink-3 text-[13px]">Loading comparison…</div>
  const keys: [string, string, (v: any) => string, boolean][] = [
    ['decision_accuracy', 'Decision accuracy', v => pct(v), true], ['amount_exact_rate', 'Payable exact', v => pct(v), true],
    ['amount_mae', 'Payable error (mean)', v => `₹${rupees(v)}`, false], ['field_f1_micro', 'Field accuracy', v => pct(v), true],
    ['citation_accuracy', 'Citations', v => pct(v), true], ['cost_inr_per_claim', 'Cost per claim', v => `₹${(v || 0).toFixed(2)}`, false],
  ]
  const changed = data.rows.filter((r: any) => r.changed)
  const name = (x: any) => `${x.label || x.dataset} · ${x.profile} · rules ${x.pack_version || 'in force'}`
  return (
    <div className="space-y-6">
      <Link to={`/evals/${a}`} className="inline-flex items-center gap-1.5 text-[13px] text-ink-3 hover:text-ink"><ArrowLeft size={15} />Back to run</Link>
      <section className="card overflow-hidden">
        <div className="card-head"><h3 className="card-title flex items-center gap-2"><GitCompare size={15} className="text-ink-3" />Comparing two runs</h3></div>
        <table className="tbl text-[13px]">
          <thead><tr><th /><th>A · <span className="normal-case tracking-normal font-normal">{name(data.a)}</span></th><th>B · <span className="normal-case tracking-normal font-normal">{name(data.b)}</span></th><th className="text-right">Change</th></tr></thead>
          <tbody>
            {keys.map(([k, l, f, up]) => {
              const va = data.a.metrics?.[k], vb = data.b.metrics?.[k]
              const d = (vb ?? 0) - (va ?? 0)
              const better = d === 0 ? null : (d > 0) === up
              return (
                <tr key={k}><td className="text-ink-2">{l}</td><td className="text-[16px] font-medium num">{f(va)}</td><td className="text-[16px] font-medium num">{f(vb)}</td>
                  <td className={`text-right num ${better === null ? 'text-ink-4' : better ? 'text-good' : 'text-signal'}`}>{better === null ? 'same' : better ? 'better' : 'worse'}</td></tr>
              )
            })}
          </tbody>
        </table>
      </section>
      <section className="card overflow-hidden">
        <div className="card-head"><h3 className="card-title">{changed.length} claim{changed.length === 1 ? '' : 's'} changed between A and B</h3></div>
        <table className="tbl text-[13px] [&_td]:align-middle">
          <thead><tr><th>Claim</th><th>Correct answer</th><th>A</th><th>B</th><th className="text-right">B − A</th></tr></thead>
          <tbody>
            {changed.map((r: any) => (
              <tr key={r.claim_id}>
                <td><Mono>{r.claim_id}</Mono></td>
                <td><Verdict d={r.expected.decision} v={r.expected.payable_amount} /></td>
                <td><Verdict d={r.a.decision} v={r.a.payable} /></td>
                <td><Verdict d={r.b.decision} v={r.b.payable} /></td>
                <td className="text-right"><Money v={(r.b.payable || 0) - (r.a.payable || 0)} sign /></td>
              </tr>
            ))}
            {changed.length === 0 && <tr><td colSpan={5} className="text-center text-ink-3 py-8">Both runs gave the same answer on every claim.</td></tr>}
          </tbody>
        </table>
      </section>
    </div>
  )
}
