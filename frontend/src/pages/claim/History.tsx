import { ChevronRight } from 'lucide-react'
import { useApi } from '../../lib/api'
import { timeFmt } from '../../lib/format'
import { DecisionMark, Money, Mono, StatusDot } from '../../components/ui'
import { Card } from './Parts'

/* =========================== history =========================== */
export function History({ c }: { c: any }) {
  const { data: audit } = useApi<any[]>(`/api/claims/${c.id}/audit`)
  return (
    <Card title="Decision history" aside={`${c.decisions.length} version${c.decisions.length === 1 ? '' : 's'}`}>
      <ol className="relative border-l-2 border-rule ml-2 space-y-4">
        {[...c.decisions].reverse().map((d: any) => {
          const ob = c.outbox.find((o: any) => o.version === d.version)
          return (
            <li key={d.version} className="pl-5 relative">
              <span className={`absolute -left-[7px] top-1 w-3 h-3 rounded-full ring-4 ring-paper ${d.actor === 'system' ? 'bg-ink-4' : 'bg-ledger'}`} />
              <div className="flex flex-wrap items-center gap-2 text-[13px]">
                <span className="font-semibold">v{d.version}</span>
                <span className="text-ink-2">{d.actor === 'system' ? 'System recommendation' : `${d.actor} · ${d.kind}`}</span>
                <DecisionMark d={d.decision} /><Money v={d.payable_amount} className="font-medium" />
                <span className="text-ink-4 text-[12px] sm:ml-auto">{timeFmt(d.created_at)}</span>
              </div>
              {d.reason && d.actor !== 'system' && <div className="text-[12.5px] text-ink-3 mt-1">“{d.reason}”{d.reason_code && <span className="font-mono ml-1.5">[{d.reason_code}]</span>}</div>}
              {ob && (
                <div className="text-[12px] mt-1 flex items-center gap-1.5 text-ink-3">
                  <StatusDot status={ob.status === 'confirmed' ? 'done' : ob.status === 'failed' || ob.status === 'mismatch' ? 'failed' : 'running'} />
                  Starr: {ob.status}{ob.reference_number && <> · ref <Mono className="text-[11.5px] text-ink-2">{ob.reference_number}</Mono></>}{ob.attempts > 1 && ` · ${ob.attempts} attempts`}
                  {ob.last_error && <span className="text-signal truncate" title={ob.last_error}>· {ob.last_error.slice(0, 60)}</span>}
                </div>
              )}
            </li>
          )
        })}
      </ol>
      {audit && (
        <details className="mt-5 group">
          <summary className="cursor-pointer text-[13px] text-ink-2 hover:text-ink list-none flex items-center gap-1.5"><ChevronRight size={14} className="group-open:rotate-90 transition-transform" />Audit trail · {audit.length} events</summary>
          <ul className="mt-2 divide-y divide-[var(--color-rule)] text-[12.5px]">
            {audit.map(a => (
              <li key={a.id} className="grid grid-cols-[130px_minmax(0,1fr)_auto] gap-3 py-2">
                <span className="text-ink-3">{timeFmt(a.at)}</span>
                <span className="truncate"><span className="text-ink-2">{a.actor}</span> · {a.action.replace(/_/g, ' ')}</span>
                <Mono className="text-[11px] text-ink-4">{a.hash}</Mono>
              </li>
            ))}
          </ul>
        </details>
      )}
    </Card>
  )
}
