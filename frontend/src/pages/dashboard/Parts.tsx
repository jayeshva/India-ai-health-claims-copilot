import { type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, type LucideIcon } from 'lucide-react'
import { DECISION_NAME, DECISION_ORDER, DECISION_STROKE, ESS_TONE } from '../../constants/dashboard'

export function Bars({ rows, fmt, tone = 'bg-ledger', empty }: { rows: { k: string; label: string; v: number; title?: string }[]; fmt: (v: number) => string; tone?: string; empty: string }) {
  if (!rows.length) return <div className="text-[12.5px] text-ink-3 py-2">{empty}</div>
  const max = Math.max(...rows.map(r => r.v), 1e-9)
  return (
    <div className="space-y-2.5">
      {rows.map(r => (
        <div key={r.k} title={r.title || `${r.label}: ${fmt(r.v)}`}>
          <div className="flex justify-between text-[12.5px] mb-1"><span className="text-ink-2 truncate">{r.label}</span><span className="num font-medium text-ink">{fmt(r.v)}</span></div>
          <div className="h-[6px] bg-paper-3 rounded-full overflow-hidden"><div className={`h-full rounded-full ${tone}`} style={{ width: `${Math.max(2, (r.v / max) * 100)}%` }} /></div>
        </div>
      ))}
    </div>
  )
}

/** One cell of the essentials strip: tinted icon, count, label. */
export function Essential({ icon: Icon, n, label, tone, to }: { icon: LucideIcon; n: number; label: string; tone: string; to: string }) {
  return (
    <Link to={to} className="group flex items-center gap-3 px-5 py-3.5 hover:bg-paper-2 min-w-0">
      <span className={`w-9 h-9 rounded-[8px] grid place-items-center shrink-0 ${n ? ESS_TONE[tone] : 'bg-paper-3 text-ink-4'}`}><Icon size={17} /></span>
      <div className="min-w-0">
        <div className="num text-[20px] font-semibold text-ink leading-none">{n}</div>
        <div className="text-[12.5px] text-ink-3 truncate mt-1">{label}</div>
      </div>
      <ArrowRight size={14} className="ml-auto text-ink-4 opacity-0 group-hover:opacity-100" />
    </Link>
  )
}

export function Donut({ rec, total }: { rec: Record<string, number>; total: number }) {
  const R = 46, C = 2 * Math.PI * R, gap = total > 1 ? 3 : 0
  let off = 0
  const segs = DECISION_ORDER.filter(k => rec[k]).map(k => {
    const len = (rec[k] / total) * C
    const s = { k, dash: Math.max(0.5, len - gap), off }
    off += len
    return s
  })
  return (
    <svg viewBox="0 0 120 120" className="w-[132px] h-[132px] -rotate-90 shrink-0">
      <circle cx="60" cy="60" r={R} fill="none" className="stroke-paper-3" strokeWidth="12" />
      {segs.map(s => (
        <circle key={s.k} cx="60" cy="60" r={R} fill="none" className={DECISION_STROKE[s.k]} strokeWidth="12" strokeLinecap="butt"
          strokeDasharray={`${s.dash} ${C - s.dash}`} strokeDashoffset={-s.off}>
          <title>{`${DECISION_NAME[s.k]}: ${rec[s.k]} (${Math.round((rec[s.k] / total) * 100)}%)`}</title>
        </circle>
      ))}
    </svg>
  )
}

export function Blank({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="py-10 px-6 text-center">
      <div className="w-11 h-11 rounded-2xl bg-paper-2 text-ink-3 grid place-items-center mx-auto mb-3"><Icon size={18} strokeWidth={1.7} /></div>
      <div className="text-[14px] font-medium text-ink-2">{title}</div>
      {children && <div className="text-[12.5px] text-ink-3 mt-1.5 max-w-sm mx-auto">{children}</div>}
    </div>
  )
}
