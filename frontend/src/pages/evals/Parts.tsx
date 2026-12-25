import { type ReactNode } from 'react'
import { TriangleAlert, Info } from 'lucide-react'
import { FLAG_LABELS, pct } from '../../lib/format'
import { DecisionMark, Money } from '../../components/ui'

/** Decision badge in a fixed slot + right-aligned amount, so rupee figures line up down the column. */
export function Verdict({ d, v, cls = '' }: { d: any; v: any; cls?: string }) {
  return (
    <span className="inline-grid grid-cols-[84px_92px] items-center gap-2">
      <span><DecisionMark d={d} /></span>
      <Money v={v} className={`text-right tabular-nums ${cls}`} />
    </span>
  )
}

export const tone = (v: number | null | undefined, good = 0.9, bad = 0.7) => v == null ? 'text-ink-3' : v >= good ? 'text-good' : v < bad ? 'text-signal' : 'text-ochre'
export function ScoreChip({ label, v }: { label: string; v: number | null | undefined }) {
  return (
    <span className="rounded-lg bg-paper border hair px-2 py-1 leading-tight">
      <span className={`block text-[13px] font-semibold num ${tone(v)}`}>{pct(v)}</span>
      <span className="block text-[10.5px] text-ink-3">{label}</span>
    </span>
  )
}

/* =========================== one run =========================== */
export function Kpi({ label, value, note, help, cls = '' }: { label: string; value: ReactNode; note?: ReactNode; help: string; cls?: string }) {
  return (
    <div className="card px-5 py-4 min-w-0">
      <div className="kicker flex items-center gap-1.5">{label}<span title={help} className="text-ink-4 hover:text-ink-2 cursor-help"><Info size={12} /></span></div>
      <div className={`mt-1.5 text-[26px] font-semibold tracking-[-0.025em] leading-none ${cls}`}>{value}</div>
      {note && <div className="mt-2 text-[12px] text-ink-3">{note}</div>}
    </div>
  )
}

export function Confusion({ c }: { c: Record<string, Record<string, number>> }) {
  const labels = ['approve', 'partial', 'reject', 'query']
  return (
    <table className="text-[12px] num">
      <thead><tr><td /><>{labels.map(l => <td key={l} className="px-1 pb-1.5 text-ink-3 text-[11px] text-center capitalize">{l}</td>)}</></tr></thead>
      <tbody>
        {labels.map(e => (
          <tr key={e}>
            <td className="pr-3 py-0.5 text-ink-3 text-[11.5px] capitalize">{e}</td>
            {labels.map(g => {
              const v = c[e]?.[g] || 0
              return <td key={g} className="p-[2px]"><div className={`w-12 h-9 rounded-lg grid place-items-center text-[13px] ${v ? (e === g ? 'bg-good-soft text-good font-semibold' : 'bg-signal-soft text-signal font-semibold') : 'bg-paper-2 text-ink-4'}`}>{v || '·'}</div></td>
            })}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** A fraud flag as a red warning. The small verdict says how it compares with the correct answer:
 *  caught (planted and raised), false alarm (raised, not planted) or missed (planted, not raised: shown outlined). */
export function FraudFlag({ flag, verdict }: { flag: string; verdict: 'caught' | 'false_alarm' | 'missed' }) {
  const name = FLAG_LABELS[flag] || flag
  const raised = verdict !== 'missed'
  const tip = verdict === 'caught' ? `${name}: raised, and it was planted in this claim (correct)`
    : verdict === 'false_alarm' ? `${name}: raised, but this claim has no such fraud (false alarm)`
    : `${name}: planted in this claim, but the system did not raise it (missed)`
  return (
    <span title={tip} className={`inline-flex items-center gap-1.5 h-[22px] pl-1.5 pr-1 rounded-md text-[11.5px] font-medium whitespace-nowrap border ${raised
      ? 'bg-signal-soft text-signal border-signal/25' : 'bg-paper text-signal border-dashed border-signal/50'}`}>
      <TriangleAlert size={12} className="shrink-0" />{name}
      <span className={`rounded px-1 text-[10.5px] font-semibold ${verdict === 'caught' ? 'bg-good-soft text-good'
        : verdict === 'false_alarm' ? 'bg-ochre-soft text-ochre' : 'bg-signal text-paper'}`}>
        {verdict === 'caught' ? '✓ caught' : verdict === 'false_alarm' ? 'false alarm' : 'missed'}</span>
    </span>
  )
}
