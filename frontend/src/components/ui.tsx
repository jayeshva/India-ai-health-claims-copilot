import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { LucideIcon } from 'lucide-react'
import { TriangleAlert } from 'lucide-react'
import { FLAG_LABELS, rupees } from '../lib/format'
import type { Decision } from '../lib/api'

const DECISION_STYLE: Record<string, string> = {
  approve: 'text-good bg-good-soft border-good/20',
  partial: 'text-info bg-info-soft border-info/20',
  reject: 'text-signal bg-signal-soft border-signal/20',
  query: 'text-ochre bg-ochre-soft border-ochre/25',
}
const DECISION_DOT: Record<string, string> = { approve: 'bg-good', partial: 'bg-info', reject: 'bg-signal', query: 'bg-ochre' }
const DECISION_TEXT: Record<string, string> = { approve: 'Approve', partial: 'Partial', reject: 'Reject', query: 'Query' }

export function DecisionMark({ d, size = 'sm' }: { d: Decision | string | null | undefined; size?: 'sm' | 'lg' }) {
  if (!d) return <span className="text-ink-4">—</span>
  return (
    <span className={`pill ${size === 'lg' ? '!h-7 !px-3 !text-[13px]' : ''} ${DECISION_STYLE[d] || 'bg-paper-3 text-ink-2'}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${DECISION_DOT[d] || 'bg-ink-4'}`} />{DECISION_TEXT[d] || d}
    </span>
  )
}

export function FlagTag({ flag }: { flag: string }) {
  return <span className="pill bg-signal-soft text-signal border-signal/25 !h-5 !text-[11px] gap-1"><TriangleAlert size={11} className="shrink-0" />{FLAG_LABELS[flag] || flag}</span>
}

type Tone = 'neutral' | 'blue' | 'info' | 'good' | 'warn' | 'bad' | 'violet'
const TONE: Record<Tone, string> = {
  neutral: 'bg-paper-3 text-ink-2 border-rule', blue: 'bg-ledger-soft text-ledger border-ledger/15', info: 'bg-info-soft text-info border-info/15', good: 'bg-good-soft text-good border-good/15',
  warn: 'bg-ochre-soft text-ochre border-ochre/20', bad: 'bg-signal-soft text-signal border-signal/15', violet: 'bg-violet-soft text-violet border-violet/15',
}
export function Pill({ tone = 'neutral', children, className = '', icon: Icon }: { tone?: Tone; children: ReactNode; className?: string; icon?: LucideIcon }) {
  return <span className={`pill ${TONE[tone]} ${className}`}>{Icon && <Icon size={12} />}{children}</span>
}

export function Money({ v, className = '', paise = false, sign = false }: { v: number | string | null | undefined; className?: string; paise?: boolean; sign?: boolean }) {
  const n = Number(v)
  return <span className={`money ${className}`}>{v === null || v === undefined ? '—' : <>{sign && n > 0 ? '+' : sign && n < 0 ? '−' : ''}₹{rupees(sign ? Math.abs(n) : n, paise)}</>}</span>
}

export function StatusDot({ status }: { status: string }) {
  const c: Record<string, string> = {
    queued: 'bg-ink-4', processing: 'bg-info pulse-soft', ready: 'bg-ochre', decided: 'bg-good', failed: 'bg-signal',
    running: 'bg-info pulse-soft', done: 'bg-good', pending: 'bg-rule-strong', needs_officer: 'bg-ochre', skipped: 'bg-rule-strong', cancelled: 'bg-ink-4',
  }
  return <span className={`inline-block w-[7px] h-[7px] rounded-full ${c[status] || 'bg-ink-4'}`} />
}

export const STATUS_TEXT: Record<string, string> = {
  queued: 'Queued', processing: 'Processing', ready: 'Awaiting officer', decided: 'Decided', failed: 'Failed',
}

export function StatusPill({ status, stage }: { status: string; stage?: string | null }) {
  const tone: Record<string, Tone> = { queued: 'neutral', processing: 'info', ready: 'warn', decided: 'good', failed: 'bad' }
  return (
    <Pill tone={tone[status] || 'neutral'}>
      <StatusDot status={status} />
      {status === 'processing' && stage ? `${stage.replace('_', ' ')}…` : STATUS_TEXT[status] || status}
    </Pill>
  )
}

/** Card with a title bar. Used by every page for grouped content. */
export function Section({ title, aside, children, className = '', flush = false }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={`card ${flush ? 'overflow-hidden' : ''} ${className}`}>
      <div className="card-head">
        <h3 className="card-title">{title}</h3>
        {aside && <div className="text-[12px] text-ink-3">{aside}</div>}
      </div>
      <div className={flush ? '' : 'p-4'}>{children}</div>
    </section>
  )
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <div className={`card ${className}`}>{children}</div>
}

/** Metric tile: small label with icon, large value, quiet note. */
export function Stat({ label, value, note, tone, icon: Icon }: { label: string; value: ReactNode; note?: ReactNode; tone?: 'good' | 'bad' | 'warn'; icon?: LucideIcon }) {
  const t = tone === 'good' ? 'text-good' : tone === 'bad' ? 'text-signal' : tone === 'warn' ? 'text-ochre' : 'text-ink'
  return (
    <div className="card px-5 py-4 min-w-0">
      <div className="flex items-center gap-1.5 text-[12px] text-ink-3 font-medium mb-2.5">{Icon && <Icon size={13} strokeWidth={1.8} />}{label}</div>
      <div className={`num text-[26px] font-semibold leading-none tracking-[-0.025em] ${t}`}>{value}</div>
      {note && <div className="text-[11.5px] text-ink-3 mt-2 truncate">{note}</div>}
    </div>
  )
}

