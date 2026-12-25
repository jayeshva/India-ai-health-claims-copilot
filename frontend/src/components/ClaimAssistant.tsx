import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { BookOpen, Check, Copy, FileText, Loader2, Send, Sparkles, TriangleAlert } from 'lucide-react'
import { api, useApi } from '../lib/api'
import { cost, ms, timeFmt } from '../lib/format'

export type DraftAction = 'approve' | 'query' | 'reject' | 'override'
type Cite = { ref: string; kind: 'page' | 'clause'; page_id?: string; page_type?: string; page_no?: number; clause?: string; text?: string }
type Msg = { id: number | string; role: 'user' | 'assistant'; author: string; mode: string; content: string; citations: Cite[];
  draft?: { action: DraftAction; text?: string } | null; model?: string | null; cost_inr?: number; latency_ms?: number; error?: string | null; at: string; pending?: boolean }

const SUGGESTED = [
  'Why is the payable amount lower than the bill?',
  'Which policy clauses were applied, and what do they say?',
  'Is there anything I should double-check before deciding?',
  'Summarise the documents in this claim.',
]
const DRAFTS: [DraftAction, string][] = [['approve', 'Accept'], ['query', 'Raise query'], ['reject', 'Reject'], ['override', 'Override']]
const ACTION_LABEL: Record<DraftAction, string> = { approve: 'accepting', query: 'raising a query', reject: 'rejecting', override: 'an override' }

/** Officer assistant for one claim. Answers only from this claim's record and cites pages [P#] and clauses [C#].
 *  Read-only: it explains and drafts; the officer decides. */
export default function ClaimAssistant({ pk, onPage, onDraft }: {
  pk: string
  onPage: (c: Cite) => void
  onDraft: (action: DraftAction, text: string) => void
}) {
  const { data, reload } = useApi<{ messages: Msg[] }>(`/api/claims/${pk}/chat`)
  const [extra, setExtra] = useState<Msg[]>([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const msgs = [...(data?.messages || []), ...extra]
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [msgs.length])

  async function send(body: { question?: string; mode?: 'ask' | 'draft'; action?: DraftAction }) {
    if (busy) return
    const text = body.mode === 'draft' ? `Draft my message for ${ACTION_LABEL[body.action!]}.` : (body.question || '').trim()
    if (body.mode !== 'draft' && text.length < 2) return
    setBusy(true); setErr(null); setQ('')
    const now = new Date().toISOString()
    setExtra([{ id: 'q', role: 'user', author: 'you', mode: body.mode || 'ask', content: text, citations: [], at: now },
              { id: 'a', role: 'assistant', author: '', mode: body.mode || 'ask', content: '', citations: [], at: now, pending: true }])
    try {
      await api(`/api/claims/${pk}/chat`, { method: 'POST', json: { question: body.question || '', mode: body.mode || 'ask', action: body.action } })
      await reload()
    } catch (e: any) { setErr(e.message) } finally { setExtra([]); setBusy(false) }
  }

  return (
    <section className="card overflow-hidden flex flex-col max-h-[calc(100vh-150px)] min-h-[520px]">
      <div className="px-4 py-2.5 border-b hair bg-paper-2 flex items-center gap-2 text-[13px] font-semibold text-ink-2 shrink-0">
        <Sparkles size={15} className="text-ledger" />Claim assistant
        <span className="ml-auto font-normal text-[11.5px] text-ink-3">answers from this claim only · never changes the decision</span>
      </div>

      <div className="flex-1 overflow-y-auto overscroll-contain px-4 py-4 space-y-4">
        {msgs.length === 0 && (
          <div className="space-y-3">
            <p className="text-[13px] text-ink-2 leading-relaxed">Ask about this claim: why an amount was reduced, what a clause says, what to check.
              Every answer cites the page <Ref r="P1" /> or clause <Ref r="C4.1" /> it comes from.</p>
            <div className="grid gap-2">
              {SUGGESTED.map(s => (
                <button key={s} type="button" onClick={() => send({ question: s })} disabled={busy}
                  className="text-left rounded-lg border hair px-3 py-2 text-[13px] text-ink-2 hover:bg-paper-2 hover:border-ledger/40">{s}</button>
              ))}
            </div>
          </div>
        )}
        {msgs.map(m => m.role === 'user'
          ? <UserBubble key={m.id} m={m} />
          : <Answer key={m.id} m={m} onPage={onPage} onDraft={onDraft} />)}
        <div ref={end} />
      </div>

      <div className="border-t hair p-3 space-y-2.5 shrink-0 bg-paper">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[12px] text-ink-3 mr-0.5">Draft my message:</span>
          {DRAFTS.map(([a, l]) => (
            <button key={a} type="button" disabled={busy} onClick={() => send({ mode: 'draft', action: a })}
              className="h-7 px-2.5 rounded-full border hair text-[12px] text-ink-2 hover:bg-ledger-soft hover:border-ledger/40 hover:text-ledger-2 disabled:opacity-50">{l}</button>
          ))}
        </div>
        <form className="flex gap-2" onSubmit={e => { e.preventDefault(); send({ question: q }) }}>
          <textarea className="field flex-1 !h-auto min-h-[40px] max-h-[120px] py-2 resize-none" rows={1} value={q} maxLength={1000}
            placeholder="Ask about this claim…" onChange={e => setQ(e.target.value)} disabled={busy}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send({ question: q }) } }} />
          <button type="submit" className="btn btn-primary self-end" disabled={busy || q.trim().length < 2} aria-label="Send">
            {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}</button>
        </form>
        {err && <div className="text-[12px] text-signal">{err}</div>}
      </div>
    </section>
  )
}

