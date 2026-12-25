import type { ReactNode } from 'react'
import { PLAN_NAMES } from '../../lib/format'
import { Pill } from '../ui'

export const planName = (p: string, names?: Record<string, string>) => names?.[p]?.replace(/^Starr /, '') || PLAN_NAMES[p] || p

const inr = (n: number) => '₹' + Number(n).toLocaleString('en-IN')
const lim = (x: any) => x?.amount ? `${inr(x.amount)}/day` : x?.pct_of_si != null ? `${x.pct_of_si}% of SI/day` : '—'

const whenText = (w: Record<string, unknown>) => Object.entries(w).map(([k, v]) =>
  `${k.replace('_gte', ' ≥').replace('_lt', ' <').replace(/_/g, ' ')} ${v}`).join(', ')

/** Plain-language parameters of a rule, as chips. */
export function ruleFacts(r: any): { k: string; v: ReactNode }[] {
  switch (r.use) {
    case 'waiting_period':
      return r.days
        ? [{ k: 'Wait', v: `${r.days} days` }, ...(r.except?.length ? [{ k: 'Except', v: r.except.join(', ') }] : [])]
        : [{ k: 'Wait', v: `${r.months} months` }, { k: 'Conditions', v: r.conditions?.join(', ') }]
    case 'non_payables': return [{ k: `${r.items?.length || 0} items`, v: r.items?.join(', ') }]
    case 'room_rent_cap': return [{ k: 'Normal room', v: lim(r.normal) }, ...(r.icu ? [{ k: 'ICU', v: lim(r.icu) }] : [])]
    case 'proportional_deduction': return [{ k: 'Scales', v: r.applies_to?.map((x: string) => x.replace('_', ' ')).join(', ') }]
    case 'sub_limit': return [{ k: r.condition, v: `${inr(r.amount)}${r.per ? ' per ' + r.per : ''}` }]
    case 'co_pay': return [{ k: 'Member pays', v: `${r.percent}%` }, { k: 'When', v: r.when ? Object.entries(r.when).map(([k, v]) => `${k.replace('_gte', ' ≥').replace('_lt', ' <').replace('_', ' ')} ${v}`).join(', ') : 'every claim' }]
    case 'sum_insured_limit': return [{ k: 'Cap', v: 'total at sum insured' }]
    case 'percent_cap': return [{ k: 'Limit', v: r.percent != null ? `${r.percent}%` : inr(r.amount) }, ...(r.when ? [{ k: 'When', v: JSON.stringify(r.when) }] : [])]
    case 'exclude_category': return [{ k: 'Excludes', v: r.categories?.join(', ') }]
    case 'benefit_limit': return [
      { k: 'For', v: r.lines ? [...(r.lines.categories || []).map((x: string) => x.replace('_', ' ')), ...(r.lines.match || []).map((w: string) => `“${w}”`)].join(', ') : 'whole claim' },
      { k: 'Limit', v: [r.limit?.amount != null && inr(r.limit.amount), r.limit?.pct_of_si != null && `${r.limit.pct_of_si}% of SI`,
        r.limit?.pct != null && `${r.limit.pct}% of the charges`, r.limit?.per_day != null && `${inr(r.limit.per_day)}/day`].filter(Boolean).join(' or ') + (Object.keys(r.limit || {}).length > 1 ? ', whichever is less' : '') },
      ...(r.when ? [{ k: 'When', v: whenText(r.when) }] : [])]
    case 'officer_check': return [{ k: 'Officer checks', v: r.check }, ...(r.when ? [{ k: 'When', v: whenText(r.when) }] : [])]
    default: return Object.entries(r).filter(([k]) => !['use', 'clause', 'id'].includes(k)).map(([k, v]) => ({ k, v: typeof v === 'object' ? JSON.stringify(v) : String(v) }))
  }
}

export function Chips({ r }: { r: any }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {ruleFacts(r).map((f, i) => (
        <span key={i} className="inline-flex max-w-full items-baseline gap-1.5 rounded-lg border hair bg-paper-2 px-2 py-1 text-[12.5px]">
          <span className="text-ink-3 shrink-0 capitalize">{f.k}</span>
          <span className="text-ink font-medium min-w-0">{f.v}</span>
        </span>
      ))}
    </div>
  )
}

export const RUN_TONE: Record<string, 'neutral' | 'blue' | 'info' | 'good' | 'warn' | 'bad' | 'violet'> = {
  queued: 'neutral', running: 'info', review: 'warn', unchanged: 'neutral', published: 'good', discarded: 'neutral', failed: 'bad',
}
export const RUN_TEXT: Record<string, string> = {
  queued: 'Queued', running: 'Running', review: 'Ready to review', unchanged: 'No change', published: 'Published', discarded: 'Discarded', failed: 'Failed',
}
export function RunPill({ s }: { s: string }) {
  return <Pill tone={RUN_TONE[s] || 'neutral'}>{RUN_TEXT[s] || s}</Pill>
}

const PACK_TONE: Record<string, 'good' | 'warn' | 'info' | 'neutral'> = { live: 'good', active: 'good', draft: 'warn', scheduled: 'info' }
export function PackStatus({ s }: { s: string }) {
  return <Pill tone={PACK_TONE[s] || 'neutral'}>{s === 'live' ? '● live' : s}</Pill>
}

/** Eight dots, one per pipeline step. */
export function MiniSteps({ steps }: { steps: any[] }) {
  return (
    <span className="inline-flex items-center gap-[3px]" aria-label="pipeline progress">
      {steps.map(s => (
        <span key={s.key} title={`${s.label}: ${s.status}`}
          className={`h-1.5 w-3.5 rounded-full ${s.status === 'done' ? 'bg-good' : s.status === 'running' ? 'bg-info animate-pulse' : s.status === 'failed' ? 'bg-signal' : s.status === 'skipped' ? 'bg-rule-strong' : 'bg-paper-3 ring-1 ring-inset ring-[var(--color-rule)]'}`} />
      ))}
    </span>
  )
}

export function Segmented<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { v: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex p-1 rounded-xl bg-paper-3 border hair">
      {options.map(o => (
        <button key={o.v} type="button" onClick={() => onChange(o.v)}
          className={`px-3 h-8 rounded-lg text-[13px] whitespace-nowrap inline-flex items-center gap-1.5 transition-colors ${value === o.v ? 'bg-paper text-ink font-medium shadow-[0_1px_2px_rgba(40,25,15,.12)]' : 'text-ink-3 hover:text-ink'}`}>
          {o.label}
        </button>
      ))}
    </div>
  )
}
