import { useEffect, useState } from 'react'
import { AlertTriangle, Bot, CheckCircle2, ChevronDown, ChevronRight, Loader2, Play, RotateCcw, ShieldAlert, Wrench } from 'lucide-react'
import { api } from '../lib/api'
import { FLAG_LABELS, FIELD_LABELS_SHORT, TOOL_LABELS, cost, ms } from '../lib/format'
import { DecisionMark, Money, Pill } from './ui'


const val = (v: any) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'number' ? v.toLocaleString('en-IN') : String(v))

/** The optional AI agent review: a second, independent assessment beside the pipeline's. The pipeline's decision
 *  stands; this shows where the two agree and where the officer should look. */
export default function AgentReview({ c, reload }: { c: any; reload: () => void }) {
  const a = c.agent
  const step = (c.steps || []).find((s: any) => s.step === 'agent_review')
  const running = !!step && ['pending', 'running', 'queued'].includes(step.status)
  const [asked, setAsked] = useState(false)          // queued but the step row not created yet
  const [err, setErr] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const waiting = running || asked

  // the claim page stops polling once processed: keep it fresh while the review runs
  useEffect(() => {
    if (!waiting) return
    const t = setInterval(reload, 3000)
    return () => clearInterval(t)
  }, [waiting, reload])
  const at = a?.at
  useEffect(() => { setAsked(false) }, [at, step?.status])

  async function start() {
    setErr(null)
    try { await api(`/api/claims/${c.id}/agent-review`, { method: 'POST' }); setAsked(true); reload() }
    catch (e: any) { setErr(e.message) }
  }

  const cmp = a?.compare
  const button = (
    <button type="button" className="btn !h-8 !text-[12.5px]" disabled={waiting} onClick={start}>
      {waiting ? <Loader2 size={14} className="animate-spin" /> : a ? <RotateCcw size={14} /> : <Play size={14} />}
      {waiting ? 'Reviewing…' : a ? 'Run again' : 'Run agent review'}
    </button>
  )

  return (
    <section className="card">
      <div className="card-head">
        <h3 className="card-title flex items-center gap-2"><Bot size={16} className="text-ink-3" strokeWidth={1.8} />AI agent review
          {cmp && (cmp.agree ? <Pill tone="good" icon={CheckCircle2}>Agrees with the pipeline</Pill> : <Pill tone="warn" icon={AlertTriangle}>Differs from the pipeline</Pill>)}
        </h3>
        <div className="flex items-center gap-3 text-[12.5px] text-ink-3">
          {a && !a.error && <span className="hidden md:inline">{a.model} · {a.turns} turns · {cost(a.cost_inr)} · {ms(a.latency_ms)}</span>}
          {button}
        </div>
      </div>

      {err && <div className="px-5 pt-4 text-[12.5px] text-signal">{err}</div>}

      {!a && !waiting && (
        <div className="p-5 text-[13px] text-ink-3 leading-relaxed">
          A second, independent assessment by a LangGraph agent. It reads the documents, searches the policy wording in force on the
          admission date, checks earlier claims and works out the payable amount itself. The pipeline's recommendation stays as it is;
          the agent only shows where the two disagree. It uses extra model calls.
        </div>
      )}
      {waiting && !a && <div className="p-5 text-[13px] text-ink-3 flex items-center gap-2"><Loader2 size={14} className="animate-spin" />The agent is reading the claim and the policy…</div>}

      {a?.error && (
        <div className="p-5 flex items-start gap-3">
          <ShieldAlert size={16} className="mt-0.5 shrink-0 text-signal" />
          <div className="min-w-0"><div className="text-[13px] font-semibold text-signal">The agent review failed</div>
            <div className="text-[12.5px] text-ink-3 mt-0.5 break-words">{a.error}</div>
            <div className="text-[12.5px] text-ink-3 mt-1">The pipeline's recommendation is not affected.</div></div>
        </div>
      )}

      {a && !a.error && (
        <>
          {/* side by side: the pipeline and the agent */}
          <div className="grid grid-cols-[120px_minmax(0,1fr)_minmax(0,1fr)] text-[13px]">
            <div className="px-5 py-2 kicker border-b hair" />
            <div className="px-3 py-2 kicker border-b hair">Pipeline (decides)</div>
            <div className="px-3 py-2 kicker border-b hair">AI agent</div>
            <Row label="Decision" same={cmp?.same_decision}
              p={<DecisionMark d={cmp?.decision.pipeline ?? c.recommendation} />} g={<DecisionMark d={a.decision} />} />
            <Row label="Payable" same={cmp?.same_payable}
              p={<Money v={cmp?.payable.pipeline ?? c.payable_amount} />}
              g={<span className="inline-flex items-baseline gap-2"><Money v={a.payable_amount} />
                {cmp && !cmp.same_payable && <Money v={cmp.payable.delta} sign className="text-[12px] text-ochre" />}</span>} />
            {cmp && Object.entries(cmp.fields).filter(([, f]: any) => !f.same).map(([k, f]: any) => (
              <Row key={k} label={FIELD_LABELS_SHORT[k] || k} same={false} p={val(f.pipeline)} g={val(f.agent)} />
            ))}
            {cmp && <Row label="Fraud flags" same={!cmp.flags.pipeline_only.length && !cmp.flags.agent_only.length}
              p={<Flags both={cmp.flags.both} only={cmp.flags.pipeline_only} />} g={<Flags both={cmp.flags.both} only={cmp.flags.agent_only} />} />}
            {cmp && <Row label="Clauses" same={!cmp.clauses.pipeline_only.length && !cmp.clauses.agent_only.length}
              p={<Clauses both={cmp.clauses.both} only={cmp.clauses.pipeline_only} />} g={<Clauses both={cmp.clauses.both} only={cmp.clauses.agent_only} />} />}
          </div>
          {cmp && !cmp.fields_differ.length && <div className="px-5 py-2 text-[12px] text-ink-3 border-b hair">All five fields read the same.</div>}

          {/* the agent's reasoning */}
          {!!a.reasoning?.length && (
            <div className="px-5 py-4 border-b hair">
              <div className="kicker mb-2">Agent's reasoning {a.confidence && <span className="normal-case tracking-normal text-ink-3">· confidence {a.confidence}</span>}</div>
              <ol className="list-decimal pl-5 space-y-1 text-[13px] text-ink-2 leading-snug">{a.reasoning.map((r: string, i: number) => <li key={i}>{r}</li>)}</ol>
            </div>
          )}
          {!!a.checks?.length && (
            <div className="px-5 py-3 border-b hair text-[12.5px]">
              <div className="kicker mb-1.5">Checks the agent had to fix</div>
              <ul className="space-y-0.5 text-ink-3">{a.checks.map((x: string, i: number) => <li key={i} className="flex gap-2"><AlertTriangle size={12} className="mt-0.5 shrink-0 text-ochre" />{x}</li>)}</ul>
            </div>
          )}

          {/* tool steps */}
          <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
            className="w-full px-5 py-3 flex items-center gap-2 text-[13px] text-ink-2 hover:text-ink">
            {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}<Wrench size={14} className="text-ink-3" />
            Tool steps ({a.steps?.length || 0}) <span className="text-ink-4 text-[12px]">· {a.engine} · {a.prompt_version}</span>
          </button>
          {open && (
            <ol className="px-5 pb-4 space-y-2.5">
              {(a.steps || []).map((s: any, i: number) => (
                <li key={i} className="grid grid-cols-[22px_minmax(0,1fr)] gap-2 text-[12.5px]">
                  <span className="num text-ink-4 text-right">{i + 1}</span>
                  <div className="min-w-0">
                    <div className="text-ink-2"><span className="font-medium">{TOOL_LABELS[s.tool] || s.tool}</span>
                      <span className="font-mono text-[11.5px] text-ink-3"> {s.tool}({JSON.stringify(s.args)})</span></div>
                    {s.thought && <div className="text-ink-3 italic">{s.thought}</div>}
                    <div className="mt-1 font-mono text-[11px] text-ink-3 bg-paper-3 rounded-md px-2 py-1 break-all line-clamp-3">{s.result}</div>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  )
}

function Row({ label, p, g, same }: { label: string; p: any; g: any; same?: boolean }) {
  const mark = same === false ? 'bg-ochre-soft/60' : ''
  return (
    <>
      <div className={`px-5 py-2 border-b hair text-ink-3 ${mark}`}>{label}</div>
      <div className={`px-3 py-2 border-b hair min-w-0 break-words ${mark}`}>{p}</div>
      <div className={`px-3 py-2 border-b hair min-w-0 break-words ${mark}`}>{g}</div>
    </>
  )
}

function Flags({ both, only }: { both: string[]; only: string[] }) {
  if (!both.length && !only.length) return <span className="text-ink-4">none</span>
  return <span className="flex flex-wrap gap-1">
    {both.map(f => <Pill key={f} tone="neutral">{FLAG_LABELS[f] || f}</Pill>)}
    {only.map(f => <Pill key={f} tone="bad" icon={AlertTriangle}>{FLAG_LABELS[f] || f}</Pill>)}
  </span>
}

function Clauses({ both, only }: { both: string[]; only: string[] }) {
  if (!both.length && !only.length) return <span className="text-ink-4">none</span>
  return <span className="flex flex-wrap gap-1 font-mono text-[12px]">
    {both.map(x => <span key={x} className="text-ink-3">§{x}</span>)}
    {only.map(x => <span key={x} className="text-ochre font-semibold" title="Only this side applied it">§{x}</span>)}
  </span>
}
