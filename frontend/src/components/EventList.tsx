import { useState, type ReactNode } from 'react'
import { Check, ChevronRight, Copy } from 'lucide-react'
import { cost, ms, num, toDate } from '../lib/format'

export type LogEvent = {
  id: number; at: string; job_id?: number | null; step?: string | null; kind: string; level: string
  message: string; data?: Record<string, any> | null; duration_ms?: number | null; cost_inr?: number | null
}

export const KINDS: { key: string; label: string }[] = [
  { key: 'step', label: 'Steps' }, { key: 'page', label: 'Pages' }, { key: 'ai', label: 'Model calls' },
  { key: 'core', label: 'Starr core' }, { key: 'rule', label: 'Rules' }, { key: 'fraud', label: 'Fraud' },
  { key: 'decision', label: 'Decisions' }, { key: 'job', label: 'Jobs' },
]

const KIND_TONE: Record<string, string> = {
  ai: 'bg-violet-soft text-violet', core: 'bg-ledger-soft text-ledger', rule: 'bg-paper-3 text-ink-2', fraud: 'bg-signal-soft text-signal',
  decision: 'bg-good-soft text-good', page: 'bg-ochre-soft text-ochre', step: 'bg-paper-3 text-ink-3', job: 'bg-paper-3 text-ink-3',
}
const KIND_SHORT: Record<string, string> = { ai: 'LLM', core: 'Starr', rule: 'Rule', fraud: 'Fraud', decision: 'Decision', page: 'Page', step: 'Step', job: 'Job' }

const LEVEL_MARK: Record<string, string> = {
  error: 'bg-signal', warn: 'bg-ochre', info: 'bg-ink-3', debug: 'bg-rule-strong',
}

function Value({ v }: { v: any }) {
  if (v === null || v === undefined || v === '') return <span className="text-ink-4">—</span>
  if (typeof v === 'boolean') return <span>{v ? 'yes' : 'no'}</span>
  if (typeof v === 'number') return <span className="font-mono">{num(v)}</span>
  if (Array.isArray(v)) {
    if (!v.length) return <span className="text-ink-4">none</span>
    if (v.every(x => typeof x !== 'object')) return <span className="font-mono">{v.join(', ')}</span>
    return <pre className="font-mono text-[11px] whitespace-pre-wrap">{JSON.stringify(v, null, 2)}</pre>
  }
  if (typeof v === 'object') return <KeyValues data={v} nested />
  return <span className="break-words">{String(v)}</span>
}

export function KeyValues({ data, nested = false }: { data: Record<string, any>; nested?: boolean }) {
  return (
    <dl className={`grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-0.5 text-[11.5px] ${nested ? '' : 'py-2'}`}>
      {Object.entries(data).map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-3 font-mono">{k}</dt>
          <dd className="text-ink-2 min-w-0"><Value v={v} /></dd>
        </div>
      ))}
    </dl>
  )
}

/* ---------- external call: request URL, payload, response ---------- */
function CopyBtn({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <button type="button" title="Copy" className="inline-flex items-center gap-1 text-[11px] text-ink-3 hover:text-ink"
      onClick={e => { e.stopPropagation(); navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1200) }) }}>
      {done ? <Check size={12} /> : <Copy size={12} />}{done ? 'Copied' : 'Copy'}
    </button>
  )
}

function Block({ title, meta, text, children }: { title: string; meta?: ReactNode; text: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border hair bg-paper overflow-hidden">
      <div className="flex items-center gap-3 px-3 h-8 border-b hair bg-paper-2">
        <span className="text-[11.5px] font-medium text-ink-2">{title}</span>
        {meta && <span className="text-[11px] text-ink-3">{meta}</span>}
        <span className="ml-auto"><CopyBtn text={text} /></span>
      </div>
      {children}
      <pre className="font-mono text-[11px] leading-[1.55] text-ink-2 whitespace-pre-wrap break-words px-3 py-2 max-h-[360px] overflow-auto">{text || '—'}</pre>
    </div>
  )
}

