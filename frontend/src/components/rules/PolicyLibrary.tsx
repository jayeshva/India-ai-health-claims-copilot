import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, Cloud, Cpu, Database, FileText, FileUp, HardDrive, Layers, Loader2, Play, RefreshCw, Search, Sparkles, UploadCloud } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, useApi } from '../../lib/api'
import { ago, dateFmt } from '../../lib/format'
import { Pill } from '../ui'
import { MiniSteps, RunPill, Segmented, planName } from './shared'

type Mode = 'auto' | 'pattern' | 'llm'
const MODES: { v: Mode; label: string; note: string }[] = [
  { v: 'auto', label: 'Auto', note: 'Model first, pattern compiler if the model is unavailable' },
  { v: 'pattern', label: 'Pattern', note: 'Deterministic, offline, free. Reads the standard wording' },
  { v: 'llm', label: 'Model only', note: 'Uses the active AI profile. Fails if no model is reachable' },
]
const kb = (n: number) => n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`

export default function PolicyLibrary({ onStarted, onOpenRun, readOnly = false }: { onStarted: (group: string) => void; onOpenRun: (id: string) => void; readOnly?: boolean }) {
  const { data, reload } = useApi<any>('/api/policies/documents', { poll: 4000 })
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [mode, setMode] = useState<Mode>('auto')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const names = useMemo(() => Object.fromEntries((data?.plans || []).map((p: any) => [p.plan, p.name])), [data])
  const byPlan = useMemo(() => {
    const g: Record<string, any[]> = {}
    for (const d of data?.documents || []) (g[d.plan] ||= []).push(d)
    return g
  }, [data])
  const flip = (id: string) => setPicked(s => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n })

  async function compile(body: any) {
    setBusy(true); setErr(null)
    try {
      const r = await api<any>('/api/policies/compile', { method: 'POST', json: { ...body, mode } })
      setPicked(new Set()); reload(); onStarted(r.group_id)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <div className={`grid grid-cols-[minmax(0,1fr)] ${readOnly ? '' : 'xl:grid-cols-[minmax(0,1fr)_380px]'} gap-6 items-start`}>
      <div className="min-w-0 space-y-6">
        {/* ---- compile toolbar (administrators) ---- */}
        {readOnly ? (
          <div className="card px-5 py-3.5 text-[13px] text-ink-3">The policy wordings each plan's rules were compiled from. Open a document to read it. Uploading and compiling are done by administrators.</div>
        ) : <div className="card p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center gap-4">
          <div className="min-w-0 flex-1">
            <div className="text-[15px] font-semibold flex items-center gap-2"><Layers size={16} className="text-ink-3" />Compile pipeline</div>
            <p className="text-[12.5px] text-ink-3 mt-1">Fetch → extract text → split clauses → compile → validate → compare with live → write draft → replay. Nothing goes live until you publish the draft.</p>
          </div>
          <div className="flex flex-col sm:flex-row sm:items-center gap-3">
            <div title={MODES.find(m => m.v === mode)?.note}>
              <Segmented value={mode} onChange={setMode} options={MODES.map(m => ({ v: m.v, label: <>{m.v === 'llm' ? <Sparkles size={13} /> : m.v === 'pattern' ? <Cpu size={13} /> : null}{m.label}</> }))} />
            </div>
            <div className="flex gap-2">
              <button type="button" className="btn" disabled={busy || picked.size === 0} onClick={() => compile({ document_ids: [...picked] })}>
                <Play size={14} />Compile selected{picked.size ? ` (${picked.size})` : ''}
              </button>
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => compile({ all_latest: true })}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Layers size={14} />}Compile all latest
              </button>
            </div>
          </div>
        </div>}
        {err && <div className="rounded-xl border border-signal/25 bg-signal-soft text-signal text-[13px] px-4 py-2.5">{err}</div>}

        {/* ---- documents by plan ---- */}
        {Object.entries(byPlan).map(([plan, docs]) => (
          <section key={plan} className="card overflow-hidden">
            <div className="card-head">
              <h3 className="card-title">{planName(plan, names)} <span className="text-ink-3 font-normal text-[13px]">· {docs.length} version{docs.length === 1 ? '' : 's'}</span></h3>
              {!readOnly && <button type="button" className="text-[12.5px] font-medium text-ledger hover:text-ledger-2" disabled={busy} onClick={() => compile({ plans: [plan] })}>Compile latest →</button>}
            </div>
            <ul className="divide-y divide-[var(--color-rule)]">
              {docs.map(d => {
                const on = picked.has(d.id)
                const run = d.last_run
                return (
                  <li key={d.id} className={`grid grid-cols-[28px_minmax(0,1fr)] md:grid-cols-[28px_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] gap-x-4 gap-y-2 px-5 py-3.5 items-center ${on ? 'bg-ledger-soft/60' : ''}`}>
                    {readOnly ? <FileText size={16} className="text-ink-4" /> : <button type="button" aria-label="select" onClick={() => flip(d.id)}
                      className={`w-[18px] h-[18px] rounded-[5px] border grid place-items-center transition-colors ${on ? 'bg-ledger border-ledger text-paper' : 'border-rule-strong bg-paper hover:border-ledger'}`}>
                      {on && <Check size={12} strokeWidth={3} />}
                    </button>}
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[12.5px] px-1.5 py-0.5 rounded-md bg-paper-3 border hair">v{d.doc_version}</span>
                        {d.latest && <Pill tone="good">latest</Pill>}
                        <a href={`/api/policies/documents/${d.id}/file`} target="_blank" rel="noreferrer" className="text-[13.5px] font-medium text-ink hover:text-ledger truncate">{d.filename}</a>
                      </div>
                      <div className="mt-1 text-[12px] text-ink-3">{d.pages} page{d.pages === 1 ? '' : 's'} · {kb(d.size)} · <span className="font-mono">{d.sha256.slice(0, 10)}</span>{d.note ? ` · ${d.note}` : ''}</div>
                    </div>
                    <div className="col-start-2 md:col-start-auto text-[12.5px] min-w-0">
                      <div className="flex items-center gap-1.5 text-ink-2">
                        {d.storage_backend === 'gcs' ? <Cloud size={13} className="text-info" /> : <HardDrive size={13} className="text-ink-3" />}
                        <span className="truncate">{d.storage_backend === 'gcs' ? `gs://${d.storage_bucket}` : 'Local disk'}</span>
                      </div>
                      <div className="text-ink-3 mt-0.5">{d.uploaded_by} · {ago(d.uploaded_at)}{d.effective_from ? ` · in force ${dateFmt(d.effective_from)}` : ''}</div>
                    </div>
                    <div className="col-start-2 md:col-start-auto min-w-0">
                      {run ? (
                        <button type="button" onClick={() => !readOnly && onOpenRun(run.id)} className={`text-left group ${readOnly ? 'cursor-default' : ''}`}>
                          <div className="flex items-center gap-2"><RunPill s={run.status} /><MiniSteps steps={run.steps} /></div>
                          <div className="text-[11.5px] text-ink-3 mt-1 group-hover:text-ledger">{run.draft || run.base || 'compile run'} · {ago(run.created_at)}</div>
                        </button>
                      ) : <span className="text-[12.5px] text-ink-4">Not compiled yet</span>}
                    </div>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
        {!data && <div className="card p-8 text-ink-3 text-[13px]">Loading policy documents…</div>}
        <VectorIndex plans={(data?.plans || []).map((p: any) => p.plan)} admin={!readOnly} />
      </div>

      {!readOnly && <div className="space-y-6">
        <Upload plans={data?.plans || []} onDone={(g) => { reload(); if (g) onStarted(g) }} />
        <StorageNote />
      </div>}
    </div>
  )
}

