import { type ReactNode } from 'react'
import { useApi } from '../lib/api'
import { rupees } from '../lib/format'

/* =========================== policy =========================== */
export function tenure(from?: string | null, to?: string | null) {
  if (!from) return null
  const a = new Date(from), b = to ? new Date(to) : new Date()
  let m = (b.getFullYear() - a.getFullYear()) * 12 + (b.getMonth() - a.getMonth())
  if (b.getDate() < a.getDate()) m -= 1
  const days = Math.round((+b - +a) / 864e5)
  return { months: m, days, text: m >= 12 ? `${Math.floor(m / 12)} yr${m >= 24 ? 's' : ''}${m % 12 ? ` ${m % 12} mo` : ''}` : m > 0 ? `${m} mo` : `${days} days` }
}

export type Term = { label: string; value: ReactNode; clause?: string; check?: { ok: boolean; text: string } }

export function usePolicyTerms(c: any) {
  const p = c.policy || {}
  const f = c.facts || {}
  const { data: packs } = useApi<any[]>('/api/rules/packs')
  const pack = packs?.find(x => x.key === c.adjudication?.pack)
  const si = Number(p.sum_insured || 0)
  const t = tenure(p.first_policy_start_date, f.admission_date)
  const age = p.age ?? f.patient_age
  const terms: Term[] = []
  let room: string | null = null
  const perDay = (x: any) => x?.pct_of_si ? si * x.pct_of_si / 100 : x?.amount ?? null
  for (const r of pack?.rules || []) {
    if (r.use === 'room_rent_cap') {
      const n = perDay(r.normal), i = perDay(r.icu)
      if (n != null) room = `₹${rupees(n)}/day`
      terms.push({ label: 'Room rent', value: n != null ? <>₹{rupees(n)}/day{r.normal?.pct_of_si && <span className="text-ink-3"> · {r.normal.pct_of_si}% of SI</span>}</> : '—', clause: r.clause })
      if (r.icu) terms.push({ label: 'ICU', value: i != null ? <>₹{rupees(i)}/day{r.icu?.pct_of_si && <span className="text-ink-3"> · {r.icu.pct_of_si}% of SI</span>}</> : '—', clause: r.clause })
    } else if (r.use === 'co_pay') {
      const applies = r.when?.age_gte ? age != null && age >= r.when.age_gte : true
      terms.push({
        label: 'Co-pay', clause: r.clause,
        value: <>{r.percent}%{r.when?.age_gte ? <span className="text-ink-3"> if age ≥ {r.when.age_gte}</span> : null}</>,
        check: { ok: !applies, text: applies ? `${r.percent}% co-pay applies` : 'No co-pay' },
      })
    } else if (r.use === 'waiting_period') {
      const initial = r.id === 'initial_wait'
      const need = r.days ?? (r.months ? r.months * 30.4 : 0)
      const served = t ? t.days >= need : null
      terms.push({
        label: initial ? 'Initial wait' : 'Disease wait', clause: r.clause,
        value: <>{r.days ? `${r.days} days` : `${r.months} months`}{r.conditions ? <span className="text-ink-3"> · {r.conditions.length} conditions</span> : r.except?.length ? <span className="text-ink-3"> · except {r.except.join(', ')}</span> : null}</>,
        check: served === null ? undefined : { ok: served, text: `${initial ? `${r.days ?? r.months}-${r.days ? 'day' : 'month'} wait` : `${r.months ?? r.days}-${r.months ? 'month' : 'day'} disease wait`} ${served ? 'served' : 'not served'}` },
      })
    } else if (r.use === 'sub_limit') {
      terms.push({ label: `${r.condition[0].toUpperCase()}${r.condition.slice(1)}`, value: <>₹{rupees(r.amount)}{r.per ? <span className="text-ink-3"> per {r.per}</span> : null}</>, clause: r.clause })
    } else if (r.use === 'non_payables') {
      terms.push({ label: 'Non-payables', value: <>{r.items.length} items excluded</>, clause: r.clause })
    } else if (r.use === 'proportional_deduction') {
      terms.push({ label: 'Proportionate', value: <span className="text-ink-2">Linked charges scale with room rent</span>, clause: r.clause })
    }
  }
  return { p, f, pack, packs, si, t, age, terms, room }
}
