import { useEffect, useState } from 'react'
import { Check, Cpu, Loader2, Minus, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, useApi } from '../../lib/api'

const QUEUE_NOTE: Record<string, string> = { claims: 'Claim processing', evals: 'Evaluation cases, eval hook', policies: 'Policy compiles', starr: 'Decisions to Starr, retries' }

/** Job worker concurrency: how many jobs each worker process runs at once. Applies within ~5 s, no restart. */
export default function WorkersCard() {
  const { data, reload } = useApi<any>('/api/ops/workers', { poll: 3000 })
  const [n, setN] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (data && n === null) setN(data.concurrency) }, [data, n])
  if (!data || n === null) return <div className="card p-6 text-ink-3 text-[13px]">Loading…</div>
  const dirty = n !== data.concurrency
  const clamp = (v: number) => Math.max(data.min, Math.min(data.max, v || data.min))
  const p = data.this_process

  async function save() {
    setBusy(true); setMsg(null)
    try {
      await api('/api/ops/workers', { method: 'PUT', json: { concurrency: n } })
      setMsg({ ok: true, text: `Saved. Workers move to ${n} within a few seconds; a worker that is mid-job finishes it first.` })
      reload()
    } catch (e: any) { setMsg({ ok: false, text: e.message }) } finally { setBusy(false) }
  }

  return (
    <div className="grid lg:grid-cols-[minmax(0,640px)_minmax(0,1fr)] gap-6 items-start">
      <div className="card overflow-hidden">
        <div className="card-head">
          <h3 className="card-title flex items-center gap-2"><Cpu size={15} className="text-ink-3" />Worker concurrency</h3>
          <span className="text-[12px] text-ink-3">now: {data.concurrency} per worker{!data.saved && ' (default)'}</span>
        </div>
        <div className="p-5 space-y-4">
          <p className="text-[13px] text-ink-2 leading-relaxed">How many jobs each worker runs at the same time (its pool size): claim processing, evaluation cases, policy compiles and sending decisions to Starr. Saving resizes running workers.</p>
          <div className="flex items-center gap-3">
            <div className="inline-flex items-center rounded-[6px] border hair bg-paper">
              <button type="button" className="px-2.5 h-9 text-ink-3 hover:text-ink disabled:opacity-40" disabled={n <= data.min} onClick={() => setN(clamp(n - 1))} aria-label="Fewer"><Minus size={14} /></button>
              <input type="number" min={data.min} max={data.max} value={n} onChange={e => setN(clamp(+e.target.value))}
                className="w-14 h-9 text-center num text-[15px] font-semibold bg-transparent border-x hair outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none" />
              <button type="button" className="px-2.5 h-9 text-ink-3 hover:text-ink disabled:opacity-40" disabled={n >= data.max} onClick={() => setN(clamp(n + 1))} aria-label="More"><Plus size={14} /></button>
            </div>
            <span className="text-[12.5px] text-ink-3">per worker · {data.min}–{data.max} · default {data.default} (<span className="font-mono">WORKER_CONCURRENCY</span>)</span>
            <button type="button" className="btn btn-primary ml-auto" disabled={busy || !dirty} onClick={save}>{busy && <Loader2 size={14} className="animate-spin" />}Save</button>
          </div>
          <ul className="text-[12.5px] text-ink-3 space-y-1.5 leading-relaxed">
            <li>More workers clear a backlog faster, for example a 20-claim evaluation run, but send more calls to the model provider at once. Stay within its rate limit.</li>
            <li>Applies within about 5 seconds without a restart. When lowering, a worker that is mid-job finishes it first.</li>
          </ul>
          {msg && <div className={`text-[12.5px] rounded-lg px-3 py-2 flex items-start gap-2 ${msg.ok ? 'bg-good-soft text-good' : 'bg-signal-soft text-signal'}`}>{msg.ok && <Check size={14} className="mt-0.5 shrink-0" />}{msg.text}</div>}
        </div>
      </div>

      <div className="card overflow-hidden">
        <div className="card-head"><h3 className="card-title">Right now</h3><Link to="/logs" className="text-[12.5px] text-ledger hover:underline">Job logs</Link></div>
        <table className="tbl [&_td]:align-middle">
          <thead><tr><th>Queue</th><th>Carries</th><th className="r">Running</th><th className="r">Waiting</th></tr></thead>
          <tbody>
            {Object.entries(data.queues || {}).map(([q, v]: any) => (
              <tr key={q}>
                <td className="font-mono text-[12.5px]">{q}</td>
                <td className="text-[12.5px] text-ink-3">{QUEUE_NOTE[q] || ''}</td>
                <td className="r num">{v.running}</td>
                <td className={`r num ${v.queued ? 'text-ochre font-medium' : ''}`}>{v.queued}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="px-5 py-4 border-t hair text-[12.5px] text-ink-3 leading-relaxed space-y-2">
          {data.backend === 'celery' ? (
            <>
              <div>Jobs go through <b className="text-ink-2">Redis</b> to Celery workers.</div>
              {data.celery_workers === null || data.celery_workers.length === 0
                ? <div className="rounded-[6px] bg-ochre-soft text-ochre px-3 py-2">No Celery worker is answering. Start one with <span className="font-mono">make worker</span> (or the worker services in Docker); queued jobs wait until a worker is up.</div>
                : <ul className="space-y-1">{data.celery_workers.map((w: any) => (
                    <li key={w.name} className="flex flex-wrap items-center gap-x-3"><span className="w-2 h-2 rounded-full bg-good" /><span className="font-mono text-ink-2">{w.name}</span>
                      <span>{w.busy}/{w.pool} busy</span><span className="font-mono text-ink-4">{w.queues.join(', ')}</span></li>))}</ul>}
            </>
          ) : (
            <>
              <div>Jobs are queued in <b className="text-ink-2">Postgres</b>: workers take them straight from the jobs table, each job on exactly one worker. No Redis.{p ? ` This API also runs ${p.alive} worker threads.` : ''}</div>
              {!data.db_workers?.length
                ? (!p && (data.worker_mode === 'on_demand'
                  ? <div className="rounded-[6px] bg-paper-2 text-ink-3 px-3 py-2">No worker is running. Workers start on demand: one starts within about half a minute of a job being queued, and once every 10 minutes for retries and the Starr sweep. It stops after 30 seconds without work, so it costs nothing while idle.</div>
                  : <div className="rounded-[6px] bg-ochre-soft text-ochre px-3 py-2">No worker has reported in the last minute. Start one with <span className="font-mono">make worker</span> (or the worker services in Docker); queued jobs wait until a worker is up.</div>))
                : <ul className="space-y-1">{data.db_workers.map((w: any) => (
                    <li key={w.name} className="flex flex-wrap items-center gap-x-3"><span className="w-2 h-2 rounded-full bg-good" /><span className="font-mono text-ink-2">{w.name}</span>
                      <span>{w.busy}/{w.pool} busy</span><span className="font-mono text-ink-4">{w.queues.join(', ')}</span></li>))}</ul>}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
