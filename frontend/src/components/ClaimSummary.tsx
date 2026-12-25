import { useApi } from '../lib/api'
import { cost, ms, rupees } from '../lib/format'
import { DecisionMark } from './ui'

const SEV: Record<string, { mark: string; text: string }> = {
  high: { mark: 'bg-signal', text: 'High' },
  medium: { mark: 'bg-ochre', text: 'Medium' },
  low: { mark: 'bg-ink-4', text: 'Low' },
}
const KIND_TEXT: Record<string, string> = {
  fraud: 'Fraud', deduction: 'Deduction', reading: 'Reading', stress: 'Sensitivity', policy: 'Policy', documents: 'Documents', total: 'Totals',
}

export function useSummary(pk: string, status: string) {
  return useApi<any>(`/api/claims/${pk}/summary?s=${status}`)
}

/** One-line headline used at the top of the proof pane. */
export function SummaryStrip({ s, onOpen }: { s: any; onOpen: () => void }) {
  if (!s?.ready) return null
  return (
    <button type="button" onClick={onOpen} className="w-full text-left mb-4 pb-3 border-b hair group">
      <div className="eyebrow mb-1 flex justify-between"><span>Summary</span><span className="normal-case tracking-normal text-ledger group-hover:underline">Read in full →</span></div>
      <div className="text-[14px] font-medium leading-snug">{s.headline}.</div>
      <div className="text-[12px] text-ink-2 mt-1">{s.next_action}</div>
    </button>
  )
}

export default function ClaimSummary({ s, onLog }: { s: any; onLog: () => void }) {
  if (!s) return <div className="p-10 text-ink-3">Loading summary…</div>
  if (!s.ready) return <div className="p-10 text-ink-3">The summary is written once processing finishes{s.stage ? ` (now: ${s.stage})` : ''}.</div>
  const maxDed = Math.max(1, ...s.deductions.map((d: any) => d.amount))
  return (
    <div>
      <article className="max-w-[1560px] mx-auto px-5 lg:px-8 py-6 grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_380px] gap-6 items-start">
        <div className="card p-6">
          <div className="flex items-center gap-3 mb-3">
            <DecisionMark d={s.decision} size="lg" />
            <span className="eyebrow">Analysis and findings</span>
          </div>
          <h2 className="text-[24px] font-semibold tracking-[-0.015em] leading-[1.25]">{s.headline}.</h2>
          <p className="mt-3 text-[13.5px] text-ink-2 rounded-lg bg-ledger-soft border border-ledger/15 px-3 py-2">
            <span className="font-medium text-ink">Next: </span>{s.next_action}
          </p>

          <div className="mt-6 space-y-5">
            {s.paragraphs.map((p: any) => (
              <section key={p.title} className="grid grid-cols-1 sm:grid-cols-[150px_minmax(0,1fr)] gap-2 sm:gap-6 pt-5 border-t hair first:border-0 first:pt-0">
                <h3 className="text-[13px] font-semibold text-ink-2">{p.title}</h3>
                <p className="text-[13.5px] leading-[1.7] text-ink-2">{p.text}</p>
              </section>
            ))}
          </div>

          <p className="mt-6 pt-3 border-t hair text-[11.5px] text-ink-3">
            Written from the stored facts, ledger and checks, not by a model, so every sentence matches what the workbench shows.
            Processing took {ms(s.processing.total_ms)} of step time and {cost(s.processing.cost_inr)} in model calls
            {s.processing.failed.length ? `; failed steps: ${s.processing.failed.join(', ')}` : ''}.{' '}
            <button type="button" className="text-ledger hover:underline" onClick={onLog}>See the processing log →</button>
          </p>
        </div>

        <aside className="space-y-4">
          <section className="card">
            <div className="card-head"><h3 className="card-title">Findings</h3><span className="text-[12px] text-ink-3">{s.findings.length}</span></div>
            <div className="px-4 py-1">
            {s.findings.length === 0 && <p className="text-[12.5px] text-ink-3 py-2">Nothing to flag.</p>}
            <ul>
              {s.findings.map((f: any, i: number) => (
                <li key={i} className="grid grid-cols-[8px_minmax(0,1fr)] gap-x-3 py-2 border-b hair last:border-0">
                  <span className={`w-[7px] h-[7px] rounded-full mt-[6px] ${SEV[f.severity]?.mark || 'bg-ink-4'}`} title={SEV[f.severity]?.text} />
                  <div className="min-w-0">
                    <div className="text-[11px] font-medium text-ink-3">{KIND_TEXT[f.kind] || f.kind} · {SEV[f.severity]?.text || f.severity}</div>
                    <div className="text-[12.5px] text-ink leading-snug">{f.text}</div>
                  </div>
                </li>
              ))}
            </ul>
            </div>
          </section>

          <section className="card">
            <div className="card-head"><h3 className="card-title">Where the money went</h3></div>
            <div className="p-4">
            <div className="flex justify-between text-[12.5px] py-1"><span className="text-ink-2">Billed</span><span className="money">₹{rupees(s.billed)}</span></div>
            {s.deductions.map((d: any) => (
              <div key={d.rule} className="py-1.5" title={d.reasons.join('\n')}>
                <div className="flex justify-between text-[12.5px]">
                  <span className="text-ink-2">{d.label}{d.clause && <span className="font-mono text-[11px] text-ink-3"> §{d.clause}</span>}</span>
                  <span className="money text-signal">−₹{rupees(d.amount)}</span>
                </div>
                <div className="h-[5px] bg-paper-3 rounded-full overflow-hidden mt-1"><div className="h-full bg-signal/70 rounded-full" style={{ width: `${Math.max(1.5, (d.amount / maxDed) * 100)}%` }} /></div>
              </div>
            ))}
            <div className="flex justify-between text-[14px] pt-2.5 mt-1.5 border-t hair font-semibold"><span>Payable</span><span className="money">₹{rupees(s.payable)}</span></div>
            </div>
          </section>
        </aside>
      </article>
    </div>
  )
}