function UserBubble({ m }: { m: Msg }) {
  return (
    <div className="flex flex-col items-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-ledger-soft text-ink px-3.5 py-2 text-[13px] whitespace-pre-wrap break-words">{m.content}</div>
      <div className="text-[11px] text-ink-4 mt-1">{m.author === 'you' ? 'you' : m.author.split('@')[0]} · {timeFmt(m.at)}</div>
    </div>
  )
}

function Answer({ m, onPage, onDraft }: { m: Msg; onPage: (c: Cite) => void; onDraft: (a: DraftAction, t: string) => void }) {
  const [clause, setClause] = useState<Cite | null>(null)
  const [copied, setCopied] = useState(false)
  if (m.pending) return <div className="flex items-center gap-2 text-[13px] text-ink-3"><Loader2 size={14} className="animate-spin" />Reading the claim record…</div>
  const cites = Object.fromEntries((m.citations || []).map(c => [c.ref, c]))
  const chip = (ref: string) => {
    const c = cites[ref]
    if (!c) return null
    return c.kind === 'page'
      ? <button type="button" onClick={() => onPage(c)} title={`Open ${c.page_type || 'page'}${c.page_no ? ` page ${c.page_no}` : ''}`}
          className="inline-flex items-center gap-0.5 mx-0.5 px-1.5 h-[18px] rounded bg-ledger-soft text-ledger-2 text-[11px] font-semibold align-baseline hover:bg-ledger hover:text-paper"><FileText size={10} />{ref}</button>
      : <button type="button" onClick={() => setClause(clause?.ref === ref ? null : c)} title={`Clause ${c.clause}`}
          className={`inline-flex items-center gap-0.5 mx-0.5 px-1.5 h-[18px] rounded text-[11px] font-semibold align-baseline ${clause?.ref === ref ? 'bg-violet text-paper' : 'bg-violet-soft text-violet hover:bg-violet hover:text-paper'}`}><BookOpen size={10} />{c.clause}</button>
  }
  return (
    <div className="max-w-[95%]">
      <div className={`rounded-2xl rounded-bl-md border px-3.5 py-2.5 text-[13px] leading-relaxed ${m.error ? 'border-signal/25 bg-signal-soft text-signal' : 'hair bg-paper'}`}>
        {m.error && <TriangleAlert size={13} className="inline mr-1 -mt-0.5" />}
        <Markdown text={m.content} chip={chip} />
        {clause && (
          <div className="mt-2 rounded-lg bg-violet-soft border border-violet/15 px-3 py-2 text-[12.5px] text-ink-2">
            <span className="font-semibold text-violet">Clause {clause.clause}.</span> {clause.text}
          </div>
        )}
        {m.draft?.text && (
          <div className="mt-3 rounded-lg border border-ledger/30 bg-ledger-soft/50 p-3">
            <div className="kicker mb-1">Draft message · {ACTION_LABEL[m.draft.action]}</div>
            <p className="text-[13px] text-ink whitespace-pre-wrap">{m.draft.text}</p>
            <div className="flex gap-2 mt-2.5">
              <button type="button" className="btn btn-primary !h-8 text-[12.5px]" onClick={() => onDraft(m.draft!.action, m.draft!.text!)}>Use in my decision</button>
              <button type="button" className="btn !h-8 text-[12.5px]" onClick={() => { navigator.clipboard?.writeText(m.draft!.text!); setCopied(true); setTimeout(() => setCopied(false), 1200) }}>
                {copied ? <Check size={13} /> : <Copy size={13} />}Copy</button>
            </div>
          </div>
        )}
      </div>
      <div className="text-[11px] text-ink-4 mt-1">
        {m.error ? 'not answered' : <>{m.model || 'assistant'}{m.latency_ms ? ` · ${ms(m.latency_ms)}` : ''}{m.cost_inr ? ` · ${cost(m.cost_inr)}` : ''}</>} · {timeFmt(m.at)}
      </div>
    </div>
  )
}

