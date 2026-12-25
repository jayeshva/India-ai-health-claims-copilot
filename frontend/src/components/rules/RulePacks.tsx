import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ChevronRight, FileText, GitCompare, Play, Plug, Quote, Scale } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { RULE_LABELS, dateFmt } from '../../lib/format'
import { DecisionMark, Money, Mono } from '../ui'
import { Chips, PackStatus, planName } from './shared'

const vkey = (v: string) => v.split('.').map(n => n.padStart(4, '0')).join('.')

export default function RulePacks({ names, onOpenRun }: { names: Record<string, string>; onOpenRun: (id: string) => void }) {
  const { data: packs } = useApi<any[]>('/api/rules/packs')
  const { data: reg } = useApi<any>('/api/rules/registry')
  const [selKey, setSelKey] = useState<string | null>(null)
  const [history, setHistory] = useState<Set<string>>(new Set())
  const groups = useMemo(() => {
    const g: Record<string, any[]> = {}
    for (const p of packs || []) (g[p.plan] ||= []).push(p)
    for (const k in g) g[k].sort((a, b) => vkey(b.version).localeCompare(vkey(a.version)))
    return g
  }, [packs])
  const sel = packs?.find(p => p.key === selKey) || packs?.find(p => p.state === 'live') || packs?.[0]
  const { data: policy } = useApi<any>(sel ? `/api/rules/policies/${sel.plan}` : null)
  const clauses: Record<string, string> = { ...(policy?.clauses || {}), ...(sel?.clauses || {}) }
  const siblings = sel ? groups[sel.plan] || [] : []

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[260px_minmax(0,1fr)] 2xl:grid-cols-[270px_minmax(0,1fr)_340px] gap-6 items-start">
      {/* ---- plans & versions ---- */}
      <aside className="card overflow-hidden lg:sticky lg:top-[117px] lg:max-h-[calc(100vh-141px)] flex flex-col">
        <div className="card-head shrink-0"><h3 className="card-title">Plans</h3><span className="text-[12.5px] text-ink-3">live versions</span></div>
        <div className="p-2 overflow-y-auto overscroll-contain">
          {Object.entries(groups).map(([k, ps]) => (
            <div key={k} className="mb-1.5 last:mb-0">
              <div className="px-3 pt-2.5 pb-1.5 flex items-baseline justify-between gap-2">
                <span className="text-[13.5px] font-semibold">{planName(ps[0].plan, names)}</span>
              </div>
              {(() => {
                const current = ps.filter(p => !['superseded', 'retired', 'withdrawn'].includes(p.state))
                const older = ps.filter(p => !current.includes(p))
                const showOld = history.has(k) || older.some(p => p.key === sel?.key)
                const row = (p: any) => {
                  const on = sel?.key === p.key
                  return (
                    <button key={p.key} type="button" onClick={() => setSelKey(p.key)}
                      className={`w-full rounded-xl px-3 py-2 flex items-center gap-2.5 text-left transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ledger/40 ${on ? 'bg-ledger-soft ring-1 ring-inset ring-ledger/25' : 'hover:bg-paper-2'}`}>
                      <span className={`font-mono text-[13px] ${on ? 'text-ledger-2 font-semibold' : p.state === 'superseded' ? 'text-ink-3' : 'text-ink'}`}>{p.version}</span>
                      <PackStatus s={p.state} />
                      <span className="ml-auto text-[11.5px] text-ink-3 whitespace-nowrap">from {dateFmt(p.effective_from)}</span>
                    </button>
                  )
                }
                return <>
                  {current.map(row)}
                  {older.length > 0 && (
                    <button type="button" onClick={() => setHistory(h => { const n = new Set(h); n.has(k) ? n.delete(k) : n.add(k); return n })}
                      className="ml-3 mt-1 mb-1 text-[12px] text-ink-3 hover:text-ledger inline-flex items-center gap-1">
                      <ChevronRight size={12} className={`transition-transform ${showOld ? 'rotate-90' : ''}`} />
                      {showOld ? 'Hide' : 'Show'} {older.length} earlier version{older.length === 1 ? '' : 's'}
                    </button>
                  )}
                  {showOld && <div className="ml-3 pl-2 border-l hair">{older.map(row)}</div>}
                </>
              })()}
            </div>
          ))}
        </div>
      </aside>

      {/* ---- selected version ---- */}
      <section className="min-w-0 space-y-6">
        {sel && (
          <div className="card">
            <div className="border-b hair px-6 py-3.5 flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
              <h2 className="text-[20px] font-semibold tracking-[-0.02em]">{planName(sel.plan, names)}</h2>
              <span className="font-mono text-[13px] px-2 py-0.5 rounded-md bg-paper border hair">v{sel.version}</span>
              <PackStatus s={sel.state || sel.status} />
              <span className="ml-auto text-[12.5px] text-ink-3">in force {dateFmt(sel.effective_from)} · {sel.rules.length} rules</span>
            </div>
            <div className="px-6 pt-4 pb-5 border-b hair">
              <p className="text-[13.5px] text-ink-2 max-w-[820px]">{sel.changelog}</p>
              <dl className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-x-6 gap-y-3 text-[12.5px]">
                <div><dt className="kicker">In force from</dt><dd className="mt-0.5 font-medium">{dateFmt(sel.effective_from)}{sel.effective_to ? ` – ${dateFmt(sel.effective_to)}` : ''}</dd></div>
                <div><dt className="kicker">Applies by</dt><dd className="mt-0.5 font-medium">{sel.applies_by.replace('_', ' ')}</dd></div>
                <div><dt className="kicker">Rules</dt><dd className="mt-0.5 font-medium">{sel.rules.length} in order</dd></div>
                <div className="min-w-0"><dt className="kicker">Fingerprint</dt><dd className="mt-0.5 font-mono text-ink-2 truncate">{sel.content_hash}</dd></div>
              </dl>
              {sel.source && (
                <div className="mt-4 inline-flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xl border hair bg-paper px-3 py-2 text-[12.5px]">
                  <FileText size={14} className="text-ink-3" />
                  <span className="text-ink-3">Compiled from</span>
                  <a href={`/api/policies/documents/${sel.source.document_id}/file`} target="_blank" rel="noreferrer" className="font-medium text-ledger hover:underline">{sel.source.filename}</a>
                  <span className="text-ink-3">· document v{sel.source.doc_version} · {sel.source.compiled_by === 'llm' ? 'model' : 'pattern'} compiler</span>
                  {sel.source.run_id && <button type="button" onClick={() => onOpenRun(sel.source.run_id)} className="text-ledger hover:underline inline-flex items-center gap-1">view run<ArrowRight size={12} /></button>}
                </div>
              )}
            </div>

            <ol>
              {sel.rules.map((r: any, i: number) => (
                <li key={i} className="grid grid-cols-[36px_minmax(0,1fr)] sm:grid-cols-[36px_minmax(0,1fr)_64px] gap-x-4 gap-y-2 px-6 py-4 border-b hair last:border-0">
                  <span className="w-7 h-7 rounded-full bg-paper-3 border hair grid place-items-center font-mono text-[11.5px] text-ink-3">{i + 1}</span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <span className="text-[14.5px] font-semibold">{RULE_LABELS[r.id] || RULE_LABELS[r.use] || r.use}</span>
                      <span className="font-mono text-[11px] text-ink-4">{r.use}</span>
                    </div>
                    <div className="mt-2"><Chips r={r} /></div>
                    {clauses[r.clause] && (
                      <p className="mt-2.5 flex gap-2 text-[12.5px] leading-relaxed text-ink-3">
                        <Quote size={13} className="shrink-0 mt-0.5 text-ink-4" />
                        <span>{clauses[r.clause]}</span>
                      </p>
                    )}
                  </div>
                  <span className="hidden sm:block text-right"><span className="font-mono text-[11.5px] px-1.5 py-0.5 rounded-md border hair bg-paper-2 text-ink-2">§{r.clause}</span></span>
                </li>
              ))}
            </ol>

            <div className="px-6 py-4 border-t hair bg-paper-2 rounded-b-[16px] grid sm:grid-cols-3 gap-3">
              {[
                ['Approve', `when deductions are under ${sel.decision?.approve_if_deduction_pct_below ?? '—'}% of the bill`],
                ['Query', sel.decision?.query_on_fraud ? 'when any fraud check raises a flag' : 'fraud flags do not force a query'],
                ['Reject', sel.decision?.reject_when_nothing_payable ? 'when nothing is payable (committee review)' : 'never automatic'],
              ].map(([k, v]) => (
                <div key={k} className="flex items-start gap-2.5">
                  <Scale size={14} className="mt-0.5 text-ink-3 shrink-0" />
                  <div className="text-[12.5px]"><span className="font-semibold text-ink">{k}</span> <span className="text-ink-3">{v}</span></div>
                </div>
              ))}
            </div>
          </div>
        )}
        {sel && siblings.length > 1 && <Compare sel={sel} siblings={siblings} />}
      </section>

      {/* ---- replay & plug-ins ---- */}
      <aside className="grid gap-6 items-start lg:col-span-2 lg:grid-cols-2 2xl:col-span-1 2xl:grid-cols-1 2xl:sticky 2xl:top-[117px] 2xl:max-h-[calc(100vh-141px)] 2xl:overflow-y-auto 2xl:overscroll-contain 2xl:rounded-[16px]">
        {sel && <Replay sel={sel} siblings={siblings} />}
        <div className="card overflow-hidden">
          <div className="card-head"><h3 className="card-title flex items-center gap-2"><Plug size={15} className="text-ink-3" />Engine plug-ins</h3></div>
          <div className="p-5 space-y-3.5">
            {[['Rules', reg?.rules], ['Fraud checks', reg?.fraud_detectors], ['Model adapters', reg?.provider_adapters]].map(([k, xs]: any) => (
              <div key={k}>
                <div className="section-label mb-1.5">{k}</div>
                <div className="flex flex-wrap gap-1.5">{(xs || []).map((x: string) => <span key={x} className="font-mono text-[11.5px] px-2 py-0.5 rounded-md bg-paper-2 border hair text-ink-2">{x}</span>)}</div>
              </div>
            ))}
          </div>
        </div>
      </aside>
    </div>
  )
}