function Upload({ plans, onDone }: { plans: any[]; onDone: (group?: string) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [plan, setPlan] = useState('')
  const [newPlan, setNewPlan] = useState('')
  const [eff, setEff] = useState('')
  const [note, setNote] = useState('')
  const [compileNow, setCompileNow] = useState(true)
  const [drag, setDrag] = useState(false)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (!file || plan) return
    const guess = plans.find(p => file.name.toLowerCase().startsWith(p.plan))
    if (guess) setPlan(guess.plan)
  }, [file, plans, plan])
  const planId = plan === '__new' ? newPlan.trim().toLowerCase() : plan

  async function send() {
    if (!file || !planId) return
    setBusy(true); setMsg(null)
    const fd = new FormData()
    fd.append('file', file); fd.append('plan', planId); fd.append('compile_now', String(compileNow))
    if (eff) fd.append('effective_from', eff)
    if (note) fd.append('note', note)
    try {
      const r = await api<any>('/api/policies/documents', { method: 'POST', body: fd })
      setMsg({ ok: true, text: `Stored as ${planId} document v${r.doc_version}${compileNow ? '; compiling now' : ''}.` })
      setFile(null); setNote('')
      onDone(r.group)
    } catch (e: any) { setMsg({ ok: false, text: e.message }) } finally { setBusy(false) }
  }

  return (
    <div className="card overflow-hidden">
      <div className="card-head"><h3 className="card-title flex items-center gap-2"><FileUp size={15} className="text-ink-3" />Upload a new version</h3></div>
      <div className="p-5 space-y-4">
        <button type="button" onClick={() => input.current?.click()}
          onDragOver={e => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
          onDrop={e => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files?.[0]; if (f) setFile(f) }}
          className={`w-full rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors ${drag ? 'border-ledger bg-ledger-soft' : 'border-rule-strong hover:border-ledger/60 bg-paper-2'}`}>
          <UploadCloud size={22} className="mx-auto text-ink-3" />
          {file ? (
            <div className="mt-2 text-[13px]"><span className="font-medium text-ink">{file.name}</span> <span className="text-ink-3">· {kb(file.size)}</span></div>
          ) : (
            <div className="mt-2 text-[13px] text-ink-2">Drop the policy wording PDF here<div className="text-[12px] text-ink-3 mt-0.5">or click to choose a file · text PDF, up to 20 MB</div></div>
          )}
        </button>
        <input ref={input} type="file" accept="application/pdf,.pdf" className="hidden" onChange={e => setFile(e.target.files?.[0] || null)} />

        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className="kicker">Plan</span>
            <select className="field w-full mt-1" value={plan} onChange={e => setPlan(e.target.value)}>
              <option value="">Choose…</option>
              {plans.map(p => <option key={p.plan} value={p.plan}>{planName(p.plan, { [p.plan]: p.name })}</option>)}
              <option value="__new">New plan…</option>
            </select>
          </label>
          <label className="block">
            <span className="kicker">In force from</span>
            <input type="date" className="field w-full mt-1" value={eff} onChange={e => setEff(e.target.value)} />
          </label>
        </div>
        {plan === '__new' && (
          <label className="block">
            <span className="kicker">New plan id</span>
            <input className="field w-full mt-1 font-mono" placeholder="e.g. gold" value={newPlan} onChange={e => setNewPlan(e.target.value)} />
          </label>
        )}
        <label className="block">
          <span className="kicker">Note (optional)</span>
          <input className="field w-full mt-1" placeholder="What changed in this wording?" value={note} onChange={e => setNote(e.target.value)} />
        </label>
        <label className="flex items-center gap-2.5 text-[13px] text-ink-2 cursor-pointer select-none">
          <input type="checkbox" className="accent-[var(--color-ledger)] w-4 h-4" checked={compileNow} onChange={e => setCompileNow(e.target.checked)} />
          Compile right after upload
        </label>
        <button type="button" className="btn btn-primary w-full" disabled={!file || !planId || busy} onClick={send}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : <FileUp size={14} />}Upload as next version
        </button>
        {msg && <div className={`text-[12.5px] rounded-lg px-3 py-2 ${msg.ok ? 'bg-good-soft text-good' : 'bg-signal-soft text-signal'}`}>{msg.text}</div>}
      </div>
    </div>
  )
}

