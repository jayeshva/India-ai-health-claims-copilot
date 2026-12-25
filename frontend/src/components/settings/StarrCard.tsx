import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, Copy, Loader2, Plug, Send, SlidersHorizontal, Webhook, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { HttpExchange } from '../EventList'

type Cfg = Record<string, any>
const FIELDS = ['url', 'username', 'timeout_s', 'max_attempts', 'session_max_calls', 'session_max_seconds', 'sending', 'sweep_minutes',
  'eval_hook', 'public_base_url', 'max_download_mb', 'max_pages_per_claim']

/** Settings → Starr core: how ClaimProof talks to Starr, whether decisions are sent, and the evaluation hook. */
export default function StarrCard() {
  const { data, reload } = useApi<any>('/api/starr', { poll: 10000 })
  const [f, setF] = useState<Cfg | null>(null)
  const [pw, setPw] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (data && !f) setF(data.config) }, [data, f])
  if (!data || !f) return <div className="card p-6 text-ink-3 text-[13px]">Loading…</div>
  const c = data.config, st = data.status
  const set = (k: string, v: any) => setF({ ...f, [k]: v })
  const changes = Object.fromEntries(FIELDS.filter(k => f[k] !== c[k]).map(k => [k, f[k]]))
  const nChanges = Object.keys(changes).length + (pw ? 1 : 0)
  const waiting = (st.outbox.pending || 0) + (st.outbox.sent || 0) + (st.outbox.mismatch || 0)

  async function save() {
    setBusy(true); setMsg(null)
    try {
      const r = await api<any>('/api/starr', { method: 'PUT', json: { ...changes, ...(pw ? { password: pw } : {}) } })
      setF(r.config); setPw(''); reload()
      setMsg({ ok: true, text: 'Saved. Takes effect within 30 seconds.' })
    } catch (e: any) { setMsg({ ok: false, text: e.message }) } finally { setBusy(false) }
  }

  return (
    <div className="space-y-5">
      {/* at a glance */}
      <div className="card grid grid-cols-2 md:grid-cols-4 divide-x hair">
        <Glance k="Sending decisions" v={c.sending ? 'On' : 'Paused'} tone={c.sending ? 'good' : 'ochre'} />
        <Glance k="Waiting to send" v={String(waiting)} sub={<Link to="/ops" className="text-ledger hover:underline">see in Operations</Link>} />
        <Glance k="Calls to Starr" v={String(st.stats.calls)} sub={`since the server started · ${st.stats.retries} retried`} />
        <Glance k="Evaluation hook" v={c.eval_hook ? 'On' : 'Off'} tone={c.eval_hook ? 'good' : undefined} />
      </div>

      <div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(0,460px)] gap-5 items-start">
      <div className="space-y-5 min-w-0">
      {/* connection */}
      <Section icon={Plug} title="Connection" note="Where the Starr core system is and how ClaimProof signs in to it.">
        <Field label="Starr core URL"><input className="field w-full font-mono" value={f.url} onChange={e => set('url', e.target.value)} /></Field>
        <div className="grid md:grid-cols-2 gap-3">
          <Field label="Username"><input className="field w-full font-mono" value={f.username} onChange={e => set('username', e.target.value)} autoComplete="off" /></Field>
          <Field label="Password" hint={c.password_source === 'saved' ? 'Saved here, encrypted. Type a new one to replace it.' : 'Taken from the server settings file. Type one to save it here instead.'}>
            <input className="field w-full font-mono" type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete="new-password"
              placeholder={c.password_set ? '•••••••• (set — type to change)' : 'not set'} />
          </Field>
        </div>
        <TestConnection url={f.url} username={f.username} password={pw} />

      </Section>

      {/* sending */}
      <Section icon={Send} title="Sending decisions to Starr" note="When an officer submits a decision, ClaimProof sends it to Starr and checks that Starr recorded the same amount.">
        <Toggle on={f.sending} onChange={v => set('sending', v)} label="Send decisions to Starr"
          note={f.sending ? 'On: decisions are sent as soon as they are submitted.' : 'Paused: decisions are kept and sent once you turn this back on.'} />
        <div className="flex items-center gap-2 text-[13px]">
          <span>If a send fails, try again every</span>
          <input type="number" min={data.limits.sweep_minutes[0]} max={data.limits.sweep_minutes[1]} className="field w-20 tabular-nums"
            value={f.sweep_minutes} onChange={e => set('sweep_minutes', e.target.value === '' ? '' : Number(e.target.value))} />
          <span>minutes.</span>
        </div>
      </Section>

      {/* hook */}
      <Section icon={Webhook} title="Evaluation hook" note="Lets an outside test system send claims to ClaimProof and read the results. It needs no sign-in, so keep it off when no evaluation is running.">
        <Toggle on={f.eval_hook} onChange={v => set('eval_hook', v)} label="Accept claims through the hook"
          note={f.eval_hook ? 'On: anyone with the address can submit a claim.' : 'Off: the hook answers “not found”.'} />
        <Field label="This server's public address" hint="Put the address the test system uses to reach ClaimProof. The hook's replies link back to it.">
          <input className="field w-full font-mono" value={f.public_base_url} onChange={e => set('public_base_url', e.target.value)} />
        </Field>
        <div className="rounded-lg border hair divide-y hair">
          <Endpoint method="POST" url={data.hooks.submit_url} note="Send a claim: claim_id, policy_number, files (links) and, optionally, network." />
          <Endpoint method="GET" url={data.hooks.status_url} note="Read the result: decision, payable amount, fields and fraud flags." />
        </div>
      </Section>

      </div>

      {/* advanced, always visible on the right */}
      <div className="card xl:sticky xl:top-4">
        <div className="card-head"><h3 className="card-title flex items-center gap-2"><SlidersHorizontal size={15} className="text-ink-3" />Advanced settings</h3></div>
        <div className="p-5 space-y-5">
          <p className="text-[12.5px] text-ink-2 leading-relaxed -mt-1">The defaults suit the Starr sandbox. Change them only if Starr asks you to.</p>
          <Group title="Timing and retries">
            <Num k="timeout_s" f={f} set={set} lim={data.limits} label="Wait for a reply up to" unit="seconds"
              help="If Starr hasn't answered by then, the call counts as failed and is tried again." />
            <Num k="max_attempts" f={f} set={set} lim={data.limits} label="Tries per call" unit="tries"
              help="When Starr is busy or slow, ClaimProof waits a little longer each time, then gives up after this many." />
            <Num k="session_max_calls" f={f} set={set} lim={data.limits} label="Sign in again after" unit="calls"
              help="A Starr session allows 25 calls. ClaimProof signs in again a little before that." />
            <Num k="session_max_seconds" f={f} set={set} lim={data.limits} label="…or after" unit="seconds"
              help="A Starr session lasts 5 minutes (300 s). ClaimProof signs in again a little before that." />
          </Group>
          <Group title="Evaluation hook limits">
            <Num k="max_download_mb" f={f} set={set} lim={data.limits} label="Largest file accepted" unit="MB" help="Bigger files are refused." />
            <Num k="max_pages_per_claim" f={f} set={set} lim={data.limits} label="Most pages per claim" unit="pages" help="Claims with more pages are refused." />
          </Group>
        </div>
      </div>
      </div>

      <div className="card sticky bottom-3 z-10 px-4 py-3 flex items-center gap-3">
        <button type="button" className="btn btn-primary" disabled={!nChanges || busy} onClick={save}>
          {busy && <Loader2 size={14} className="animate-spin" />}Save changes</button>
        <button type="button" className="btn btn-ghost" disabled={!nChanges || busy} onClick={() => { setF(c); setPw(''); setMsg(null) }}>Discard</button>
        {nChanges > 0 && <span className="text-[12px] text-ink-3">{nChanges} unsaved change{nChanges > 1 ? 's' : ''}</span>}
        {msg && <span className={`text-[12.5px] ${msg.ok ? 'text-good' : 'text-signal'}`}>{msg.text}</span>}
      </div>
    </div>
  )
}

