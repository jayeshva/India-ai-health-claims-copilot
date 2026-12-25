import { useState, type ReactNode } from 'react'
import { AlertTriangle, BookOpen, CheckCircle2, FileText, HelpCircle, ShieldCheck } from 'lucide-react'
import { type SourceRef } from '../../lib/api'
import { FLAG_LABELS, rupees } from '../../lib/format'
import { type Jump } from './types'

export function SourceLink({ s, label, jump }: { s?: SourceRef | null; label: string; jump: Jump }) {
  if (!s?.page_id) return <span className="text-ink-4 text-[12px]">no source</span>
  return (
    <button onClick={() => jump(s, label)} className="inline-flex items-center gap-1 text-[12px] text-ledger hover:text-ledger-2 whitespace-nowrap rounded-md px-1.5 py-0.5 hover:bg-ledger-soft transition-colors">
      <FileText size={12} /><span className="capitalize">{s.page_type}</span>{s.page_no && s.page_no > 1 ? ` p${s.page_no}` : ''}
    </button>
  )
}

export function DecisionChecks({ c, jump }: { c: any; jump: Jump }) {
  const rows: ReactNode[] = []
  c.fraud.forEach((f: any, i: number) => rows.push(
    <div key={`f${i}`} className="flex items-start gap-3 min-w-0">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-signal" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 text-[13px] font-semibold text-signal">{FLAG_LABELS[f.flag]}{f.linked_claim_id && <span className="font-mono font-normal text-[12px] opacity-80">↔ {f.linked_claim_id}</span>}
          <span className="flex gap-1">{(f.evidence || []).filter((e: any) => e.page_id).map((e: any, j: number) => (
            <button key={j} onClick={() => jump(e, FLAG_LABELS[f.flag])} className="inline-flex items-center gap-1 text-[12px] font-normal link px-1"><FileText size={11} /><span className="capitalize">{e.page_type}</span></button>
          ))}</span>
        </div>
        <div className="text-[12.5px] text-ink-3 leading-snug mt-0.5">{f.message}</div>
      </div>
    </div>))
  if (c.stress && !c.stress.stable) rows.push(
    <div key="stress" className="flex items-start gap-3 min-w-0">
      <HelpCircle size={16} className="mt-0.5 shrink-0 text-ochre" />
      <div className="min-w-0">
        <div className="text-[13px] font-semibold text-ochre">Please check: {c.stress.title || 'one reading is uncertain'}</div>
        <div className="text-[12px] text-ink-3 mt-0.5">{c.stress.max_delta ? `Could change the payable amount by up to ₹${rupees(c.stress.max_delta)}` : 'Could change the recommendation'}</div>
        <div className="text-[12.5px] text-ink-2 leading-snug mt-1.5">{c.stress.question}</div>
        {c.stress.check && <div className="text-[12.5px] text-ink-2 leading-snug mt-1"><span className="font-semibold">What to check:</span> {c.stress.check}</div>}
        {c.stress.alternatives?.length > 1 && <div className="text-[12px] text-ink-3 mt-1">{c.stress.alternatives.length - 1} more reading{c.stress.alternatives.length > 2 ? 's' : ''} to check in the Summary tab.</div>}
      </div>
    </div>)
  if (!c.fraud.length) rows.push(
    <div key="ok" className="flex items-start gap-3 min-w-0">
      <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-good" />
      <div><div className="text-[13px] font-semibold text-good">Fraud checks passed</div><div className="text-[12.5px] text-ink-3 mt-0.5">No duplicate bill, dates consistent, totals add up, names and ages match.</div></div>
    </div>)
  if (c.stress?.stable) rows.push(
    <div key="st" className="flex items-start gap-3 min-w-0">
      <ShieldCheck size={16} className="mt-0.5 shrink-0 text-good" />
      <div><div className="text-[13px] font-semibold text-good">Stable under stress test</div><div className="text-[12.5px] text-ink-3 mt-0.5">No doubtful reading changes the result.</div></div>
    </div>)
  return (
    <div className="px-4 lg:px-5 py-3.5 border-t hair grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-3">{rows}</div>
  )
}

/* =========================== ledger =========================== */
export function ClauseChip({ clause, quote }: { clause?: string | null; quote?: string | null }) {
  const [open, setOpen] = useState(false)
  if (!clause) return null
  return (
    <span className="relative inline-block shrink-0">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} title={quote ? `Read policy clause ${clause}` : `Policy clause ${clause}`}
        className={`inline-flex items-center gap-1 font-mono text-[11px] h-[22px] pl-1.5 pr-2 rounded-md border cursor-pointer transition-colors ${open ? 'bg-ledger text-white border-ledger' : 'border-ledger/30 bg-ledger-soft text-ledger hover:border-ledger hover:bg-ledger hover:text-white'}`}>
        <BookOpen size={11} strokeWidth={2.2} className="shrink-0" />§{clause}
      </button>
      {open && quote && (
        <span className="absolute right-0 top-7 z-20 w-[320px] max-w-[80vw] card !rounded-xl p-3.5 text-[12.5px] leading-relaxed text-ink-2 text-left">
          <span className="kicker block mb-1">Policy clause {clause}</span>“{quote}”
        </span>
      )}
    </span>
  )
}
