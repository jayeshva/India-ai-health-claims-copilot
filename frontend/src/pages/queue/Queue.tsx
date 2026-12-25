import { DateRangeSelect, presetRange, rangeParams, type Range } from '../../components/LogKit'
import { ImportClaims } from '../../components/ImportClaims'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Upload, Search, X, FolderInput, Trash2, RotateCcw } from 'lucide-react'
import { api, useApi, type ClaimSummary } from '../../lib/api'
import { isAdmin, useAuth } from '../../lib/auth'
import { PLAN_NAMES, hours, ago } from '../../lib/format'
import { ActionTaken, CountBadge, DecisionMark, Empty, FlagTag, Money, Mono, PageHeader, StatusPill } from '../../components/ui'
import { SOURCES, TABS, TAB_COLOR } from '../../constants/queue'
import { SourceTag, StarrIntake } from './Intake'
import { UploadDrawer } from './UploadDrawer'
import { ConfirmDelete } from './ConfirmDelete'

export default function Queue() {
  const admin = isAdmin(useAuth().user)   // bulk import, re-run and delete are administrator actions
  const nav = useNavigate()
  const [tab, setTab] = useState('review')
  const [source, setSource] = useState('all')
  const { data: health } = useApi<{ eval_api?: boolean }>('/api/health', { poll: 15000 })
  const [q, setQ] = useState('')
  const [upload, setUpload] = useState(false)
  const [params, setParams] = useSearchParams()
  useEffect(() => { if (params.get('new')) { setUpload(true); setParams({}, { replace: true }) } }, [params, setParams])
  const [importing, setImporting] = useState(false)
  const [rerunMsg, setRerunMsg] = useState<string | null>(null)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [confirming, setConfirming] = useState(false)
  const src = '&source=upload,dataset,eval_hook'   // evaluation runs live on the Evaluations page, never in the officer queue
  const [range, setRange] = useState<Range>(() => presetRange('7d'))
  const rp = new URLSearchParams(rangeParams(range)).toString()
  const { data, reload } = useApi<{ claims: ClaimSummary[]; counts: Record<string, number> }>(`/api/claims?limit=500${src}${rp ? `&${rp}` : ''}`, { poll: 4000 })
  const all = data?.claims || []
  const claims = useMemo(() => all.filter(SOURCES.find(x => x.k === source)!.f), [all, source])
  // Starr claims that arrive while the page is open get a one-time row tint, so a new arrival is easy to spot.
  const seen = useRef<Set<string> | null>(null)
  const [fresh, setFresh] = useState<Set<string>>(new Set())
  useEffect(() => {
    if (!data) return
    if (!seen.current) { seen.current = new Set(all.map(c => c.id)); return }
    const arrived = all.filter(c => !seen.current!.has(c.id) && c.source === 'eval_hook').map(c => c.id)
    all.forEach(c => seen.current!.add(c.id))
    if (arrived.length) setFresh(f => new Set([...f, ...arrived]))
  }, [data])  // eslint-disable-line react-hooks/exhaustive-deps
  const filtered = useMemo(() => {
    const t = TABS.find(t => t.k === tab)!
    const s = q.toLowerCase()
    return claims.filter(t.f).filter(c => !s || [c.claim_id, c.patient_name, c.policy_number].some(x => x?.toLowerCase().includes(s)))
  }, [claims, tab, q])
  // Flagged first, then oldest received first. Sort on received_at (fixed) rather than age_hours, which the server
  // rounds and recomputes on every poll: claims received seconds apart would tie and swap places every few seconds.
  const rows = useMemo(() => [...filtered].sort((a, b) =>
    (b.flags.length - a.flags.length) || a.received_at.localeCompare(b.received_at) || a.claim_id.localeCompare(b.claim_id)), [filtered])
  const selected = rows.filter(c => picked.has(c.id))          // only what is visible in this view
  const allOn = rows.length > 0 && selected.length === rows.length
  const toggle = (id: string) => setPicked(p => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n })
  const toggleAll = () => setPicked(allOn ? new Set() : new Set(rows.map(c => c.id)))
  const awaiting = claims.filter(c => c.status === 'ready')
  const olderWaiting = range.preset === 'all' ? 0 : Math.max(0, (data?.counts?.ready || 0) - awaiting.length)
  const atStake = awaiting.reduce((a, c) => a + (c.payable_amount || 0), 0)
  const oldest = awaiting.reduce((m, c) => Math.max(m, c.age_hours), 0)

  async function rerun() {
    setRerunMsg(null)
    const r = await api<{ queued: string[]; skipped: { claim_id: string; reason: string }[] }>('/api/claims/rerun', { method: 'POST', json: { ids: selected.map(c => c.id) } })
    setRerunMsg(`${r.queued.length} sent for re-processing${r.skipped.length ? ` · ${r.skipped.length} skipped (${[...new Set(r.skipped.map(s => s.reason))].join('; ')})` : ''}`)
    setPicked(new Set()); reload()
    if (r.queued.length) setTab('processing')
  }

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <PageHeader
        eyebrow="Claims"
        title="Claims queue"
        sub={awaiting.length
          ? <><span className="text-ink font-medium">{awaiting.length}</span> waiting on officers · <span className="text-ink font-medium"><Money v={atStake} /></span> payable at stake · oldest waited {hours(oldest)}. Flagged claims are listed first.</>
          : 'Nothing is waiting on officers.'}
        actions={<>
          {admin && <button className="btn" onClick={() => setImporting(true)}><FolderInput size={14} />Import claims</button>}
          <button className="btn btn-primary" onClick={() => setUpload(true)}><Upload size={14} />New claim</button>
        </>}
      />

      <div className="card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b hair">
        <div className="flex gap-1 p-1 bg-paper-3 rounded-[10px] overflow-x-auto max-w-full">
          {TABS.map(t => {
            const n = claims.filter(t.f).length
            return (
              <button key={t.k} onClick={() => setTab(t.k)}
                className={`h-[30px] px-3 rounded-lg text-[13px] whitespace-nowrap transition-colors ${tab === t.k ? 'bg-paper text-ink font-medium shadow-[0_1px_2px_rgba(16,24,40,.08)]' : 'text-ink-3 hover:text-ink'}`}>
                {t.label}<CountBadge n={n} active={tab === t.k} color={TAB_COLOR[t.k]} />
              </button>
            )
          })}
        </div>
        <div className="flex flex-wrap items-center gap-3 sm:gap-4">
          {olderWaiting > 0 && (
            <button className="text-[12.5px] text-ochre hover:underline" onClick={() => setRange(presetRange('all'))}
              title="Claims awaiting a decision that were received before the selected range. Click to show all.">+{olderWaiting} older waiting</button>
          )}
          <select className="field !w-auto" value={source} onChange={e => setSource(e.target.value)} aria-label="Source">
            {SOURCES.map(x => <option key={x.k} value={x.k}>{x.label}{x.k !== 'all' ? ` (${all.filter(x.f).length})` : ''}</option>)}
          </select>
          <DateRangeSelect value={range} onChange={setRange} label="Received" />
          <div className="relative">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-4" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search claim, patient, policy" className="field pl-8 w-full sm:w-64" />
          </div>
        </div>
      </div>

      <StarrIntake claims={all} on={health?.eval_api} />
      {rerunMsg && <div className="flex items-center gap-3 px-4 py-2 text-[12.5px] bg-info-soft text-ink-2 border-b hair"><RotateCcw size={13} className="text-info" />{rerunMsg}<button className="ml-auto text-ink-4 hover:text-ink" aria-label="Dismiss" onClick={() => setRerunMsg(null)}><X size={13} /></button></div>}
      {filtered.length === 0 ? (
        tab === 'processing' && claims.length ? (
          <Empty title="Nothing is processing right now.">
            {awaiting.length > 0 && <button className="btn btn-primary mt-3" onClick={() => setTab('review')}>Review {awaiting.length} claim{awaiting.length > 1 ? 's' : ''} ready for a decision</button>}
          </Empty>
        ) : (
        <Empty title={claims.length ? 'No claims in this view.' : 'The queue is empty.'}>
          {!claims.length && <>Upload a claim, or import the 60 claims from the pack to see the workbench with real documents.</>}
        </Empty>
        )
      ) : (
        <>
        {admin && selected.length > 0 && (
          <div className="sticky top-0 z-20 flex items-center gap-4 bg-ledger-soft text-ink px-4 h-[44px] text-[13px] border-b border-ledger/20">
            <span><span className="font-medium">{selected.length}</span> claim{selected.length > 1 ? 's' : ''} selected</span>
            {selected.length < rows.length && <button className="link" onClick={toggleAll}>Select all {rows.length} in this view</button>}
            <button className="text-ink-3 hover:text-ink" onClick={() => setPicked(new Set())}>Clear</button>
            <span className="ml-auto" />
            <button className="btn" title="Read every page again with the model and re-assess" onClick={() => rerun()}><RotateCcw size={13} />Re-run {selected.length}</button>
            <button className="btn !bg-signal !border-signal !text-white hover:brightness-110" onClick={() => setConfirming(true)}>
              <Trash2 size={13} />Delete {selected.length}
            </button>
          </div>
        )}
        <div className="overflow-x-auto">
        <table className="tbl min-w-[980px]">
          <thead>
            <tr>
              {admin && <th className="w-[34px]" onClick={e => e.stopPropagation()}>
                <input type="checkbox" aria-label="Select all claims in this view" checked={allOn}
                  ref={el => { if (el) el.indeterminate = selected.length > 0 && !allOn }} onChange={toggleAll} className="accent-ledger align-middle" />
              </th>}
              <th className="w-[110px]">Claim</th><th>Source</th><th>Patient</th><th>Plan</th><th className="r">Billed</th><th className="r">Payable</th>
              <th>Recommendation</th><th>Fraud signals</th><th className="r" title={tab === 'decided' ? 'Time from receiving the claim to the officer\'s action' : 'Time since the claim was received; stops when an officer acts'}>{tab === 'decided' ? 'Time to act' : 'Waiting'}</th><th>{tab === 'decided' ? 'Action taken' : 'Status'}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(c => (
              <tr key={c.id} className={`row-link ${picked.has(c.id) ? 'bg-paper-2' : ''} ${fresh.has(c.id) ? 'row-arrive' : ''}`} onClick={() => nav(`/claims/${c.id}`)}>
                {admin && <td onClick={e => { e.stopPropagation(); toggle(c.id) }} className="cursor-default">
                  <input type="checkbox" aria-label={`Select ${c.claim_id}`} checked={picked.has(c.id)} onChange={() => toggle(c.id)}
                    onClick={e => e.stopPropagation()} className="accent-ledger align-middle" />
                </td>}
                <td><Mono className="text-ink font-medium">{c.claim_id}</Mono><div className="text-[11px] text-ink-4 font-mono">{c.policy_number}</div></td>
                <td><SourceTag source={c.source} />{fresh.has(c.id) && <span className="ml-1 text-[10.5px] font-semibold text-ledger uppercase tracking-wide">New</span>}</td>
                <td>{c.patient_name || <span className="text-ink-4">—</span>}</td>
                <td className="text-ink-2">{c.plan ? PLAN_NAMES[c.plan] : '—'}</td>
                <td className="r"><Money v={c.total_billed} className="text-ink-2" /></td>
                <td className="r"><Money v={c.payable_amount} className="font-semibold text-ink" /></td>
                <td><DecisionMark d={c.recommendation} /></td>
                <td>
                  <div className="flex flex-wrap gap-1">
                    {c.flags.map(f => <FlagTag key={f} flag={f} />)}
                    {c.stable === false && <span className="pill bg-ochre-soft text-ochre !h-5 !text-[11px]" title="A doubtful reading would change the result">
                      Needs checking{c.at_stake ? ` · ₹${Math.round(c.at_stake).toLocaleString('en-IN')}` : ''}</span>}
                    {!c.flags.length && c.stable && <span className="text-[12px] text-ink-4">Clean</span>}
                  </div>
                </td>
                <td className="r num text-ink-2" title={c.status === 'decided' ? 'Received → officer action' : 'Since the claim was received'}>{c.status === 'decided' ? hours(c.age_hours) : ago(c.received_at)}</td>
                <td>
                  {c.status === 'decided' && c.action ? <ActionTaken a={c.action} /> : <StatusPill status={c.status} stage={c.stage} />}
                  {c.status === 'processing' && <div className="h-[3px] bg-paper-3 mt-1.5 w-24 relative overflow-hidden rounded-full"><div className="h-full bg-ledger" style={{ width: `${c.progress * 100}%` }} /></div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
        </>
      )}
      </div>
      {confirming && (
        <ConfirmDelete claims={selected} onClose={() => setConfirming(false)}
          onDone={() => { setConfirming(false); setPicked(new Set()); reload() }} />
      )}
      {importing && <ImportClaims onClose={() => setImporting(false)} onChanged={reload} onStarted={note => { setImporting(false); setTab('processing'); setRerunMsg(note) }} />}
      {upload && <UploadDrawer onClose={() => setUpload(false)} onDone={id => { setUpload(false); nav(`/claims/${id}`) }} />}
    </div>
  )
}
