import { useState } from 'react'
import { Bot, Check, Loader2 } from 'lucide-react'
import { api, useApi } from '../../lib/api'

const NODE_NOTE: Record<string, string> = {
  prepare: 'Loads the claim, its pages and the policy', agent: 'The model picks a tool or gives its assessment',
  tools: 'Runs the chosen tool', verify: 'Checks the answer; a failed check goes back to the agent', finalise: 'Stores the result and compares it with the pipeline',
}
const TOOL_NOTE: Record<string, string> = {
  get_policy: 'Member, plan, sum insured, waiting periods', search_policy: 'Vector search over the policy wording in force on the admission date',
  get_clause: 'One clause in full', prior_claims: 'Earlier claims with the same bill or patient', calc: 'Safe arithmetic for deductions',
}

/** Whether new live claims also get the AI agent review. Off by default: every review is extra model calls. */
export default function AgentCard() {
  const { data, reload } = useApi<any>('/api/agent/settings')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  if (!data) return <div className="card p-6 text-ink-3 text-[13px]">Loading…</div>

  async function toggle(on: boolean) {
    setBusy(true); setMsg(null)
    try {
      await api('/api/agent/settings', { method: 'PUT', json: { live_default: on } })
      setMsg({ ok: true, text: on ? 'New claims will also get an AI agent review.' : 'New claims will no longer get an AI agent review unless one is asked for.' })
      reload()
    } catch (e: any) { setMsg({ ok: false, text: e.message }) } finally { setBusy(false) }
  }

  return (
    <div className="grid lg:grid-cols-[minmax(0,640px)_minmax(0,1fr)] gap-6 items-start">
      <div className="card overflow-hidden">
        <div className="card-head">
          <h3 className="card-title flex items-center gap-2"><Bot size={15} className="text-ink-3" />AI agent review</h3>
          <span className="text-[12px] text-ink-3">{data.engine} · {data.prompt_version}</span>
        </div>
        <div className="p-5 space-y-4">
          <p className="text-[13px] text-ink-2 leading-relaxed">
            After the pipeline gives its recommendation, a LangGraph agent can assess the same claim on its own and show where the two differ.
            The pipeline still decides and the eval hook still returns the pipeline's result; the agent only flags what the officer should look at.
          </p>
          <label className="flex items-start gap-3 cursor-pointer">
            <input type="checkbox" className="mt-1" checked={data.live_default} disabled={busy} onChange={e => toggle(e.target.checked)} />
            <span className="text-[13px]"><span className="font-medium text-ink">Run it on every new claim</span>
              <span className="block text-[12.5px] text-ink-3">Uploaded claims and claims sent to the test hook (the hook result never waits for it). Up to {data.max_turns} model calls per claim. When this is off an officer can still run it on one claim, tick it on upload, or include it in an evaluation run.</span></span>
            {busy && <Loader2 size={14} className="animate-spin text-ink-3 mt-1" />}
          </label>
          {msg && <div className={`text-[12.5px] flex items-center gap-1.5 ${msg.ok ? 'text-good' : 'text-signal'}`}>{msg.ok && <Check size={13} />}{msg.text}</div>}
          <p className="text-[12px] text-ink-3">Which model it uses is the <span className="font-mono">AI agent review</span> task under Profiles &amp; routing.</p>
        </div>
      </div>
      <div className="card p-5 text-[12.5px] space-y-4">
        <div>
          <div className="kicker mb-2">Graph</div>
          <ol className="space-y-1">{(data.nodes || []).map((n: string) => (
            <li key={n} className="grid grid-cols-[80px_minmax(0,1fr)] gap-3"><span className="font-mono text-ink-2">{n}</span><span className="text-ink-3">{NODE_NOTE[n] || ''}</span></li>))}</ol>
        </div>
        <div>
          <div className="kicker mb-2">Tools</div>
          <ul className="space-y-1">{(data.tools || []).map((t: string) => (
            <li key={t} className="grid grid-cols-[110px_minmax(0,1fr)] gap-3"><span className="font-mono text-ink-2">{t}</span><span className="text-ink-3">{TOOL_NOTE[t] || ''}</span></li>))}</ul>
        </div>
      </div>
    </div>
  )
}
