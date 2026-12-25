import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle, Check, ChevronDown } from 'lucide-react'
import { PLAN_NAMES, dateFmt } from '../../lib/format'
import { api } from '../../lib/api'
import { Money } from '../../components/ui'
import { usePolicyTerms } from '../../hooks/usePolicyTerms'

export function BandCell({ label, children, sub }: { label: string; children: ReactNode; sub?: ReactNode }) {
  return (
    <div className="bg-paper-2 px-4 py-3 min-w-0">
      <div className="kicker">{label}</div>
      <div className="mt-1 text-[14.5px] font-medium text-ink truncate">{children}</div>
      {sub && <div className="mt-0.5 text-[12px] text-ink-3 truncate">{sub}</div>}
    </div>
  )
}

const CLAIM_TYPES: Record<string, string> = { daycare: 'Day-care', inpatient: 'Inpatient', hospitalisation: 'Inpatient' }
const NETWORK_SOURCES: Record<string, string> = { intake: 'as sent with the claim', officer: 'set by an officer', 'hospital list': 'on the network list' }

/** Whether the hospital is in Starr's network (M7: 15% co-pay outside it). Unknown: the officer sets it, and the
 *  claim is priced again (pages already read are reused). */
function NetworkStatus({ c, onChanged }: { c: any; onChanged?: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const decided = c.status === 'decided'
  async function set(v: boolean) {
    setBusy(true); setErr(null)
    try { await api(`/api/claims/${c.id}/network`, { method: 'PUT', json: { network: v } }); setEditing(false); onChanged?.() }
    catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  if (c.network != null && !editing) {
    return (
      <span title={NETWORK_SOURCES[c.network_source] || undefined}>
        {c.network ? 'Network hospital' : 'Non-network hospital'}
        {c.network_source === 'officer' && !decided &&
          <button type="button" className="ml-1.5 text-ledger hover:text-ledger-2" onClick={() => setEditing(true)}>change</button>}
      </span>
    )
  }
  if (decided) return <span>Network status unknown</span>
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-normal">
      <span className="text-ochre font-medium">Network unknown:</span>
      <button type="button" disabled={busy} className="text-ledger hover:text-ledger-2 font-medium disabled:opacity-50" onClick={() => set(true)}>in network</button>
      <span className="text-ink-4">/</span>
      <button type="button" disabled={busy} className="text-ledger hover:text-ledger-2 font-medium disabled:opacity-50" onClick={() => set(false)}>outside</button>
      {err && <span className="text-signal">{err}</span>}
    </span>
  )
}

export function PolicyBand({ c, nights, onChanged }: { c: any; nights: number | null; onChanged?: () => void }) {
  const { p, f, pack, packs, si, t, age, terms, room } = usePolicyTerms(c)
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  // the popover is rendered at the end of <body> (a portal), so no panel lower on the page can ever cover it;
  // it is placed under its button and follows it on scroll and resize
  const btn = useRef<HTMLButtonElement>(null)
  const pop = useRef<HTMLDivElement>(null)
  const [at, setAt] = useState<{ top: number; right: number } | null>(null)
  useLayoutEffect(() => {
    if (!open) return
    const place = () => {
      const r = btn.current?.getBoundingClientRect()
      if (r) setAt({ top: r.bottom + 8, right: Math.max(8, window.innerWidth - r.right) })
    }
    place()
    window.addEventListener('scroll', place, true); window.addEventListener('resize', place)
    return () => { window.removeEventListener('scroll', place, true); window.removeEventListener('resize', place) }
  }, [open])
  useEffect(() => {
    if (!open) return
    const h = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node) && !pop.current?.contains(e.target as Node)) setOpen(false) }
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', h); document.addEventListener('keydown', k)
    return () => { document.removeEventListener('mousedown', h); document.removeEventListener('keydown', k) }
  }, [open])
  const checks = terms.filter(x => x.check)
  const plan = PLAN_NAMES[p.plan] || p.plan_name || p.plan
  return (
    <div className="mt-5">
      <div className="rounded-2xl border hair">
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-px bg-[var(--color-rule)] rounded-t-2xl overflow-hidden">
          <BandCell label="Policy" sub={<span className="font-mono">{c.policy_number}</span>}>{plan ? `${plan}` : '—'}</BandCell>
          <BandCell label="Sum insured" sub={room ? `Room up to ${room}` : undefined}>{si ? <Money v={si} /> : '—'}</BandCell>
          <BandCell label="Insured" sub={[p.gender, age != null ? `${age} yrs` : null].filter(Boolean).join(' · ') || undefined}>{p.member_name || c.patient_name || '—'}</BandCell>
          <BandCell label="Covered since" sub={t ? `${t.text} at admission` : undefined}>{p.first_policy_start_date ? dateFmt(p.first_policy_start_date) : '—'}</BandCell>
          <BandCell label="Stay" sub={<>{nights !== null ? `${nights} night${nights === 1 ? '' : 's'} · ` : ''}
            <span className={c.claim_type === 'daycare' ? 'text-ledger font-medium' : ''} title={f.claim_type_reason || undefined}>
              {CLAIM_TYPES[c.claim_type] || c.claim_type}{f.claim_type_reason ? ` (${f.claim_type_reason})` : ''}</span></>}>
            {f.admission_date ? <>{dateFmt(f.admission_date)} – {dateFmt(f.discharge_date)}</> : '—'}
          </BandCell>
          <BandCell label="Hospital" sub={c.status === 'ready' || c.status === 'decided' || c.network != null ? <NetworkStatus c={c} onChanged={onChanged} /> : undefined}>{f.hospital || '—'}</BandCell>
        </div>
        <div className="bg-paper rounded-b-2xl px-4 py-2.5 flex flex-wrap items-center gap-x-4 gap-y-2 border-t hair">
          <span className="section-label">Policy checks</span>
          {checks.length === 0 && <span className="text-[12.5px] text-ink-3">{packs ? 'No checks for this plan' : 'Loading…'}</span>}
          {checks.map((x, i) => (
            <span key={i} className={`inline-flex items-center gap-1.5 text-[12.5px] ${x.check!.ok ? 'text-ink-2' : 'text-ochre font-medium'}`}>
              {x.check!.ok
                ? <span className="w-4 h-4 rounded-full bg-good/12 text-good grid place-items-center"><Check size={11} strokeWidth={2.6} /></span>
                : <span className="w-4 h-4 rounded-full bg-ochre/12 text-ochre grid place-items-center"><AlertTriangle size={10} strokeWidth={2.4} /></span>}
              {x.check!.text}
            </span>
          ))}
          <div ref={ref} className="relative ml-auto">
            <button ref={btn} type="button" onClick={() => setOpen(o => !o)} aria-expanded={open}
              className="inline-flex items-center gap-1 text-[12.5px] font-medium text-ledger hover:text-ledger-2 transition-colors">
              All plan terms<ChevronDown size={14} className={`transition-transform ${open ? 'rotate-180' : ''}`} />
            </button>
            {open && at && createPortal(
              <div ref={pop} role="dialog" aria-label={`${plan} plan terms`} style={{ top: at.top, right: at.right }}
                className="fixed z-[60] w-[min(420px,calc(100vw-40px))] card p-0 shadow-[0_18px_50px_-12px_rgba(40,25,15,.35)]">
                <div className="px-4 py-3 border-b hair flex items-baseline justify-between gap-3">
                  <div className="text-[14px] font-semibold">{plan} plan terms</div>
                  {pack && <span className="font-mono text-[11px] text-ink-4">v{pack.version}</span>}
                </div>
                <ul className="px-4 py-1.5 divide-y divide-[var(--color-rule)] max-h-[60vh] overflow-auto">
                  {terms.map((x, i) => (
                    <li key={i} className="grid grid-cols-[104px_minmax(0,1fr)_auto] gap-3 py-2 text-[13px] items-center">
                      <span className="text-ink-3">{x.label}</span>
                      <span className="text-ink min-w-0">{x.value}</span>
                      {x.clause ? <span className="font-mono text-[11px] text-ink-4">§{x.clause}</span> : <span />}
                    </li>
                  ))}
                </ul>
              </div>, document.body
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