function Replay({ sel, siblings }: { sel: any; siblings: any[] }) {
  const [res, setRes] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  useEffect(() => setRes(null), [sel.key])
  async function run(v: string) {
    setBusy(v)
    try { setRes(await api('/api/rules/replay', { method: 'POST', json: { version: v, plan: sel.plan } })) } finally { setBusy(null) }
  }
  return (
    <div className="card overflow-hidden">
      <div className="card-head"><h3 className="card-title flex items-center gap-2"><Play size={15} className="text-ink-3" />Replay a version</h3></div>
      <div className="p-5">
        <p className="text-[12.5px] text-ink-3 leading-relaxed">Re-price every assessed {planName(sel.plan)} claim under a version and see what would change. Pure calculation over saved facts: no model calls, nothing is changed.</p>
        <div className="mt-3.5 flex flex-wrap gap-2">
          {siblings.map(p => (
            <button key={p.key} type="button" className={`btn h-9 font-mono ${res?.version === p.version ? '!border-ledger/40 !bg-ledger-soft text-ledger-2' : ''}`} disabled={!!busy} onClick={() => run(p.version)}>
              {busy === p.version ? '…' : p.version}{p.state !== 'superseded' && <span className={`text-[10.5px] font-sans ${p.state === 'live' ? 'text-good' : 'text-ochre'}`}>{p.state}</span>}
            </button>
          ))}
        </div>
        {res && (
          <div className="mt-5">
            <div className="flex items-baseline gap-2"><span className="text-[28px] font-semibold tracking-[-0.02em]">{res.changed}</span><span className="text-[13px] text-ink-3">of {res.claims} claims change under <Mono>{res.version}</Mono></span></div>
            <div className="text-[12.5px] text-ink-3">Net effect on payments <Money v={res.total_delta} sign className={res.total_delta < 0 ? 'text-signal font-medium' : res.total_delta > 0 ? 'text-good font-medium' : ''} /></div>
            {res.changed > 0 && (
              <ul className="mt-3 divide-y divide-[var(--color-rule)] border-t hair">
                {res.rows.filter((r: any) => r.changed).slice(0, 30).map((r: any) => (
                  <li key={r.claim_pk} className="py-2 grid grid-cols-[minmax(0,1fr)_auto] gap-2 text-[12.5px]">
                    <div className="min-w-0"><Link to={`/claims/${r.claim_pk}`} className="font-mono text-ledger hover:underline">{r.claim_id}</Link>
                      <div className="text-ink-3"><Money v={r.old.payable} /> → <Money v={r.new.payable} className="text-ink" /></div></div>
                    <div className="text-right"><Money v={r.delta} sign className={r.delta < 0 ? 'text-signal' : 'text-good'} />
                      {r.old.decision !== r.new.decision && <div className="mt-1"><DecisionMark d={r.new.decision} /></div>}</div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function Compare({ sel, siblings }: { sel: any; siblings: any[] }) {
  const others = siblings.filter(p => p.key !== sel.key)
  const [other, setOther] = useState<string>(others[0]?.key)
  const [diff, setDiff] = useState<string | null>(null)
  useEffect(() => { setOther(siblings.find(p => p.key !== sel.key)?.key); setDiff(null) }, [sel.key, siblings])
  async function load() {
    const o = siblings.find(p => p.key === other)
    if (!o) return
    const [a, b] = vkey(o.version) < vkey(sel.version) ? [o.key, sel.key] : [sel.key, o.key]
    setDiff((await api<any>(`/api/rules/diff?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`)).diff || 'No differences.')
  }
  return (
    <div className="card overflow-hidden">
      <div className="card-head">
        <h3 className="card-title flex items-center gap-2"><GitCompare size={15} className="text-ink-3" />Compare versions</h3>
        <div className="flex items-center gap-2">
          <select className="field h-8 text-[13px] font-mono" value={other} onChange={e => { setOther(e.target.value); setDiff(null) }}>
            {others.map(p => <option key={p.key} value={p.key}>{p.version} · {p.state}</option>)}
          </select>
          <button type="button" className="btn h-8" onClick={load}>Show diff</button>
        </div>
      </div>
      {diff && (
        <pre className="max-h-[480px] overflow-auto px-5 py-3 text-[12px] font-mono leading-relaxed">
          {diff.split('\n').map((l, i) => <div key={i} className={`px-2 rounded ${l.startsWith('+') && !l.startsWith('+++') ? 'bg-good-soft text-good' : l.startsWith('-') && !l.startsWith('---') ? 'bg-signal-soft text-signal' : l.startsWith('@@') ? 'text-info' : 'text-ink-2'}`}>{l || ' '}</div>)}
        </pre>
      )}
    </div>
  )
}
