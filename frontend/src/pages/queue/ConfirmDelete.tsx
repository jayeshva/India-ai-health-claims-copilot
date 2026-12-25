import { useState } from 'react'
import { Trash2 } from 'lucide-react'
import { api, type ClaimSummary } from '../../lib/api'
import { Mono } from '../../components/ui'

export function ConfirmDelete({ claims, onClose, onDone }: { claims: ClaimSummary[]; onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [skipped, setSkipped] = useState<{ claim_id: string; reason: string }[] | null>(null)
  const decided = claims.filter(c => c.status === 'decided').length
  async function go() {
    setBusy(true); setErr(null)
    try {
      const r = await api<{ deleted: any[]; skipped: any[] }>('/api/claims/delete', { method: 'POST', json: { ids: claims.map(c => c.id) } })
      if (r.skipped.length) setSkipped(r.skipped); else onDone()
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-ink/20" onClick={onClose}>
      <div role="dialog" aria-modal="true" className="w-[480px] bg-paper border border-rule-strong rounded-xl shadow-[0_20px_60px_-20px_rgba(0,0,0,.35)] p-6" onClick={e => e.stopPropagation()}>
        {skipped ? (
          <>
            <h2 className="text-[17px] font-semibold leading-tight">Some claims were not deleted</h2>
            <ul className="mt-3 text-[12.5px] space-y-1">{skipped.map(s => <li key={s.claim_id}><Mono>{s.claim_id}</Mono> <span className="text-ink-3">· {s.reason}</span></li>)}</ul>
            <p className="text-[12.5px] text-ink-3 mt-2">Try again once processing finishes. The rest were deleted.</p>
            <div className="flex justify-end mt-5"><button className="btn" onClick={onDone}>Close</button></div>
          </>
        ) : (
          <>
            <h2 className="text-[17px] font-semibold leading-tight">Delete {claims.length} claim{claims.length > 1 ? 's' : ''}?</h2>
            <p className="text-[13px] text-ink-2 mt-2">
              This permanently removes the documents, page images, readings, assessment, decisions and processing logs.
              It cannot be undone. The audit trail keeps a record of the deletion.
            </p>
            {decided > 0 && <p className="text-[12.5px] text-signal mt-2">{decided} of these already ha{decided > 1 ? 've' : 's'} an officer decision.</p>}
            <p className="text-[12px] text-ink-3 mt-2">Their bills will no longer count when checking new claims for duplicates.</p>
            <div className="mt-3 max-h-[140px] overflow-y-auto border-y hair py-1.5 flex flex-wrap gap-x-3 gap-y-1">
              {claims.map(c => <Mono key={c.id} className="text-ink-2">{c.claim_id}</Mono>)}
            </div>
            {err && <div className="text-signal text-[12.5px] mt-3">{err}</div>}
            <div className="flex justify-end gap-2 mt-5">
              <button className="btn" onClick={onClose} autoFocus>Cancel</button>
              <button className="btn !bg-signal !border-signal !text-paper hover:brightness-110" disabled={busy} onClick={go}>
                <Trash2 size={13} />{busy ? 'Deleting…' : `Delete ${claims.length}`}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
