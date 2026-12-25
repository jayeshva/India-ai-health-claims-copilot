import { RadioTower, Package, UserRound } from 'lucide-react'
import { type ClaimSummary } from '../../lib/api'
import { ago } from '../../lib/format'
import { Mono } from '../../components/ui'

export function SourceTag({ source }: { source?: string | null }) {
  if (source === 'eval_hook') return <span className="pill bg-ledger-soft text-ledger !h-5 !text-[11px] gap-1" title="Sent by the Starr core system through the claims intake hook"><RadioTower size={11} />Starr core</span>
  if (source === 'dataset') return <span className="pill bg-paper-3 text-ink-3 !h-5 !text-[11px] gap-1" title="Imported from the claims pack"><Package size={11} />Claim pack</span>
  return <span className="pill bg-paper-3 text-ink-3 !h-5 !text-[11px] gap-1" title="Uploaded by an officer"><UserRound size={11} />Manual</span>
}

/** The Starr intake strip: listening when the hook is on and idle, receiving while Starr claims are being read. */
export function StarrIntake({ claims, on }: { claims: ClaimSummary[]; on: boolean | undefined }) {
  const starr = claims.filter(c => c.source === 'eval_hook')
  const busy = starr.filter(c => ['queued', 'processing'].includes(c.status))
  const today = new Date().toDateString()
  const nToday = starr.filter(c => new Date(c.received_at).toDateString() === today).length
  const last = starr.reduce<string | null>((m, c) => (!m || c.received_at > m ? c.received_at : m), null)
  if (on === undefined) return null
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 border-b hair text-[12.5px] bg-paper-2">
      <span className="flex items-center gap-2 font-medium text-ink">
        <span className={`live-dot ${on ? '' : 'off'}`} aria-hidden />
        <RadioTower size={13} className={on ? 'text-ledger' : 'text-ink-4'} />
        {!on ? 'Starr core intake is off'
          : busy.length ? <>Receiving from Starr core · <Mono>{busy[0].claim_id}</Mono>{busy.length > 1 && <span className="text-ink-3 font-normal"> +{busy.length - 1} more</span>}</>
          : 'Waiting for claims from Starr core'}
      </span>
      {on && <span className="text-ink-3">{nToday} received today{last ? ` · last ${ago(last)}` : ' · none yet'}</span>}
      {busy.length > 0 && <div className="sweep relative h-[3px] w-28 rounded-full bg-ledger-soft overflow-hidden" aria-hidden />}
      <span className="ml-auto text-ink-4">{on ? 'Claims sent by Starr appear here and are assessed automatically.' : 'Turn on the eval API in Settings to accept claims from Starr.'}</span>
    </div>
  )
}