/** Small, safe markdown: paragraphs, "- " bullets, **bold**, and [P#] / [C#] citation chips. No HTML is injected. */
function Markdown({ text, chip }: { text: string; chip: (ref: string) => ReactNode }) {
  // A citation is [P1] or a group such as [P1, C5.1]; each known ref becomes a chip, other names in a group are dropped.
  const inline = (s: string, k: string) => s.split(/(\*\*[^*]+\*\*|\[\s*[\w.]+(?:\s*[,;]\s*[\w.]+)*\s*\])/g).map((part, i) => {
    if (/^\*\*[^*]+\*\*$/.test(part)) return <strong key={`${k}${i}`} className="font-semibold">{part.slice(2, -2)}</strong>
    if (/^\[.*\]$/.test(part)) {
      const refs = part.slice(1, -1).split(/[,;]/).map(t => t.trim().replace(/\.$/, ''))
      const chips = refs.map(r => chip(r)).filter(Boolean)
      if (chips.length) return <Fragment key={`${k}${i}`}>{chips.map((c, j) => <Fragment key={j}>{c}</Fragment>)}</Fragment>
    }
    return <Fragment key={`${k}${i}`}>{part}</Fragment>
  })
  const blocks: ReactNode[] = []
  let list: string[] = []
  const flush = (k: number) => { if (list.length) { blocks.push(<ul key={`u${k}`} className="list-disc pl-5 space-y-1 my-1">{list.map((l, i) => <li key={i}>{inline(l, `l${k}-${i}`)}</li>)}</ul>); list = [] } }
  text.split('\n').forEach((line, i) => {
    const t = line.trim()
    if (/^[-*•]\s+/.test(t)) { list.push(t.replace(/^[-*•]\s+/, '')); return }
    flush(i)
    if (t) blocks.push(<p key={`p${i}`} className="my-1 first:mt-0 last:mb-0">{inline(t, `p${i}`)}</p>)
  })
  flush(-1)
  return <>{blocks}</>
}

function Ref({ r }: { r: string }) {
  return <span className={`inline-flex items-center px-1.5 h-[18px] rounded text-[11px] font-semibold ${r.startsWith('P') ? 'bg-ledger-soft text-ledger-2' : 'bg-violet-soft text-violet'}`}>{r}</span>
}
