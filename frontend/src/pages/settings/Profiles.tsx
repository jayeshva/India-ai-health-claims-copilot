import { useEffect, useMemo, useState } from 'react'
import { NavLink } from 'react-router-dom'
import { Check, Plus, ShieldAlert, ShieldCheck, Trash2, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { Mono } from '../../components/ui'
import { REGION_NOTE, TASK_LABELS } from '../../constants/labels'
import { RegionMark } from './Connections'
import { ModelInput, Routing } from './ModelFields'

export function Profiles({ conns }: { conns: any }) {
  const { data, reload } = useApi<any>('/api/ai/profiles')
  const [sel, setSel] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const name = sel || data?.active
  if (!data) return <div className="text-ink-3">Loading…</div>
  return (
    <div className="grid grid-cols-[300px_minmax(0,1fr)] gap-4 items-start [&>*:last-child]:bg-paper [&>*:last-child]:border [&>*:last-child]:border-rule [&>*:last-child]:rounded-[16px] [&>*:last-child]:p-6 [&>*:last-child]:shadow-[0_1px_1px_rgba(60,36,20,.03),0_6px_20px_-10px_rgba(60,36,20,.10)]">
      <aside className="card overflow-hidden">
        <ul className="[&>li:last-child>button]:border-b-0">
          {data.profiles.map((p: any) => {
            const india = (p.allowed_regions || []).every((r: string) => r === 'india' || r === 'local')
            const ready = (p.providers || []).some((x: any) => x.configured && x.allowed)
            return (
              <li key={p.profile}>
                <button onClick={() => { setSel(p.profile); setCreating(false) }} className={`w-full text-left px-3.5 py-3 border-b hair ${name === p.profile && !creating ? 'bg-paper-2' : 'hover:bg-paper-2'}`}>
                  <span className="flex items-center gap-2">
                    <Mono className="text-[12.5px] text-ink font-medium">{p.profile}</Mono>
                    {p.active && <span className="text-[10px] uppercase tracking-wider text-ledger font-medium">active</span>}
                    <span className="ml-auto flex items-center gap-1.5">{p.origin === 'custom' && <span className="text-[10px] text-ink-3 uppercase tracking-wider">custom</span>}
                      {india ? <ShieldCheck size={13} className="text-ledger" /> : <ShieldAlert size={13} className="text-ochre" />}</span>
                  </span>
                  <span className="block text-[11px] text-ink-3 mt-0.5 leading-snug">{ready ? p.description : 'No configured provider yet'}</span>
                </button>
              </li>
            )
          })}
        </ul>
        <button className="btn mt-3 w-full justify-center" onClick={() => setCreating(true)}><Plus size={13} />New custom profile</button>
      </aside>
      <section className="min-w-0">
        {creating ? <CustomProfileEditor conns={conns} onSaved={n => { setCreating(false); reload(); setSel(n) }} />
          : name && <ProfileEditor key={name} name={name} conns={conns} active={data.active === name} reload={reload} />}
      </section>
    </div>
  )
}

export function ProfileEditor({ name, conns, active, reload }: { name: string; conns: any; active: boolean; reload: () => void }) {
  const { data: p, reload: reloadP } = useApi<any>(`/api/ai/profiles/${name}`)
  const [models, setModels] = useState<Record<string, string>>({})
  const [tasks, setTasks] = useState<any>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [editCustom, setEditCustom] = useState(false)
  useEffect(() => {
    if (!p) return
    setModels(Object.fromEntries(p.effective.providers.map((x: any) => [x.name, x.model])))
    setTasks(p.effective.tasks)
  }, [p])
  if (!p || !tasks) return <div className="text-ink-3">Loading…</div>
  if (editCustom) return <CustomProfileEditor conns={conns} initial={p.raw} onSaved={() => { setEditCustom(false); reloadP(); reload() }} />
  const eff = p.effective
  const providerNames = eff.providers.map((x: any) => x.name)
  const connLabel = (n: string) => conns.connections.find((c: any) => c.name === n)?.label || n

  async function save() {
    setMsg(null)
    try {
      const providers = Object.fromEntries(Object.entries(models).map(([k, v]) => [k, { model: v }]))
      await api(`/api/ai/profiles/${name}/overrides`, { method: 'PUT', json: { providers, tasks } })
      setMsg({ ok: true, text: 'Saved. New claims use this routing; claims already in progress finish on theirs.' }); reloadP(); reload()
    } catch (e: any) { setMsg({ ok: false, text: e.message }) }
  }
  async function activate() {
    try { await api('/api/ai/profiles/activate', { method: 'POST', json: { profile: name } }); reload() }
    catch (e: any) { setMsg({ ok: false, text: e.message }) }
  }

  return (
    <div>
      <div className="flex items-baseline justify-between border-b hair pb-1.5">
        <h2 className="text-[17px] font-semibold"><Mono className="text-[20px]">{name}</Mono> <span className="text-[12px] text-ink-3 font-sans ml-2">v{eff.version} · {p.origin === 'file' ? `backend/config/ai_profiles/${name}.yaml` : 'custom, stored in the database'}</span></h2>
        <span className="flex gap-2">
          {p.origin === 'custom' && <button className="btn h-7" onClick={() => setEditCustom(true)}>Edit providers</button>}
          {p.origin === 'custom' && !active && <button className="btn h-7 text-signal" onClick={async () => { await api(`/api/ai/custom-profiles/${name}`, { method: 'DELETE' }); reload() }}><Trash2 size={12} /></button>}
          {active ? <span className="text-[12px] text-ledger font-medium inline-flex items-center gap-1"><Check size={13} />Active</span> : <button className="btn btn-primary h-7" onClick={activate}>Make active</button>}
        </span>
      </div>
      <div className="text-[12.5px] text-ink-2 mt-2">{p.raw.description}</div>
      <div className="text-[12px] mt-1 flex items-center gap-1.5">Allowed regions: {eff.allowed_regions.map((r: string) => <RegionMark key={r} r={r} />)}</div>

      <div className="eyebrow mt-6 mb-1.5">Providers in this profile</div>
      <table className="w-full text-[12.5px]">
        <thead><tr className="eyebrow"><td className="pb-1.5">Name</td><td className="pb-1.5">Connection</td><td className="pb-1.5 w-[300px]">Model</td><td className="pb-1.5">Region</td><td className="pb-1.5">Status</td></tr></thead>
        <tbody>
          {eff.providers.map((x: any) => (
            <tr key={x.name} className="border-t hair">
              <td className="py-2 font-mono">{x.name}</td>
              <td className="py-2"><NavLink to="/settings/connections" className="link">{connLabel(x.connection)}</NavLink></td>
              <td className="py-2 pr-3"><ModelInput conn={x.connection} value={models[x.name] || ''} onChange={v => setModels({ ...models, [x.name]: v })} /></td>
              <td className="py-2"><span className={x.allowed ? '' : 'line-through opacity-60'}><RegionMark r={x.region} /></span></td>
              <td className="py-2 text-[11.5px]">{!x.allowed ? <span className="text-signal">blocked by residency guard</span> : x.configured ? <span className="text-ledger">ready</span> : <NavLink to="/settings/connections" className="text-ochre hover:underline">needs credentials</NavLink>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="eyebrow mt-7 mb-1.5">Task routing</div>
      <Routing providers={providerNames} tasks={tasks} setTasks={setTasks} />
      {msg && <div className={`text-[12px] mt-3 ${msg.ok ? 'text-ledger' : 'text-signal'}`}>{msg.text}</div>}
      <div className="mt-4 flex items-center gap-3">
        <button className="btn btn-primary" onClick={save}>Save models and routing</button>
        <span className="text-[11.5px] text-ink-3">Before activating a change, compare it with the current profile in <NavLink to="/evals" className="link">Evals</NavLink>.</span>
      </div>
    </div>
  )
}

export function CustomProfileEditor({ conns, initial, onSaved }: { conns: any; initial?: any; onSaved: (name: string) => void }) {
  const [name, setName] = useState(initial?.profile || '')
  const [desc, setDesc] = useState(initial?.description || '')
  const [regions, setRegions] = useState<string[]>(initial?.allowed_regions || ['india', 'local'])
  const [rows, setRows] = useState<{ name: string; connection: string; model: string }[]>(
    initial ? Object.entries(initial.providers).map(([k, v]: any) => ({ name: k, connection: v.connection, model: v.model }))
      : [{ name: 'primary', connection: conns.connections.find((c: any) => c.configured)?.name || conns.connections[0].name, model: '' }])
  const [tasks, setTasks] = useState<any>(initial?.tasks || {})
  const [err, setErr] = useState<string | null>(null)
  const pnames = rows.map(r => r.name).filter(Boolean)
  const effTasks = useMemo(() => Object.fromEntries(Object.keys(TASK_LABELS).map(t => [t, tasks[t] && pnames.includes(tasks[t].provider) ? tasks[t] : { provider: pnames[0], fallback: [] }])), [tasks, pnames.join()])
  const regionOf = (c: string) => conns.connections.find((x: any) => x.name === c)?.region

  async function save() {
    setErr(null)
    try {
      await api(`/api/ai/custom-profiles/${name}`, { method: 'PUT', json: {
        description: desc, allowed_regions: regions,
        providers: Object.fromEntries(rows.map(r => [r.name, { connection: r.connection, model: r.model }])), tasks: effTasks,
      } })
      onSaved(name)
    } catch (e: any) { setErr(e.message) }
  }

  return (
    <div>
      <h2 className="text-[17px] font-semibold border-b hair pb-1.5">{initial ? `Edit ${initial.profile}` : 'New custom profile'}</h2>
      <div className="grid grid-cols-[220px_1fr] gap-3 mt-4">
        <label className="flex flex-col gap-1"><span className="eyebrow">Name</span>
          <input className="field font-mono" disabled={!!initial} value={name} onChange={e => setName(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''))} placeholder="pilot-mumbai" /></label>
        <label className="flex flex-col gap-1"><span className="eyebrow">Description</span>
          <input className="field" value={desc} onChange={e => setDesc(e.target.value)} placeholder="What this profile is for" /></label>
      </div>
      <div className="mt-4">
        <div className="eyebrow mb-1.5">Allowed regions</div>
        <div className="flex gap-4 text-[12.5px]">
          {conns.regions.map((r: string) => (
            <label key={r} className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" className="accent-ledger" checked={regions.includes(r)}
              onChange={e => setRegions(e.target.checked ? [...regions, r] : regions.filter(x => x !== r))} /><RegionMark r={r} /><span className="text-ink-3">{REGION_NOTE[r]}</span></label>
          ))}
        </div>
      </div>

      <div className="eyebrow mt-6 mb-1.5">Providers</div>
      <table className="w-full text-[12.5px]">
        <thead><tr className="eyebrow"><td className="pb-1.5 w-[150px]">Name</td><td className="pb-1.5 w-[240px]">Connection</td><td className="pb-1.5">Model</td><td /></tr></thead>
        <tbody>
          {rows.map((r, i) => {
            const blocked = !regions.includes(regionOf(r.connection))
            return (
              <tr key={i} className="border-t hair">
                <td className="py-2 pr-2"><input className="field font-mono text-[12px] w-full" value={r.name} onChange={e => setRows(rows.map((x, j) => j === i ? { ...x, name: e.target.value.replace(/[^a-z0-9_]/g, '') } : x))} /></td>
                <td className="py-2 pr-2">
                  <select className="field w-full text-[12px]" value={r.connection} onChange={e => setRows(rows.map((x, j) => j === i ? { ...x, connection: e.target.value, model: '' } : x))}>
                    {conns.connections.map((c: any) => <option key={c.name} value={c.name}>{c.label}{c.configured ? '' : ' (not set up)'}</option>)}
                  </select>
                  {blocked && <div className="text-[11px] text-signal mt-0.5">region {regionOf(r.connection)} not allowed</div>}
                </td>
                <td className="py-2 pr-2"><ModelInput conn={r.connection} value={r.model} onChange={v => setRows(rows.map((x, j) => j === i ? { ...x, model: v } : x))} /></td>
                <td className="py-2 text-right">{rows.length > 1 && <button className="text-ink-4 hover:text-signal" onClick={() => setRows(rows.filter((_, j) => j !== i))}><X size={14} /></button>}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <button className="btn h-7 mt-2" onClick={() => setRows([...rows, { name: `fallback${rows.length}`, connection: conns.connections[0].name, model: '' }])}><Plus size={12} />Add provider</button>

      <div className="eyebrow mt-7 mb-1.5">Task routing</div>
      <Routing providers={pnames} tasks={effTasks} setTasks={setTasks} />
      {err && <div className="text-signal text-[12px] mt-3">{err}</div>}
      <div className="mt-4"><button className="btn btn-primary" disabled={name.length < 2 || rows.some(r => !r.model || !r.name)} onClick={save}>Save profile</button></div>
    </div>
  )
}
