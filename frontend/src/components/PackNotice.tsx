import { useState } from 'react'
import { Check, Copy, FolderInput, X } from 'lucide-react'
import { useApi } from '../lib/api'

type Status = { present: boolean; claims: number; deployed: boolean; where: string; path: string;
  parts: { name: string; what: string; present: boolean }[] }

/** Shown to administrators while the development claim pack is not on the server: what is missing and where it goes.
 *  Locally the pack is a folder in the repository (it is not published with the code); deployed it comes from a bucket. */
export default function PackNotice({ compact = false, dismissible = false }: { compact?: boolean; dismissible?: boolean }) {
  const { data } = useApi<Status>('/api/claims/pack/status', { poll: 15000 })
  const [hidden, setHidden] = useState(() => dismissible && sessionStorage.getItem('pack-notice') === 'hidden')
  const [copied, setCopied] = useState(false)
  if (!data || data.present || hidden) return null
  const cmd = data.deployed && data.where.startsWith('gs://') ? `gcloud storage rsync -r data/pack ${data.where}` : null
  return (
    <div role="status" className={`rounded-[8px] border border-ochre/35 bg-ochre-soft ${compact ? 'p-3' : 'p-4'} text-ink`}>
      <div className="flex items-start gap-3">
        <FolderInput size={18} className="text-ochre shrink-0 mt-0.5" />
        <div className="flex-1 min-w-0">
          <div className="text-[14px] font-semibold">Add the development claim pack</div>
          <p className="text-[13px] text-ink-2 mt-0.5">
            {data.deployed
              ? <>The sample claims, gold answers and policy wordings are read from <b>{data.where}</b>, and some of it is missing there. Upload the pack once; no redeploy is needed.</>
              : <>The sample claims, gold answers and policy wordings are not published with the code. Put the hackathon claim pack at <b>{data.where}</b>. It is picked up straight away, no restart needed.</>}
          </p>
          {!compact && (
            <ul className="mt-2.5 grid sm:grid-cols-2 gap-x-6 gap-y-1 text-[12.5px]">
              {data.parts.map(p => (
                <li key={p.name} className="flex items-center gap-2">
                  {p.present ? <Check size={13} className="text-good" /> : <X size={13} className="text-signal" />}
                  <code className="font-mono text-[12px]">{p.name}{p.name.includes('.') ? '' : '/'}</code>
                  <span className="text-ink-3 truncate">{p.what}</span>
                </li>
              ))}
            </ul>
          )}
          {cmd && (
            <div className="mt-2.5 flex items-center gap-2">
              <code className="flex-1 min-w-0 truncate rounded-[4px] border hair bg-paper px-2.5 h-8 flex items-center font-mono text-[12px]">{cmd}</code>
              <button type="button" className="btn !h-8 text-[12px]" onClick={() => navigator.clipboard?.writeText(cmd).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1200) })}>
                {copied ? <Check size={13} /> : <Copy size={13} />}Copy</button>
            </div>
          )}
          {!compact && <p className="mt-2 text-[12px] text-ink-3">Everything else works without it: uploads, ZIP imports, the evaluation hook and rules. Only the sample claims, the gold evaluation sets and the bundled policy wordings need it.</p>}
        </div>
        {dismissible && <button type="button" className="text-ink-4 hover:text-ink" aria-label="Hide until next sign-in"
          onClick={() => { sessionStorage.setItem('pack-notice', 'hidden'); setHidden(true) }}><X size={15} /></button>}
      </div>
    </div>
  )
}