const asText = (v: any) => v == null ? '' : typeof v === 'string' ? v : JSON.stringify(v, null, 2)

export function HttpExchange({ h }: { h: Record<string, any> }) {
  const okStatus = typeof h.status === 'number' ? h.status < 400 : h.status === 'ok'
  const req = h.request
  const isModel = req && typeof req === 'object' && 'prompt' in req
  const reqText = isModel
    ? [req.system ? `# system\n${req.system}\n` : '', `# prompt\n${req.prompt ?? ''}`].join('\n')
    : asText(req)
  return (
    <div className="py-2.5 space-y-2.5">
      <div className="flex items-center gap-2 min-w-0 rounded-md border hair bg-paper px-3 py-1.5">
        <span className="font-mono text-[11px] font-semibold text-ledger">{h.method || 'POST'}</span>
        <span className="font-mono text-[11.5px] text-ink truncate min-w-0" title={h.url}>{h.url}</span>
        <span className="ml-auto shrink-0 flex items-center gap-3 font-mono text-[11px]">
          {h.status != null && <span className={okStatus ? 'text-good' : 'text-signal'}>{typeof h.status === 'number' ? `HTTP ${h.status}` : h.status}</span>}
          {h.duration_ms != null && <span className="text-ink-3">{ms(h.duration_ms)}</span>}
          <CopyBtn text={h.url || ''} />
        </span>
      </div>
      <Block title="Request" text={reqText}
        meta={isModel ? `${req.model} · max ${num(req.max_tokens)} tokens · temperature ${req.temperature}${req.json_output ? ' · JSON output' : ''}`
          : h.headers?.SOAPAction ? <>SOAPAction <span className="font-mono">{h.headers.SOAPAction}</span></> : null}>
        {isModel && req.images?.length > 0 && (
          <div className="px-3 pt-2 text-[11px] text-ink-3">{req.images.length} image{req.images.length > 1 ? 's' : ''} attached: {req.images.map((im: any) => `${im.mime} ${im.size}`).join(', ')}</div>
        )}
      </Block>
      {h.error && <div className="rounded-md border border-signal/30 bg-signal-soft px-3 py-2 font-mono text-[11px] text-signal whitespace-pre-wrap break-words">{h.error}</div>}
      {'response' in h && (
        <Block title="Response" text={asText(h.response)}
          meta={h.usage ? `${num(h.usage.input_tokens)} in · ${num(h.usage.output_tokens)} out tokens` : h.response_headers?.['content-type']} />
      )}
    </div>
  )
}

function rel(at: string, t0?: number) {
  if (!t0) {
    const d = toDate(at)
    return d.toLocaleTimeString('en-GB', { hour12: false }) + '.' + String(d.getMilliseconds()).padStart(3, '0').slice(0, 1)
  }
  const d = toDate(at).getTime() - t0
  return d < 0 ? '−' + ms(-d) : '+' + ms(d)
}