/** Page hero: breadcrumb, title, one-line purpose, actions on the right, optional strip underneath (tabs, counts).
    Same card on every page so the product reads as one console. */
export function PageHeader({ title, sub, actions, eyebrow, children, className = 'mb-6' }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; eyebrow?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <section className={`card overflow-hidden ${className}`}>
      <div className="hero-bg px-5 lg:px-6 py-5 flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div className="min-w-0">
          <nav aria-label="Breadcrumb" className="text-[12px] text-ink-3 mb-2">
            <Link to="/" className="link">Home</Link>
            {eyebrow && <><span className="mx-1.5 text-ink-4">/</span>{eyebrow}</>}
            {typeof title === 'string' && <><span className="mx-1.5 text-ink-4">/</span><span className="text-ink-2">{title}</span></>}
          </nav>
          <h1 className="page-title">{title}</h1>
          {sub && <div className="page-sub max-w-[780px]">{sub}</div>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
      </div>
      {children && <div className="border-t hair">{children}</div>}
    </section>
  )
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="py-14 text-center">
      <div className="text-[15px] font-medium text-ink-2">{title}</div>
      {children && <div className="text-ink-3 mt-1.5 max-w-md mx-auto">{children}</div>}
    </div>
  )
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="font-mono text-[10.5px] px-1 border border-rule-strong rounded-[4px] bg-paper-2 text-ink-2">{children}</kbd>
}

export function Mono({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <span className={`font-mono text-[12px] ${className}`}>{children}</span>
}

export function Bar({ value, max, tone = 'ink', title }: { value: number; max: number; tone?: 'ink' | 'ledger' | 'signal' | 'ochre'; title?: string }) {
  const c = { ink: 'bg-ledger', ledger: 'bg-ledger', signal: 'bg-signal', ochre: 'bg-ochre' }[tone]
  return (
    <div className="h-[6px] bg-paper-3 rounded-full w-full overflow-hidden" title={title}>
      <div className={`h-full rounded-full ${c}`} style={{ width: `${max ? Math.max(1.5, (value / max) * 100) : 0}%` }} />
    </div>
  )
}

const ACTION_TEXT: Record<string, string> = { approve: 'Approved', override: 'Overridden', query: 'Query raised', reject: 'Rejected' }
const ACTION_STYLE: Record<string, string> = { approve: 'bg-good-soft text-good', override: 'bg-info-soft text-info', query: 'bg-ochre-soft text-ochre', reject: 'bg-signal-soft text-signal' }
const DEC_SHORT: Record<string, string> = { approve: 'approve', partial: 'part-approve', query: 'query', reject: 'reject' }

/** What the officer did on a decided claim: "Approved", "by Officer 03". */
export function ActionTaken({ a }: { a: { kind: string; decision: string; payable_amount: number; actor: string } }) {
  return (
    <div className="min-w-0">
      <span className={`pill ${ACTION_STYLE[a.kind] || 'bg-paper-3 text-ink-2'}`}>
        {ACTION_TEXT[a.kind] || a.kind}{a.kind === 'override' && <span className="opacity-80">→ {DEC_SHORT[a.decision] || a.decision}</span>}
      </span>
      <div className="text-[11.5px] text-ink-4 mt-1 truncate max-w-[180px]" title={a.actor}>by {a.actor.includes('@') ? a.actor.split('@')[0] : a.actor.replace('_', ' ')}</div>
    </div>
  )
}

export type BadgeColor = 'teal' | 'amber' | 'blue' | 'green' | 'red' | 'violet' | 'grey'
const BADGE: Record<BadgeColor, [string, string]> = {          // [not selected, selected]
  teal: ['bg-ledger-soft text-ledger-2 ring-ledger/25', 'bg-ledger text-paper ring-ledger'],
  amber: ['bg-ochre-soft text-ochre ring-ochre/25', 'bg-ochre text-paper ring-ochre'],
  blue: ['bg-info-soft text-info ring-info/25', 'bg-info text-paper ring-info'],
  green: ['bg-good-soft text-good ring-good/25', 'bg-good text-paper ring-good'],
  red: ['bg-signal-soft text-signal ring-signal/25', 'bg-signal text-paper ring-signal'],
  violet: ['bg-violet-soft text-violet ring-violet/25', 'bg-violet text-paper ring-violet'],
  grey: ['bg-paper-3 text-ink-2 ring-rule-strong', 'bg-ink-2 text-paper ring-ink-2'],
}

/** A count in a round badge next to a tab or filter label. Each tab keeps its own colour whether or not it is
 *  selected; the selected one is filled solid. A zero count is shown faded. `tone` is the older shorthand. */
export function CountBadge({ n, active = false, color, tone }: { n: number | null | undefined; active?: boolean; color?: BadgeColor; tone?: 'bad' | 'warn' }) {
  const v = n ?? 0
  const c: BadgeColor = color || (tone === 'bad' ? 'red' : tone === 'warn' ? 'amber' : 'teal')
  return (
    <span className={`ml-1.5 inline-flex items-center justify-center min-w-[20px] h-[18px] px-1.5 rounded-full ring-1 ring-inset text-[11px] font-semibold tabular-nums leading-none
      ${BADGE[c][active ? 1 : 0]} ${v === 0 && !active ? 'opacity-55' : ''}`}>{v.toLocaleString('en-IN')}</span>
  )
}
