import { useEffect, useState } from 'react'
import { X, ArrowRight } from 'lucide-react'
import { api } from '../../lib/api'
import { TASK_LABELS } from '../../constants/labels'

/* ================================ profiles ================================ */
export function useModelList(conn: string | undefined) {
  const [list, setList] = useState<string[]>([])
  useEffect(() => {
    if (!conn) return
    api<any>(`/api/ai/connections/${conn}/models`).then(r => setList(r.models.map((m: any) => m.id))).catch(() => setList([]))
  }, [conn])
  return list
}

export function ModelInput({ conn, value, onChange }: { conn: string; value: string; onChange: (v: string) => void }) {
  const list = useModelList(conn)
  const id = `models-${conn}`
  return (
    <>
      <input list={id} className="field font-mono text-[12px] w-full" value={value} onChange={e => onChange(e.target.value)} placeholder="model id" />
      <datalist id={id}>{list.map(m => <option key={m} value={m} />)}</datalist>
    </>
  )
}

export function Routing({ providers, tasks, setTasks }: { providers: string[]; tasks: any; setTasks: (t: any) => void }) {
  return (
    <table className="w-full text-[12.5px]">
      <thead><tr className="eyebrow"><td className="pb-1.5 w-[180px]">Task</td><td className="pb-1.5">Primary</td><td className="pb-1.5">Then fall back to</td></tr></thead>
      <tbody>
        {Object.keys(TASK_LABELS).map(t => {
          const r = tasks[t] || { provider: providers[0], fallback: [] }
          const rest = providers.filter(p => p !== r.provider && !(r.fallback || []).includes(p))
          return (
            <tr key={t} className="border-t hair">
              <td className="py-2 text-ink-2">{TASK_LABELS[t]}</td>
              <td className="py-2 pr-3">
                <select className="field font-mono text-[12px] w-full" value={r.provider || ''} onChange={e => setTasks({ ...tasks, [t]: { provider: e.target.value, fallback: (r.fallback || []).filter((x: string) => x !== e.target.value) } })}>
                  {providers.map(p => <option key={p} value={p}>{p}</option>)}
                </select>
              </td>
              <td className="py-2">
                <span className="flex flex-wrap items-center gap-1.5">
                  {(r.fallback || []).map((f: string) => (
                    <span key={f} className="inline-flex items-center gap-1 font-mono text-[11.5px] border border-rule-strong px-1.5 h-6 rounded bg-paper">
                      <ArrowRight size={10} className="text-ink-4" />{f}
                      <button className="text-ink-4 hover:text-signal" onClick={() => setTasks({ ...tasks, [t]: { ...r, fallback: r.fallback.filter((x: string) => x !== f) } })}><X size={11} /></button>
                    </span>
                  ))}
                  {rest.length > 0 && (
                    <select className="field h-6 text-[11.5px] w-28" value="" onChange={e => e.target.value && setTasks({ ...tasks, [t]: { ...r, fallback: [...(r.fallback || []), e.target.value] } })}>
                      <option value="">+ fallback</option>{rest.map(p => <option key={p} value={p}>{p}</option>)}
                    </select>
                  )}
                </span>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
