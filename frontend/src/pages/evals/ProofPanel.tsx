import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, X } from 'lucide-react'
import ClaimView from '../claim/ClaimView'

/** The claim proof in a side panel, so the evaluation stays where it was. */
export function ProofPanel({ pk, claim, run, onClose }: { pk: string; claim: string; run: string; onClose: () => void }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    window.addEventListener('keydown', k)
    return () => { window.removeEventListener('keydown', k); document.body.style.overflow = prev }
  }, [onClose])
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={`Proof for ${claim}`}>
      <div className="absolute inset-0 bg-ink/25" onClick={onClose} />
      <div className="relative h-full w-[min(1480px,96vw)] bg-canvas shadow-[0_0_40px_rgba(17,23,28,.2)] flex flex-col">
        <div className="h-12 shrink-0 bg-paper border-b hair px-5 flex items-center gap-3">
          <span className="text-[13px] text-ink-3">Proof for <span className="font-mono text-ink">{claim}</span> · run <span className="text-ink-2">{run}</span></span>
          <Link to={`/claims/${pk}`} className="ml-auto inline-flex items-center gap-1 text-[12.5px] text-ink-3 hover:text-ledger">Open as a page<ArrowUpRight size={13} /></Link>
          <button type="button" onClick={onClose} className="btn btn-ghost !px-2" title="Close (Esc)"><X size={16} /></button>
        </div>
        <div className="flex-1 overflow-y-auto"><ClaimView key={pk} pk={pk} onClose={onClose} backLabel={`Back to ${run}`} /></div>
      </div>
    </div>
  )
}
