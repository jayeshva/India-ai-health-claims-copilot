import { useEffect, useState } from 'react'
import { Building2, Check, Loader2 } from 'lucide-react'
import { api, useApi } from '../../lib/api'

/** Hospitals empanelled with Starr (change request M7). A claim whose sender did not say whether the hospital is in
 *  the network is matched by the hospital name on its bill. A name missing from the list is not taken as "outside the
 *  network": the officer sets it on the claim page. */
export default function NetworkHospitalsCard() {
  const { data, reload } = useApi<{ hospitals: string[] }>('/api/rules/network-hospitals')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  useEffect(() => { if (data) setText(data.hospitals.join('\n')) }, [data])
  if (!data) return <div className="card p-6 text-ink-3 text-[13px]">Loading…</div>

  async function save() {
    setBusy(true); setMsg(null)
    try {
      const r = await api<{ hospitals: string[] }>('/api/rules/network-hospitals', { method: 'PUT', json: { hospitals: text.split('\n') } })
      setMsg({ ok: true, text: `${r.hospitals.length} hospital${r.hospitals.length === 1 ? '' : 's'} saved. New and re-run claims use the list.` })
      reload()
    } catch (e: any) { setMsg({ ok: false, text: e.message }) } finally { setBusy(false) }
  }

  return (
    <div className="grid lg:grid-cols-[minmax(0,640px)_minmax(0,1fr)] gap-6 items-start">
      <div className="card overflow-hidden">
        <div className="card-head">
          <h3 className="card-title flex items-center gap-2"><Building2 size={15} className="text-ink-3" />Network hospitals</h3>
          <span className="text-[12px] text-ink-3">{data.hospitals.length} listed</span>
        </div>
        <div className="p-5 space-y-3">
          <p className="text-[13px] text-ink-2 leading-relaxed">
            From 1 Jan 2027 a claim from a hospital outside Starr's network carries a 15% co-pay. One hospital per line, as it is printed on bills.
          </p>
          <textarea className="field w-full font-mono text-[12.5px] min-h-[220px]" value={text} onChange={e => setText(e.target.value)}
            placeholder={'Sunrise Multispeciality Hospital\nCity Care Hospital'} />
          <div className="flex items-center gap-3">
            <button className="btn btn-primary" disabled={busy} onClick={save}>{busy && <Loader2 size={14} className="animate-spin" />}Save list</button>
            {msg && <span className={`text-[12.5px] flex items-center gap-1.5 ${msg.ok ? 'text-good' : 'text-signal'}`}>{msg.ok && <Check size={13} />}{msg.text}</span>}
          </div>
        </div>
      </div>
      <div className="card p-5 text-[12.5px] space-y-2 text-ink-3">
        <div className="kicker mb-1">Where the network status comes from</div>
        <ol className="list-decimal pl-4 space-y-1">
          <li>The sender: the test hook always sends <span className="font-mono">network</span>; an upload may.</li>
          <li>Otherwise this list, matched on the hospital name read from the bill.</li>
          <li>Otherwise the officer sets it on the claim page, and the claim is priced again.</li>
        </ol>
        <p>Until it is known, no non-network co-pay is applied and the stress test shows what it would change.</p>
      </div>
    </div>
  )
}
