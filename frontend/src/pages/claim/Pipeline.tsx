import { RotateCcw } from 'lucide-react'
import { api } from '../../lib/api'
import { STEP_LABELS } from '../../lib/format'
import { StatusDot } from '../../components/ui'

/* =========================== pipeline (processing) =========================== */
export function Pipeline({ c, reload, pages }: { c: any; reload: () => void; pages: any[] }) {
  return (
    <div className="max-w-[960px] mx-auto py-8 px-5 lg:px-8">
      <div className="card p-6">
        <div className="kicker mb-1">{c.status === 'failed' ? 'Processing stopped' : 'Assessing claim'}</div>
        <h2 className="text-[19px] font-semibold tracking-[-0.015em] mb-5">
          {c.status === 'failed' ? <span className="text-signal">A step failed. Fix the cause and retry.</span> : <>Reading {pages.length || 'the'} pages and checking every rupee…</>}
        </h2>
        <ol className="divide-y divide-[var(--color-rule)] border-y hair">
          {c.steps.map((s: any, i: number) => (
            <li key={s.step} className="grid grid-cols-[28px_150px_minmax(0,1fr)_64px] items-baseline gap-3 py-3">
              <span className="num text-ink-4 text-[12px]">{String(i + 1).padStart(2, '0')}</span>
              <span className="flex items-center gap-2"><StatusDot status={s.status} /><span className={s.status === 'pending' ? 'text-ink-3' : 'font-medium'}>{STEP_LABELS[s.step] || s.step}</span></span>
              <span className="text-[13px] text-ink-2 min-w-0">
                {s.error ? <span className="text-signal break-words">{s.error}</span> : s.detail}
                {s.attempts > 1 && <span className="text-ochre ml-2">attempt {s.attempts}</span>}
                {s.status === 'running' && <span className="relative block h-[3px] mt-2 rounded-full bg-paper-3 overflow-hidden sweep" />}
              </span>
              <span className="num text-right text-[12.5px] text-ink-3">{s.latency_ms ? `${(s.latency_ms / 1000).toFixed(1)}s` : ''}</span>
            </li>
          ))}
        </ol>
        {c.status === 'failed' && (
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <button className="btn btn-primary" onClick={async () => { await api(`/api/claims/${c.id}/retry`, { method: 'POST' }); reload() }}><RotateCcw size={14} />Retry failed steps</button>
            <span className="text-[12.5px] text-ink-3">Pages already read are kept; only failed work runs again.</span>
          </div>
        )}
        {pages.length > 0 && (
          <div className="mt-6 grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 gap-3">
            {pages.map(p => (
              <div key={p.id} className="text-[11.5px] text-ink-3">
                <div className="aspect-[3/4] bg-paper-2 border hair rounded-lg overflow-hidden relative">
                  <img src={`/api/claims/pages/${p.id}/image`} className="w-full h-full object-cover object-top" />
                  {p.status !== 'done' && <div className="absolute inset-0 bg-paper/60 grid place-items-center"><StatusDot status={p.status === 'failed' ? 'failed' : 'running'} /></div>}
                </div>
                <div className="mt-1 truncate capitalize">{p.page_type || '…'}</div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