/** Where uploads go is set in Settings → Storage; this just says where. */
function StorageNote() {
  const { data } = useApi<any>('/api/policies/storage')
  if (!data) return null
  return (
    <div className="card px-5 py-3.5 flex items-center gap-3 text-[12.5px] text-ink-3">
      {data.backend === 'gcs' ? <Cloud size={15} className="text-ink-3 shrink-0" /> : <HardDrive size={15} className="text-ink-3 shrink-0" />}
      <span className="min-w-0">New uploads are stored on <span className="text-ink-2 font-medium">{data.backend === 'gcs' ? `Cloud Storage · ${data.bucket}` : 'local disk'}</span></span>
      <Link to="/settings/storage" className="ml-auto shrink-0 text-ledger hover:underline">Change in Settings</Link>
    </div>
  )
}

/** The policy vector store (pgvector): what is indexed, re-index, and a search box to see what the agent and the
 *  assistant would retrieve for a question, as in force on a date. */
function VectorIndex({ plans, admin }: { plans: string[]; admin: boolean }) {
  const { data: st, reload } = useApi<any>('/api/policies/index', { poll: 10000 })
  const [plan, setPlan] = useState('')
  const [q, setQ] = useState('')
  const [asOf, setAsOf] = useState('')
  const [res, setRes] = useState<any[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const p = plan || plans[0] || ''
  const emb = st?.embeddings
  async function reindex() {
    setMsg(null)
    try { await api('/api/policies/index', { method: 'POST', json: {} }); setMsg('Re-indexing in the background: only new or changed text is embedded.'); setTimeout(reload, 4000) }
    catch (e: any) { setMsg(e.message) }
  }
  async function search() {
    if (!q.trim() || !p) return
    setBusy(true)
    try {
      const r = await api<any>(`/api/policies/search?${new URLSearchParams({ plan: p, q, k: '5', ...(asOf ? { as_of: asOf } : {}) })}`)
      setRes(r.results)
    } catch (e: any) { setMsg(e.message) } finally { setBusy(false) }
  }
  return (
    <section className="card overflow-hidden">
      <div className="card-head flex-wrap gap-3">
        <h3 className="card-title flex items-center gap-2"><Database size={15} className="text-ink-3" />Vector index</h3>
        <span className="text-[12px] text-ink-3">
          {st == null ? 'Loading…' : !st.available ? 'Off: this Postgres has no pgvector extension. Search uses keywords.'
            : emb ? <>pgvector · <span className="font-mono">{emb.model}</span> · {emb.dims} dims · profile {st.profile}</> : 'No embedding model in the active AI profile'}
        </span>
        {admin && st?.available && <button className="btn ml-auto" onClick={reindex}><RefreshCw size={13} />Re-index</button>}
      </div>
      {st?.available && (
        <div className="px-5 py-3 border-b hair flex flex-wrap gap-x-6 gap-y-1 text-[12.5px] text-ink-2">
          {st.plans.length === 0 && <span className="text-ink-3">Nothing indexed yet{admin ? ': press Re-index.' : '.'}</span>}
          {st.plans.map((x: any) => (
            <span key={x.plan}><span className="font-medium text-ink">{planName(x.plan)}</span> · {x.chunks} chunks from {x.sources} source{x.sources === 1 ? '' : 's'}
              {x.updated_at && <span className="text-ink-4"> · {ago(x.updated_at)}</span>}</span>
          ))}
        </div>
      )}
      <div className="p-5 space-y-3">
        <div className="flex flex-wrap gap-2">
          <select className="field !w-auto" value={p} onChange={e => setPlan(e.target.value)} aria-label="Plan">
            {plans.map(x => <option key={x} value={x}>{planName(x)}</option>)}
          </select>
          <div className="relative flex-1 min-w-[220px]">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-4" />
            <input className="field pl-8 w-full" value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && search()}
              placeholder="Ask the policy, e.g. is dialysis covered as day care?" />
          </div>
          <label className="flex items-center gap-2 text-[12.5px] text-ink-3" title="Answer from the wording in force on this admission date">In force on
            <input type="date" className="field !w-auto" value={asOf} onChange={e => setAsOf(e.target.value)} /></label>
          <button className="btn btn-primary" disabled={busy || !q.trim()} onClick={search}>{busy ? <Loader2 size={13} className="animate-spin" /> : <Search size={13} />}Search</button>
        </div>
        {msg && <div className="text-[12.5px] text-ink-3">{msg}</div>}
        {res && (res.length === 0 ? <div className="text-[13px] text-ink-3">No matching passages.</div> : (
          <ul className="divide-y divide-[var(--color-rule)] border-y hair">
            {res.map((r, i) => (
              <li key={i} className="py-2.5 grid grid-cols-[64px_1fr_auto] gap-3 items-start text-[13px]">
                <span className="font-mono text-ledger font-medium">{r.clause ? `§${r.clause}` : '—'}</span>
                <span className="text-ink-2 leading-snug">{r.text}
                  <span className="block text-[11.5px] text-ink-4 mt-0.5">{r.source}{r.effective_from ? ` · from ${dateFmt(r.effective_from)}` : ''}</span></span>
                <span className="text-right text-[11.5px] num text-ink-3">{r.mode === 'vector' ? `${(r.score * 100).toFixed(0)}% match` : 'keyword'}</span>
              </li>
            ))}
          </ul>
        ))}
      </div>
    </section>
  )
}
