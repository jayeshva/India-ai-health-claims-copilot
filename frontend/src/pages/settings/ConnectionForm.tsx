import { useState } from 'react'
import { Check, ShieldAlert, ShieldCheck, Trash2, Upload, X, Zap, RefreshCw } from 'lucide-react'
import { api } from '../../lib/api'
import { Mono } from '../../components/ui'
import { REGION_NOTE } from '../../constants/labels'

export function ConnectionForm({ c, regions, reload, onDeleted }: { c: any; regions: string[]; reload: () => void; onDeleted: () => void }) {
  const [values, setValues] = useState<Record<string, any>>(() => Object.fromEntries(c.fields.filter((f: any) => !f.secret).map((f: any) => [f.key, f.source === 'saved' ? f.value : ''])))
  const [secrets, setSecrets] = useState<Record<string, string>>({})
  const [clear, setClear] = useState<string[]>([])
  const [region, setRegion] = useState(c.region)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [models, setModels] = useState<any[] | null>(null)
  const [modelErr, setModelErr] = useState<string | null>(null)
  const [loadingModels, setLoadingModels] = useState(false)
  const [filter, setFilter] = useState('')
  const [model, setModel] = useState(c.last_test?.model || '')
  const [test, setTest] = useState<any>(c.last_test)
  const [testing, setTesting] = useState(false)
  const dirty = Object.values(secrets).some(Boolean) || clear.length > 0 || region !== c.region ||
    c.fields.some((f: any) => !f.secret && (values[f.key] ?? '') !== (f.source === 'saved' ? f.value ?? '' : ''))

  async function save() {
    setBusy(true); setMsg(null)
    try {
      const vals = Object.fromEntries(Object.entries(values).filter(([, v]) => v !== '' && v !== undefined))
      await api(`/api/ai/connections/${c.name}`, { method: 'PUT', json: { region, values: vals, secrets, clear } })
      setSecrets({}); setClear([]); setMsg({ ok: true, text: 'Saved. Profiles using this connection pick it up immediately.' }); reload()
    } catch (e: any) { setMsg({ ok: false, text: e.message }) } finally { setBusy(false) }
  }
  async function loadModels() {
    setLoadingModels(true); setModelErr(null)
    try { const r = await api<any>(`/api/ai/connections/${c.name}/models`); setModels(r.models) }
    catch (e: any) { setModelErr(e.message) } finally { setLoadingModels(false) }
  }
  async function runTest() {
    setTesting(true)
    try { setTest(await api(`/api/ai/connections/${c.name}/test`, { method: 'POST', json: { model } })); reload() }
    catch (e: any) { setTest({ ok: false, message: e.message }) } finally { setTesting(false) }
  }
  const shown = (models || []).filter(m => !filter || m.id.toLowerCase().includes(filter.toLowerCase()))

  return (
    <div>
      <div className="flex items-baseline justify-between border-b hair pb-1.5">
        <h2 className="text-[17px] font-semibold tracking-[-0.01em]">{c.label}</h2>
        <span className="text-[11.5px] text-ink-3"><Mono>{c.name}</Mono> · {c.type_label} · adapter <Mono>{c.adapter}</Mono></span>
      </div>
      <p className="text-[12.5px] text-ink-2 mt-2 max-w-[760px] leading-relaxed">{c.help}</p>

      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-10 mt-5">
        {/* credentials */}
        <div>
          <div className="eyebrow mb-2">Where it runs</div>
          <div className="flex border border-rule-strong rounded-md w-fit overflow-hidden">
            {regions.map(r => (
              <button key={r} disabled={c.region_locked} onClick={() => setRegion(r)}
                className={`px-3 h-7 text-[12px] border-r last:border-r-0 border-rule-strong ${region === r ? 'bg-ink text-paper' : c.region_locked ? 'text-ink-4' : 'hover:bg-paper-2'}`}>{r}</button>
            ))}
          </div>
          <div className={`text-[11.5px] mt-1.5 flex items-center gap-1 ${region === 'global' ? 'text-ochre' : 'text-ink-3'}`}>
            {region === 'global' ? <ShieldAlert size={12} /> : <ShieldCheck size={12} />}
            {c.region_locked
              ? <>{REGION_NOTE[region]}. Set automatically from the location: asia-south1 (Mumbai) and asia-south2 (Delhi) count as India.</>
              : <>{REGION_NOTE[region]}. The residency guard uses this label; confirm the endpoint before relying on it.</>}
          </div>

          <div className="eyebrow mt-6 mb-2">Credentials</div>
          <div className="flex flex-col gap-3">
            {c.fields.map((f: any) => (
              <label key={f.key} className="flex flex-col gap-1">
                <span className="flex items-baseline gap-2 text-[12px]">
                  <span className="text-ink-2 font-medium">{f.label}</span>{f.optional && <span className="text-ink-4">optional</span>}
                  {f.source && <span className={`ml-auto text-[10.5px] ${f.source === 'saved' ? 'text-ledger' : 'text-ink-3'}`}>
                    {f.source === 'saved' ? 'saved here' : f.source === 'environment' ? `from env ${f.env}` : 'default'}</span>}
                </span>
                {f.kind === 'bool' ? (
                  <select className="field w-32" value={String(values[f.key] === '' ? f.value : values[f.key])} onChange={e => setValues({ ...values, [f.key]: e.target.value === 'true' })}>
                    <option value="true">Yes</option><option value="false">No</option>
                  </select>
                ) : f.secret ? (
                  f.multiline ? (
                    <div className="flex flex-col gap-1.5">
                      <textarea className="field font-mono text-[11.5px]" rows={4} value={secrets[f.key] || ''} onChange={e => setSecrets({ ...secrets, [f.key]: e.target.value })}
                        placeholder={f.value ? `${f.value}. Paste to replace.` : 'Paste the JSON key, or upload the file'} />
                      <span className="flex gap-3 text-[11.5px]">
                        <label className="link cursor-pointer inline-flex items-center gap-1"><Upload size={11} />Upload .json
                          <input type="file" accept=".json,application/json" className="hidden" onChange={async e => { const file = e.target.files?.[0]; if (file) setSecrets({ ...secrets, [f.key]: await file.text() }) }} /></label>
                        {f.value && f.source === 'saved' && <button className="text-signal hover:underline" onClick={e => { e.preventDefault(); setClear([...clear, f.key]) }}>{clear.includes(f.key) ? 'will be removed on save' : 'Remove saved key'}</button>}
                      </span>
                    </div>
                  ) : (
                    <span className="flex gap-2 items-center">
                      <input type="password" autoComplete="off" className="field flex-1 font-mono" value={secrets[f.key] || ''} onChange={e => setSecrets({ ...secrets, [f.key]: e.target.value })}
                        placeholder={f.value ? `${f.value}  (type to replace)` : 'not set'} />
                      {f.value && f.source === 'saved' && (
                        <button title="Remove saved value" className={`btn btn-ghost h-7 px-1.5 ${clear.includes(f.key) ? 'text-signal' : 'text-ink-4'}`} onClick={e => { e.preventDefault(); setClear(clear.includes(f.key) ? clear.filter(x => x !== f.key) : [...clear, f.key]) }}><X size={13} /></button>
                      )}
                    </span>
                  )
                ) : f.options ? (
                  <select className="field font-mono text-[12.5px]" value={values[f.key] || f.value || ''} onChange={e => setValues({ ...values, [f.key]: e.target.value })}>
                    {f.options.map((o: string) => <option key={o} value={o}>{o}</option>)}
                  </select>
                ) : (
                  <input className="field font-mono text-[12.5px]" value={values[f.key] ?? ''} onChange={e => setValues({ ...values, [f.key]: e.target.value })} placeholder={f.value || ''} />
                )}
              </label>
            ))}
          </div>
          {msg && <div className={`text-[12px] mt-3 ${msg.ok ? 'text-ledger' : 'text-signal'}`}>{msg.text}</div>}
          <div className="flex items-center gap-2 mt-4">
            <button className="btn btn-primary" disabled={busy || !dirty} onClick={save}>{busy ? 'Saving…' : 'Save connection'}</button>
            {!c.builtin && <button className="btn text-signal ml-auto" onClick={async () => { if (confirm(`Remove connection ${c.name}?`)) { await api(`/api/ai/connections/${c.name}`, { method: 'DELETE' }); onDeleted() } }}><Trash2 size={13} />Remove</button>}
          </div>
        </div>

        {/* models + test */}
        <div>
          <div className="flex items-baseline justify-between mb-2">
            <div className="eyebrow">Available models</div>
            <button className="btn h-7" disabled={loadingModels || dirty} onClick={loadModels} title={dirty ? 'Save first' : ''}><RefreshCw size={12} className={loadingModels ? 'animate-spin' : ''} />{models ? 'Refresh' : 'Load models'}</button>
          </div>
          {modelErr && <div className="text-[12px] text-signal mb-2 break-words">{modelErr}</div>}
          {models ? (
            <>
              <input className="field w-full mb-2" value={filter} onChange={e => setFilter(e.target.value)} placeholder={`Filter ${models.length} models`} />
              <ul className="border-y hair max-h-[300px] overflow-y-auto">
                {shown.map(m => (
                  <li key={m.id}>
                    <button onClick={() => setModel(m.id)} className={`w-full text-left px-2 py-1.5 border-b hair last:border-b-0 flex items-center gap-2 text-[12.5px] ${model === m.id ? 'bg-ledger-soft' : 'hover:bg-paper-2'}`}>
                      <span className={`w-3 ${model === m.id ? 'text-ledger' : 'text-transparent'}`}><Check size={12} /></span>
                      <span className="font-mono truncate">{m.id}</span>
                      {m.vision && <span className="ml-auto text-[10px] uppercase tracking-wider text-ink-3 shrink-0">vision</span>}
                    </button>
                  </li>
                ))}
                {!shown.length && <li className="text-[12px] text-ink-3 p-2">No models match.</li>}
              </ul>
            </>
          ) : <div className="text-[12px] text-ink-3 border-y hair py-3">Save credentials, then load the models this connection can see. Vision models can read pages; text models can label lines and chat.</div>}

          <div className="eyebrow mt-6 mb-2">Test</div>
          <div className="flex gap-2">
            <input className="field flex-1 font-mono text-[12.5px]" value={model} onChange={e => setModel(e.target.value)} placeholder="model id" />
            <button className="btn" disabled={!model || testing || dirty} onClick={runTest}><Zap size={12} />{testing ? 'Testing…' : 'Test connection'}</button>
          </div>
          {test && (
            <div className={`mt-2.5 border-l-2 pl-3 py-0.5 text-[12px] ${test.ok ? 'border-ledger' : 'border-signal'}`}>
              <div className={test.ok ? 'text-ledger font-medium' : 'text-signal font-medium'}>{test.ok ? 'Working' : 'Failed'}{test.model ? <span className="font-mono font-normal text-ink-2"> · {test.model}</span> : null}{test.latency_ms ? <span className="text-ink-3 font-normal num"> · {(test.latency_ms / 1000).toFixed(1)}s</span> : null}</div>
              <div className="text-ink-2 break-words">{test.message}</div>
              {test.at && <div className="text-ink-4 text-[11px]">{test.at.replace('T', ' ')}</div>}
            </div>
          )}
          <p className="text-[11.5px] text-ink-3 mt-3 leading-snug">The test sends one short text prompt and checks for a JSON reply. No claim data is sent.</p>
        </div>
      </div>
    </div>
  )
}
