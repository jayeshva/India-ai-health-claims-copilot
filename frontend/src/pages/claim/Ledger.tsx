import { Fragment, useState } from 'react'
import { Check, ChevronDown, ChevronRight, CornerDownRight, FileText, Wallet, X } from 'lucide-react'
import { RULE_LABELS, rupees } from '../../lib/format'
import { Money } from '../../components/ui'
import { type Jump } from './types'
import { Card } from './Parts'
import { ClauseChip } from './DecisionChecks'

export function Ledger({ c, jump }: { c: any; jump: Jump }) {
  const adj = c.adjudication
  const f = c.facts || {}
  const [trace, setTrace] = useState(false)
  if (!adj) return <Card title="Rupee ledger">No assessment: {c.error || 'policy record missing'}.</Card>
  const L = adj.ledger
  const items: Record<string, any> = Object.fromEntries((f.line_items || []).map((l: any) => [l.id, l]))
  const lineEntries = (id: string) => L.entries.filter((e: any) => e.line_id === id)
  const claimEntries = L.entries.filter((e: any) => e.line_id === null && !(e.rule === 'rounding' && Math.abs(Number(e.amount)) < 1))
  const rounding = L.entries.filter((e: any) => e.line_id === null && e.rule === 'rounding').reduce((a: number, e: any) => a + Number(e.amount), 0)
  const subtotal = L.lines.reduce((a: number, l: any) => a + Number(l.allowed), 0)
  const deducted = L.entries.reduce((a: number, e: any) => a + Number(e.amount), 0)
  const balanced = Math.abs(Number(c.total_billed) - (Number(c.payable_amount) + deducted)) < 0.01

  return (
    <Card title="Rupee ledger" icon={Wallet} pad={false} aside={<span className="font-mono text-[12px]">{adj.pack}</span>}>
      <div className="overflow-x-auto">
        <table className="w-full text-[13.5px] min-w-[540px]">
          <thead>
            <tr className="text-[12px] text-ink-3 bg-paper-2 border-b hair">
              <th className="text-left font-medium px-5 py-2.5">Item</th>
              <th className="text-right font-medium px-3 py-2.5 w-[110px]">Billed</th>
              <th className="text-right font-medium px-3 py-2.5 w-[110px]">Deducted</th>
              <th className="text-right font-medium px-5 py-2.5 w-[120px]">Allowed</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--color-rule)]">
            {L.lines.map((ln: any) => {
              const ents = lineEntries(ln.line_id)
              const item = items[ln.line_id]
              const cut = ents.reduce((a: number, e: any) => a + Number(e.amount), 0)
              return (
                <Fragment key={ln.line_id}>
                <tr className={`align-top hover:bg-paper-2/60 transition-colors ${ents.length ? 'border-b-0 [&>td]:pb-1' : ''}`}>
                  <td className="px-5 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      {item?.source
                        ? <button type="button" title="Open the bill page this line was read from" onClick={() => jump(item.source, ln.description)}
                            className="group/line inline-flex items-center gap-1.5 text-left font-medium text-ledger cursor-pointer underline decoration-ledger/35 decoration-dotted underline-offset-[3px] hover:decoration-solid hover:decoration-ledger">
                            {ln.description}<FileText size={13} className="shrink-0 opacity-60 group-hover/line:opacity-100" />
                          </button>
                        : <span className="font-medium text-ink">{ln.description}</span>}
                      <span className="text-[11.5px] text-ink-4 capitalize">{ln.category.replace('_', ' ')}{item?.category_source === 'llm' ? ' · AI label' : ''}</span>
                    </div>
                  </td>
                  <td className="px-3 py-3 text-right"><Money v={ln.billed} className="text-ink-2" /></td>
                  <td className="px-3 py-3 text-right">{cut ? <span className="money text-signal">−₹{rupees(cut, cut % 1 !== 0)}</span> : <span className="text-ink-4">—</span>}</td>
                  <td className="px-5 py-3 text-right"><Money v={ln.allowed} paise={Number(ln.allowed) % 1 !== 0} className="font-medium text-ink" /></td>
                </tr>
                {ents.length > 0 && (
                  <tr>
                    <td colSpan={4} className="px-5 pb-3 pt-0">
                      {ents.map((e: any, i: number) => (
                        <div key={i} className="mt-1 flex items-start gap-2 text-[12.5px] text-ink-3 leading-snug">
                          <CornerDownRight size={13} className="mt-0.5 shrink-0 text-ink-4" />
                          <span className="min-w-0 flex-1">{e.reason}</span>
                          <ClauseChip clause={e.clause} quote={e.quote} />
                        </div>
                      ))}
                    </td>
                  </tr>
                )}
                </Fragment>
              )
            })}
          </tbody>
          <tbody className="border-t hair bg-paper-2/50">
            <tr>
              <td className="px-5 py-2.5 text-ink-2">Admissible before claim-level limits</td>
              <td className="px-3 py-2.5 text-right"><Money v={c.total_billed} className="text-ink-2" /></td>
              <td />
              <td className="px-5 py-2.5 text-right"><Money v={subtotal} paise={subtotal % 1 !== 0} className="text-ink" /></td>
            </tr>
            {claimEntries.map((e: any, i: number) => (
              <tr key={i}>
                <td className="px-5 py-2" colSpan={2}>
                  <span className="flex items-center gap-2 text-[13px]"><span className="text-ink shrink-0">{RULE_LABELS[e.rule] || e.rule}</span>
                    {e.rule !== 'rounding' && <span className="text-ink-3 text-[12.5px] truncate">{e.reason}</span>}<span className="ml-auto"><ClauseChip clause={e.clause} quote={e.quote} /></span></span>
                </td>
                <td className="px-3 py-2 text-right money text-signal">−₹{rupees(Number(e.amount), Number(e.amount) % 1 !== 0)}</td>
                <td />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="px-5 py-4 border-t hair flex flex-wrap items-center gap-x-6 gap-y-2">
        <div className={`flex items-center gap-1.5 text-[12.5px] ${balanced ? 'text-good' : 'text-signal'}`}>
          {balanced ? <Check size={14} /> : <X size={14} />}
          <span className="num">₹{rupees(c.total_billed)} billed = ₹{rupees(c.payable_amount)} payable + ₹{rupees(deducted, deducted % 1 !== 0)} deducted{Math.abs(rounding) >= 0.005 ? ' (incl. rounding)' : ''}</span>
        </div>
        <div className="ml-auto flex items-baseline gap-3">
          <span className="text-[13px] text-ink-3">Payable</span>
          <Money v={c.payable_amount} className="text-[22px] font-semibold tracking-[-0.02em] text-ink" />
        </div>
      </div>
      <div className="border-t hair">
        <button className="w-full px-5 py-3 flex items-center gap-2 text-[13px] text-ink-2 hover:bg-paper-2 transition-colors rounded-b-[16px]" onClick={() => setTrace(!trace)}>
          {trace ? <ChevronDown size={15} /> : <ChevronRight size={15} />}Every rule checked<span className="text-ink-4">· {L.trace.length}</span>
        </button>
        {trace && (
          <ul className="px-5 pb-4 divide-y divide-[var(--color-rule)]">
            {L.trace.map((t: any, i: number) => (
              <li key={i} className="grid grid-cols-[18px_minmax(0,1fr)_auto] gap-3 py-2 text-[13px] items-baseline">
                <span className={`w-2 h-2 rounded-full ${t.applied ? 'bg-ledger' : 'bg-rule-strong'}`} />
                <span><span className={t.applied ? 'font-medium text-ink' : 'text-ink-2'}>{RULE_LABELS[t.rule] || t.rule}</span><span className="text-ink-3"> — {t.detail}</span></span>
                <span className="font-mono text-[11.5px] text-ink-3">§{t.clause}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  )
}
