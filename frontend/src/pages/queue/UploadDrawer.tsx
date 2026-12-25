import { useState } from 'react'
import { X } from 'lucide-react'
import { api, useApi } from '../../lib/api'

export function UploadDrawer({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const [claimId, setClaimId] = useState('')
  const [policy, setPolicy] = useState('')
  const [type, setType] = useState('hospitalisation')
  const [network, setNetwork] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const { data: reg } = useApi<any>('/api/rules/registry')
  const { data: agentCfg } = useApi<any>('/api/agent/settings')
  const [agent, setAgent] = useState<boolean | null>(null)     // null: follow the default from Settings
  const agentOn = agent ?? !!agentCfg?.live_default

  async function submit() {
    setBusy(true); setErr(null)
    const fd = new FormData()
    fd.append('claim_id', claimId); fd.append('policy_number', policy); fd.append('claim_type', type)
    if (network) fd.append('network', network)
    fd.append('agent_review', String(agentOn))
    files.forEach(f => fd.append('files', f))
    try { const r = await api<{ id: string }>('/api/claims', { method: 'POST', body: fd }); onDone(r.id) }
    catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/15" onClick={onClose}>
      <div className="w-[440px] h-full bg-paper border-l hair p-6 flex flex-col gap-5 shadow-[-12px_0_40px_-20px_rgba(0,0,0,.25)]" onClick={e => e.stopPropagation()}>
        <div className="flex items-start justify-between">
          <div><div className="eyebrow">Intake</div><h2 className="text-[18px] font-semibold">New claim</h2></div>
          <button className="btn btn-ghost px-1.5" onClick={onClose}><X size={16} /></button>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1"><span className="eyebrow">Claim ID</span><input className="field font-mono" value={claimId} onChange={e => setClaimId(e.target.value)} placeholder="CLM101" /></label>
          <label className="flex flex-col gap-1"><span className="eyebrow">Policy number</span><input className="field font-mono" value={policy} onChange={e => setPolicy(e.target.value)} placeholder="STH2402405" /></label>
          <label className="flex flex-col gap-1"><span className="eyebrow">Claim type</span>
            <select className="field" value={type} onChange={e => setType(e.target.value)}>
              {(reg?.claim_types || ['hospitalisation']).map((t: string) => <option key={t} value={t}>{t.replace('_', ' ')}</option>)}
            </select></label>
          <label className="flex flex-col gap-1"><span className="eyebrow">Network hospital</span>
            <select className="field" value={network} onChange={e => setNetwork(e.target.value)}>
              <option value="">Unknown</option><option value="true">Yes</option><option value="false">No</option>
            </select></label>
        </div>
        <label className="border border-dashed border-rule-strong rounded-lg p-6 text-center cursor-pointer hover:bg-paper-2 transition-colors"
          onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); setFiles([...files, ...Array.from(e.dataTransfer.files)]) }}>
          <input type="file" multiple accept=".pdf,image/*" className="hidden" onChange={e => setFiles([...files, ...Array.from(e.target.files || [])])} />
          <div className="text-[14px] font-medium text-ink-2">Drop bills, discharge summary, prescriptions, ID</div>
          <div className="text-[12px] text-ink-3 mt-1">PDF scans or phone photos · several files at once</div>
        </label>
        {files.length > 0 && (
          <ul className="text-[12.5px] divide-y divide-rule border-y hair">
            {files.map((f, i) => (
              <li key={i} className="flex items-center justify-between py-1.5">
                <span className="font-mono truncate">{f.name}</span>
                <span className="flex items-center gap-3 text-ink-3 num">{(f.size / 1024).toFixed(0)} KB
                  <button className="text-ink-4 hover:text-signal" onClick={() => setFiles(files.filter((_, j) => j !== i))}><X size={13} /></button></span>
              </li>
            ))}
          </ul>
        )}
        <label className="flex items-start gap-2.5 text-[13px] cursor-pointer">
          <input type="checkbox" className="mt-0.5" checked={agentOn} onChange={e => setAgent(e.target.checked)} />
          <span><span className="font-medium text-ink-2">Also run the AI agent review</span>
            <span className="block text-[12px] text-ink-3">A second, independent assessment shown beside the pipeline's. Extra model calls.{agentCfg?.live_default ? ' On by default (Settings).' : ''}</span></span>
        </label>
        {err && <div className="text-signal text-[12.5px]">{err}</div>}
        <div className="mt-auto flex justify-end gap-2">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy || !claimId || !policy || !files.length} onClick={submit}>{busy ? 'Uploading…' : 'Submit for assessment'}</button>
        </div>
      </div>
    </div>
  )
}