function Glance({ k, v, sub, tone }: { k: string; v: string; sub?: React.ReactNode; tone?: 'good' | 'ochre' }) {
  return (
    <div className="px-4 py-3 min-w-0">
      <div className="text-[11.5px] text-ink-3">{k}</div>
      <div className={`text-[18px] font-semibold tabular-nums ${tone === 'good' ? 'text-good' : tone === 'ochre' ? 'text-ochre' : ''}`}>{v}</div>
      {sub && <div className="text-[11.5px] text-ink-3 truncate">{sub}</div>}
    </div>
  )
}

function Section({ icon: Icon, title, note, children }: { icon: any; title: string; note: string; children: React.ReactNode }) {
  return (
    <div className="card">
      <div className="card-head"><h3 className="card-title flex items-center gap-2"><Icon size={15} className="text-ink-3" />{title}</h3></div>
      <div className="p-5 space-y-4">
        <p className="text-[12.5px] text-ink-2 leading-relaxed -mt-1">{note}</p>
        {children}
      </div>
    </div>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return <label className="block min-w-0"><span className="kicker">{label}</span><div className="mt-1">{children}</div>{hint && <div className="text-[11.5px] text-ink-3 mt-1">{hint}</div>}</label>
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-3 border-t hair pt-4 first-of-type:border-0 first-of-type:pt-0">
      <div className="text-[12px] font-semibold uppercase tracking-wide text-ink-3">{title}</div>
      <div className="grid sm:grid-cols-2 gap-x-4 gap-y-3">{children}</div>
    </div>
  )
}

