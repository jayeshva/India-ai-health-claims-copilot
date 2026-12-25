import { useMemo, useState } from 'react'
import { Bot, Database, FlaskConical, Loader2, Play, ScrollText, Sparkles } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { Segmented } from '../../components/rules/shared'

/* =========================== new run =========================== */
export function RunForm({ onStarted }: { onStarted: (id: string) => void }) {
  const { data: ds } = useApi<any[]>('/api/evals/datasets')
  const { data: prof } = useApi<any>('/api/ai/profiles')
  const { data: packs } = useApi<any[]>('/api/rules/packs')
  const versions = useMemo(() => {
    const m: Record<string, Set<string>> = {}
    for (const p of packs || []) (m[p.version] ||= new Set()).add(p.state || p.status)
    // live version first, then newest to oldest
    return Object.entries(m).map(([v, st]) => ({ v, states: [...st] }))
      .sort((a, b) => (Number(b.states.includes('live')) - Number(a.states.includes('live'))) || b.v.localeCompare(a.v, undefined, { numeric: true }))
  }, [packs])
  const [dataset, setDataset] = useState('gold-20')
  const [profile, setProfile] = useState('')
  const [rules, setRules] = useState<'force' | 'pin'>('force')
  const [version, setVersion] = useState('')
  const [label, setLabel] = useState('')
  const [withAgent, setWithAgent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const chosen = prof?.profiles.find((p: any) => p.profile === (profile || prof?.active))
  const ready = chosen?.providers?.filter((p: any) => p.configured && p.allowed) || []
  const unconfigured = chosen && chosen.providers && ready.length === 0
  const pinned = rules === 'pin' ? (version || versions[0]?.v) : null

  async function start() {
    setBusy(true); setErr(null)
    try {
      const r = await api<{ id: string }>('/api/evals/runs', { method: 'POST', json: { dataset, profile: profile || null, pack_version: pinned, label: label || null, agent_review: withAgent } })
      onStarted(r.id)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <div className="card overflow-hidden">
      <div className="card-head"><h3 className="card-title flex items-center gap-2"><FlaskConical size={16} className="text-ink-3" />New evaluation run</h3></div>
      <div className="p-5 grid grid-cols-1 lg:grid-cols-3 gap-x-6 gap-y-5">
        <div>
          <div className="kicker mb-2 flex items-center gap-1.5"><Database size={13} />1 · Claims to score</div>
          <div className="grid gap-2.5">
            {(ds || []).filter(d => d.name === 'gold-20').map(d => (
              <button key={d.name} type="button" onClick={() => setDataset(d.name)}
                className={`rounded-xl border p-3 text-left transition-colors ${dataset === d.name ? 'border-ledger/50 bg-ledger-soft ring-1 ring-inset ring-ledger/20' : 'hair hover:bg-paper-2'}`}>
                <div className="flex items-baseline justify-between gap-2">
                  <span className="font-mono text-[13px] font-semibold">{d.name}</span>
                  <span className="text-[12px] text-ink-3">{d.size} claims</span>
                </div>
                <div className="text-[12px] text-ink-3 mt-1 leading-snug">{d.description}</div>
              </button>
            ))}
          </div>
        </div>
          <label className="block">
            <span className="kicker flex items-center gap-1.5"><Sparkles size={13} />2 · Model profile</span>
            <select className="field w-full mt-2 font-mono text-[13px]" value={profile} onChange={e => setProfile(e.target.value)}>
              <option value="">{prof?.active} (active)</option>
              {(prof?.profiles || []).filter((p: any) => !p.active).map((p: any) => <option key={p.profile} value={p.profile}>{p.profile}</option>)}
            </select>
            <span className={`mt-1.5 block text-[12px] ${unconfigured ? 'text-signal' : 'text-ink-3'}`}>
              {unconfigured ? 'No provider configured for this profile' : ready.length ? `${ready.map((p: any) => p.name).join(', ')} ready` : 'Reads pages and labels bill lines'}
            </span>
          </label>
          <div>
            <span className="kicker flex items-center gap-1.5"><ScrollText size={13} />3 · Rule version</span>
            <div className="mt-2"><Segmented value={rules} onChange={setRules} options={[{ v: 'force', label: 'In force' }, { v: 'pin', label: 'Pin a version' }]} /></div>
            {rules === 'pin' ? (
              <select className="field w-full mt-2 font-mono text-[13px]" value={version || versions[0]?.v || ''} onChange={e => setVersion(e.target.value)}>
                {versions.map(x => <option key={x.v} value={x.v}>{x.v} · {x.states.includes('live') ? 'live' : x.states.join(', ')}</option>)}
              </select>
            ) : null}
            <span className="mt-1.5 block text-[12px] text-ink-3">{rules === 'force' ? 'Each claim is assessed with the live policy rules — the version in force on its admission date — exactly as officers see it.' : 'Score the gold claims against one chosen rule version, e.g. a draft before it goes live. The live version is listed first.'}</span>
          </div>
          <label className="lg:col-span-3 border-t hair pt-4 flex items-start gap-2.5 text-[13px] cursor-pointer">
            <input type="checkbox" className="mt-0.5" checked={withAgent} onChange={e => setWithAgent(e.target.checked)} />
            <span><span className="font-medium text-ink-2 inline-flex items-center gap-1.5"><Bot size={13} />Also run the AI agent on every claim</span>
              <span className="block text-[12px] text-ink-3">Scores the LangGraph agent against the gold answers beside the pipeline, and shows how often the two agree. Roughly doubles the model spend; the pipeline's own cost and time are kept apart.</span></span>
          </label>
          <label className="block lg:col-span-3">
            <span className="kicker">Label (optional)</span>
            <div className="mt-2 flex gap-2 max-w-[720px]">
              <input className="field flex-1 min-w-0" value={label} onChange={e => setLabel(e.target.value)} placeholder="e.g. after co-pay change" />
              <button type="button" className="btn btn-primary shrink-0" disabled={busy || !!unconfigured} onClick={start}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Play size={13} fill="currentColor" />}{busy ? 'Starting…' : 'Run evaluation'}
              </button>
            </div>
          </label>
      </div>
      {err && <div className="px-5 py-2.5 border-t hair text-[13px] text-signal bg-signal-soft">{err}</div>}
    </div>
  )
}