export function EventRow({ e, t0, showStep = false }: { e: LogEvent; t0?: number; showStep?: boolean }) {
  const [open, setOpen] = useState(false)
  const hasData = e.data && Object.keys(e.data).length > 0
  const tokens = e.kind === 'ai' && e.data ? (e.data.input_tokens || 0) + (e.data.output_tokens || 0) : 0
  return (
    <li className={`border-b hair last:border-0 ${e.level === 'debug' ? 'text-ink-3' : ''}`}>
      <button type="button" disabled={!hasData} onClick={() => setOpen(o => !o)}
        className="w-full grid grid-cols-[72px_8px_84px_minmax(0,1fr)_auto] items-baseline gap-x-3 py-1.5 text-left hover:bg-paper-2/70 disabled:hover:bg-transparent">
        <span className="font-mono text-[11px] text-ink-3 tabular-nums text-right">{rel(e.at, t0)}</span>
        <span className={`w-[7px] h-[7px] rounded-full self-center ${LEVEL_MARK[e.level] || 'bg-ink-3'}`} title={e.level} />
        <span><span className={`pill !h-[18px] !px-1.5 !text-[10.5px] ${KIND_TONE[e.kind] || 'bg-paper-3 text-ink-2'}`}>{showStep && e.step ? e.step : (KIND_SHORT[e.kind] || e.kind)}</span></span>
        <span className={`text-[12.5px] min-w-0 ${e.level === 'error' ? 'text-signal' : e.level === 'warn' ? 'text-ink' : ''}`}>
          {hasData && <ChevronRight size={11} className={`inline -mt-0.5 mr-1 text-ink-4 transition-transform ${open ? 'rotate-90' : ''}`} />}
          {e.message}
        </span>
        <span className="flex items-baseline gap-3 font-mono text-[11px] text-ink-3 tabular-nums whitespace-nowrap">
          {tokens > 0 && <span title="input + output tokens">{num(tokens)} tok</span>}
          {e.cost_inr ? <span>{cost(e.cost_inr)}</span> : null}
          {e.duration_ms != null && <span className="w-[58px] text-right">{ms(e.duration_ms)}</span>}
        </span>
      </button>
      {open && hasData && (
        <div className="ml-[180px] mr-2 mb-2 px-3 rounded-md border hair bg-paper-2">
          {e.data!.http && <HttpExchange h={e.data!.http} />}
          {Object.keys(e.data!).some(k => k !== 'http') && (
            <KeyValues data={Object.fromEntries(Object.entries(e.data!).filter(([k]) => k !== 'http'))} />
          )}
        </div>
      )}
    </li>
  )
}

export function KindFilter({ kinds, counts, on, setOn, debug, setDebug, q, setQ }: {
  kinds: typeof KINDS; counts: Record<string, number>; on: Set<string>; setOn: (s: Set<string>) => void
  debug: boolean; setDebug: (b: boolean) => void; q: string; setQ: (s: string) => void
}) {
  const toggle = (k: string) => {
    const n = new Set(on)
    if (n.has(k)) n.delete(k); else n.add(k)
    setOn(n)
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {kinds.filter(k => counts[k.key]).map(k => (
        <button key={k.key} type="button" onClick={() => toggle(k.key)}
          className={`h-[24px] px-2 text-[11.5px] border rounded-md transition-colors ${on.has(k.key) ? 'border-ledger/30 bg-ledger-soft text-ledger' : 'border-rule-strong text-ink-2 hover:border-ink-4'}`}>
          {k.label} <span className={`font-mono text-[10.5px] ${on.has(k.key) ? 'text-ledger/70' : 'text-ink-4'}`}>{counts[k.key]}</span>
        </button>
      ))}
      <label className="ml-2 flex items-center gap-1.5 text-[11.5px] text-ink-3 cursor-pointer">
        <input type="checkbox" checked={debug} onChange={e => setDebug(e.target.checked)} className="accent-[var(--color-ledger)]" />
        Show detail lines
      </label>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search messages" className="field ml-auto !h-[26px] w-[200px] text-[12px]" />
    </div>
  )
}

export function useEventFilter(events: LogEvent[]) {
  const [on, setOn] = useState<Set<string>>(new Set())
  const [debug, setDebug] = useState(false)
  const [q, setQ] = useState('')
  const counts: Record<string, number> = {}
  for (const e of events) counts[e.kind] = (counts[e.kind] || 0) + 1
  const ql = q.trim().toLowerCase()
  const keep = (e: LogEvent) =>
    (on.size === 0 || on.has(e.kind)) && (debug || e.level !== 'debug') &&
    (!ql || e.message.toLowerCase().includes(ql) || JSON.stringify(e.data || {}).toLowerCase().includes(ql))
  return { on, setOn, debug, setDebug, q, setQ, counts, keep }
}