function Num({ k, f, set, lim, label, unit, help }: { k: string; f: Cfg; set: (k: string, v: any) => void; lim: Record<string, [number, number]>;
  label: string; unit: string; help: string }) {
  const [lo, hi] = lim[k] || [0, 9999]
  return (
    <div className="min-w-0">
      <span className="kicker">{label}</span>
      <div className="mt-1 flex items-center gap-2">
        <input type="number" min={lo} max={hi} className="field w-24 tabular-nums" value={f[k]}
          onChange={e => set(k, e.target.value === '' ? '' : Number(e.target.value))} />
        <span className="text-[12.5px] text-ink-3">{unit}</span>
      </div>
      <div className="text-[11.5px] text-ink-3 mt-1">{help}</div>
    </div>
  )
}

function Toggle({ on, onChange, label, note }: { on: boolean; onChange: (v: boolean) => void; label: string; note: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} onClick={() => onChange(!on)}
      className="w-full flex items-center gap-3 rounded-lg border hair px-3 py-2.5 text-left hover:bg-paper-2">
      <span className={`relative inline-flex h-5 w-9 shrink-0 rounded-full transition-colors ${on ? 'bg-ledger' : 'bg-ink-3/30'}`}>
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${on ? 'left-[18px]' : 'left-0.5'}`} />
      </span>
      <span className="min-w-0">
        <span className="block text-[13px] font-medium">{label}</span>
        <span className="block text-[11.5px] text-ink-3">{note}</span>
      </span>
    </button>
  )
}

function Endpoint({ method, url, note }: { method: string; url: string; note: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="px-3 py-2.5 min-w-0">
      <div className="flex items-center gap-2 min-w-0">
        <span className="font-mono text-[11px] font-semibold px-1.5 py-0.5 rounded bg-paper-2 text-ink-2 shrink-0">{method}</span>
        <span className="font-mono text-[12px] truncate min-w-0">{url}</span>
        <button type="button" className="ml-auto text-ink-3 hover:text-ink shrink-0" aria-label="Copy address"
          onClick={() => { navigator.clipboard?.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 1200) }}>
          {copied ? <Check size={13} className="text-good" /> : <Copy size={13} />}</button>
      </div>
      <div className="text-[11.5px] text-ink-3 mt-1">{note}</div>
    </div>
  )
}

function TestConnection({ url, username, password }: { url: string; username: string; password: string }) {
  const [policy, setPolicy] = useState('')
  const [res, setRes] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState(false)
  async function run() {
    setBusy(true); setRes(null); setOpen(false)
    try { setRes(await api('/api/starr/test', { method: 'POST', json: { url, username, password, policy_number: policy || null } })) }
    catch (e: any) { setRes({ ok: false, error: e.message }) } finally { setBusy(false) }
  }
  return (
    <div className="rounded-lg bg-paper-2 p-3 space-y-2.5">
      <div className="flex flex-wrap gap-2 items-center">
        <button type="button" className="btn" disabled={busy} onClick={run}>{busy && <Loader2 size={14} className="animate-spin" />}Test connection</button>
        <input className="field w-[250px] font-mono" placeholder="Policy number (optional)" value={policy} onChange={e => setPolicy(e.target.value)} />
        <span className="text-[11.5px] text-ink-3">Signs in with the values above. Nothing is saved.</span>
      </div>
      {res && (
        <div className={`text-[12.5px] rounded-lg px-3 py-2 flex items-start gap-2 ${res.ok ? 'bg-good-soft text-good' : 'bg-signal-soft text-signal'}`}>
          {res.ok ? <Check size={14} className="mt-0.5 shrink-0" /> : <X size={14} className="mt-0.5 shrink-0" />}
          <span className="min-w-0 break-words">{res.ok
            ? <>Connected in {res.ms} ms.{res.policy && <> Policy found: {res.policy.member}, {res.policy.plan}, age {res.policy.age}, sum insured ₹{Number(res.policy.sum_insured).toLocaleString('en-IN')}.</>}</>
            : res.error}</span>
          {res.http && <button type="button" className="ml-auto shrink-0 underline" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Show'} details</button>}
        </div>
      )}
      {open && res?.http && <div className="text-ink"><HttpExchange h={res.http} /></div>}
    </div>
  )
}
