import { useState } from 'react'
import { StatusDot } from '../../components/ui'
import { ConnectionForm } from './ConnectionForm'

/* ================================ connections ================================ */
export function RegionMark({ r }: { r: string }) {
  const c = r === 'india' ? 'border-ledger/40 text-ledger' : r === 'local' ? 'border-ink-3/50 text-ink-2' : 'border-ochre/50 text-ochre'
  return <span className={`font-mono text-[10.5px] px-1 border rounded ${c}`}>{r === 'india' ? 'IN' : r === 'local' ? 'LOCAL' : 'GLOBAL'}</span>
}

export function Connections({ data, reload }: { data: any; reload: () => void }) {
  const [sel, setSel] = useState<string>(data.connections.find((c: any) => c.configured)?.name || data.connections[0]?.name)
  const conn = data.connections.find((c: any) => c.name === sel)
  return (
    <div className="grid grid-cols-[300px_minmax(0,1fr)] gap-4 items-start [&>*:last-child]:bg-paper [&>*:last-child]:border [&>*:last-child]:border-rule [&>*:last-child]:rounded-[16px] [&>*:last-child]:p-6 [&>*:last-child]:shadow-[0_1px_1px_rgba(60,36,20,.03),0_6px_20px_-10px_rgba(60,36,20,.10)]">
      <aside className="card overflow-hidden">
        <ul className="[&>li:last-child>button]:border-b-0">
          {data.connections.map((c: any) => {
            const t = c.last_test
            return (
              <li key={c.name}>
                <button onClick={() => setSel(c.name)}
                  className={`w-full text-left px-3.5 py-3 border-b hair flex items-start gap-2.5 ${sel === c.name ? 'bg-paper-2' : 'hover:bg-paper-2'}`}>
                  <span className="mt-[5px]"><StatusDot status={t ? (t.ok ? 'done' : 'failed') : c.configured ? 'ready' : 'pending'} /></span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-2"><span className="text-[13px] font-medium truncate">{c.label}</span><span className="ml-auto"><RegionMark r={c.region} /></span></span>
                    <span className="block text-[11px] text-ink-3 truncate">
                      {t ? (t.ok ? `Tested ✓ ${t.model}` : 'Last test failed') : c.configured ? 'Credentials present · not tested' : 'Not set up'}
                      {!c.builtin && <span className="font-mono"> · {c.name}</span>}
                    </span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      </aside>
      <section className="min-w-0">
        {conn && <ConnectionForm key={conn.name} c={conn} regions={data.regions} reload={reload} onDeleted={() => { reload(); setSel(data.connections[0].name) }} />}
      </section>
    </div>
  )
}
