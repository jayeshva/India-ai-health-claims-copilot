import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'

export type Tone = 'good' | 'bad' | 'warn' | 'info' | undefined
const TONE_EDGE: Record<string, string> = { good: 'before:bg-good', bad: 'before:bg-signal', warn: 'before:bg-ochre', info: 'before:bg-info' }

export function Kpi({ icon: Icon, label, value, note, tone, to, hint }: { icon: LucideIcon; label: string; value: ReactNode; note?: ReactNode; tone?: Tone; to?: string; hint?: string }) {
  const body = (
    <>
      <div className="flex items-center gap-1.5 text-[13px] text-ink-2 truncate"><Icon size={14} strokeWidth={1.8} className="text-ink-3 shrink-0" />{label}</div>
      <div className={`num text-[26px] font-semibold leading-none mt-2.5 text-ink`}>{value}</div>
      {note && <div className="text-[12px] text-ink-3 mt-2 truncate">{note}</div>}
    </>
  )
  const cls = `card relative overflow-hidden px-4 py-3.5 min-w-0 block before:absolute before:inset-x-0 before:top-0 before:h-[3px] ${tone ? TONE_EDGE[tone] : 'before:bg-transparent'}`
  return to
    ? <Link to={to} title={hint} className={`${cls} hover:border-ink-4`}>{body}</Link>
    : <div title={hint} className={cls}>{body}</div>
}

