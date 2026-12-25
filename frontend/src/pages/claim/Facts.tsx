import { type ReactNode } from 'react'
import { Building2, CalendarRange, CornerDownRight, FileText, Stethoscope, UserRound } from 'lucide-react'
import { type SourceRef } from '../../lib/api'
import { dateFmt, rupees } from '../../lib/format'
import { Money, Pill } from '../../components/ui'
import { type Jump } from './types'
import { Card } from './Parts'
import { SourceLink } from './DecisionChecks'

/* =========================== facts =========================== */
export function Fact({ label, value, s, jump, note, warn }: { label: string; value: any; s?: SourceRef | null; jump: Jump; note?: string; warn?: boolean }) {
  return (
    <div className="grid grid-cols-[96px_minmax(0,1fr)_auto] gap-3 py-2 items-start">
      <div className="text-[12.5px] text-ink-3 pt-px">{label}</div>
      <div className="min-w-0">
        <div className={`text-[13.5px] ${warn ? 'text-signal font-medium' : 'text-ink'}`}>{value ?? <span className="text-ink-4">—</span>}</div>
        {note && <div className={`text-[12px] mt-0.5 leading-snug ${warn ? 'text-signal' : 'text-ink-3'}`}>{note}</div>}
      </div>
      <div className="shrink-0 -mt-0.5"><SourceLink s={s} label={label} jump={jump} /></div>
    </div>
  )
}

export function FactGroup({ title, icon: Icon, children }: { title: string; icon: any; children: ReactNode }) {
  return (
    <div className="px-5 py-3.5">
      <div className="section-label flex items-center gap-1.5 mb-1"><Icon size={13} strokeWidth={2} />{title}</div>
      {children}
    </div>
  )
}

export function Facts({ c, jump, pages }: { c: any; jump: Jump; pages: any[] }) {
  const f = c.facts || {}
  const src = f.sources || {}
  const p = c.policy || {}
  const lineSum = (f.line_items || []).reduce((a: number, l: any) => a + Number(l.amount), 0)
  const printed = f.printed_total !== null && f.printed_total !== undefined ? Number(f.printed_total) : null
  const mismatch = printed !== null && Math.abs(printed - lineSum) > 1
  const counts: Record<string, number> = {}
  pages.forEach(pg => { counts[pg.page_type || '?'] = (counts[pg.page_type || '?'] || 0) + 1 })
  return (
    <Card title="Extracted information" icon={FileText} pad={false} aside="Click a source to open the page">
      <div className="divide-y divide-[var(--color-rule)]">
        <FactGroup title="Patient" icon={UserRound}>
          <Fact label="Name" value={f.patient_name} s={src.patient_name} jump={jump} />
          <Fact label="Age" value={f.patient_age} s={src.patient_age} jump={jump} note={p.date_of_birth ? `Policy date of birth ${dateFmt(p.date_of_birth)}` : undefined} />
          <Fact label="Sex" value={f.gender} s={src.patient_sex} jump={jump} />
        </FactGroup>
        <FactGroup title="Stay" icon={CalendarRange}>
          <Fact label="Admitted" value={dateFmt(f.admission_date)} s={src.admission_date} jump={jump} />
          <Fact label="Discharged" value={dateFmt(f.discharge_date)} s={src.discharge_date} jump={jump}
            warn={!!f.printed_discharge_date} note={f.printed_discharge_date ? `Printed as ${dateFmt(f.printed_discharge_date)}, before admission` : undefined} />
          <Fact label="Room" value={f.room?.description || (f.room?.rate_per_day ? `₹${rupees(f.room.rate_per_day)}/day × ${f.room.days ?? '?'}` : null)} s={src.room} jump={jump} />
        </FactGroup>
        <FactGroup title="Clinical" icon={Stethoscope}>
          <Fact label="Diagnosis" value={f.diagnosis} s={src.diagnosis} jump={jump} />
          <Fact label="Procedure" value={f.procedure} s={src.procedure} jump={jump} />
          <Fact label="Context" value={<span className="capitalize">{[...(f.conditions || []), f.is_accident ? 'accident' : null].filter(Boolean).join(', ') || 'illness'}</span>} jump={jump} s={null} />
        </FactGroup>
        <FactGroup title="Bill" icon={Building2}>
          <Fact label="Bill number" value={f.bill_number && <span className="font-mono text-[13px]">{f.bill_number}</span>} s={src.bill_number} jump={jump} />
          <Fact label="Hospital" value={f.hospital} s={src.hospital} jump={jump} />
          <Fact label="Printed total" value={<Money v={printed} />} s={src.printed_total} jump={jump} warn={mismatch}
            note={printed === null ? undefined : mismatch ? `Line items add up to ₹${rupees(lineSum)}, a difference of ₹${rupees(printed - lineSum)}. The line sum is used.` : `Matches the line items (₹${rupees(lineSum)}).`} />
        </FactGroup>
      </div>

      {(f.identities || []).length > 0 && (
        <div className="border-t hair">
          <div className="px-5 pt-3.5 pb-1 section-label flex items-center gap-1.5"><UserRound size={13} strokeWidth={2} />Identity across documents</div>
          <div className="divide-y divide-[var(--color-rule)]">
            {[{ page_type: 'core', name: p.member_name, age: p.age, date_of_birth: p.date_of_birth }, ...f.identities].map((i: any, k: number) => (
              <div key={k} className="px-5 py-2 grid grid-cols-[96px_minmax(0,1fr)_auto] gap-3 text-[13px] items-center">
                <span className="text-ink-3 capitalize">{i.page_type === 'core' ? 'Core record' : i.page_type}</span>
                <span className="truncate">{i.name || '—'}{i.age ? <span className="text-ink-3"> · {i.age} y</span> : null}{i.date_of_birth ? <span className="text-ink-3"> · {i.date_of_birth}</span> : null}</span>
                {i.source ? <SourceLink s={i.source} label={`${i.page_type} name`} jump={jump} /> : <span />}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="px-5 py-3.5 border-t hair flex flex-wrap items-center gap-2 text-[12.5px] text-ink-3">
        <span>Pages read:</span>
        {Object.entries(counts).map(([k, v]) => <Pill key={k} tone="neutral" className="capitalize">{v} {k}</Pill>)}
      </div>
      {(f.notes || []).length > 0 && (
        <ul className="px-5 pb-4 space-y-1.5">
          {f.notes.map((n: string, i: number) => <li key={i} className="text-[12.5px] text-ink-2 flex gap-2"><CornerDownRight size={13} className="mt-0.5 shrink-0 text-ink-4" />{n}</li>)}
        </ul>
      )}
    </Card>
  )
}
