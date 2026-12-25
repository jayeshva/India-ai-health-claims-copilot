import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, Bot, ChevronDown, ChevronRight, Link2, Loader2, ShieldAlert, ShieldCheck, User } from 'lucide-react'
import { useApi } from '../lib/api'
import { num } from '../lib/format'
import { Empty, Mono } from '../components/ui'
import { DateRange, FeedFooter, LiveToggle, MonitorHead, SearchBox, When, presetRange, rangeParams, useFeed, type Range } from '../components/LogKit'

/** Colour an action by what area of the system it belongs to. */
function actionTone(a: string) {
  if (/decid|override|approv|reject/.test(a)) return 'bg-good-soft text-good'
  if (/fraud|flag|fail|delete|withdraw|discard/.test(a)) return 'bg-signal-soft text-signal'
  if (/^ai_|model|profile/.test(a)) return 'bg-violet-soft text-violet'
  if (/policy|rule|pack|compile|publish/.test(a)) return 'bg-ochre-soft text-ochre'
  if (/core|outbox|push|sweep/.test(a)) return 'bg-info-soft text-info'
  return 'bg-paper-3 text-ink-2'
}

const short = (h: string) => `${h.slice(0, 8)}…${h.slice(-4)}`

function DetailChips({ d }: { d: any }) {
  if (!d || typeof d !== 'object') return <span className="text-ink-4">—</span>
  const entries = Object.entries(d).slice(0, 4)
  return (
    <div className="flex flex-wrap gap-1 max-w-[460px]">
      {entries.map(([k, v]) => {
        const s = typeof v === 'object' ? JSON.stringify(v) : String(v)
        return (
          <span key={k} className="inline-flex items-center max-w-[220px] h-5 px-1.5 rounded border hair bg-paper-2 text-[11px]" title={`${k}: ${s}`}>
            <span className="text-ink-4 mr-1">{k}</span><span className="text-ink-2 truncate font-mono">{s}</span>
          </span>
        )
      })}
      {Object.keys(d).length > 4 && <span className="text-[11px] text-ink-4">+{Object.keys(d).length - 4}</span>}
    </div>
  )
}

function HowItWorks() {
  return (
    <div className="grid md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] gap-6 pt-4 mt-4 border-t hair text-[12.5px] text-ink-2">
      <div className="space-y-2 leading-relaxed">
        <p><b className="text-ink">Each entry's hash is a fingerprint.</b> It is SHA-256 over the entry's content (actor, action, claim, details, time) <i>plus the previous entry's hash</i>.</p>
        <p>That links every entry to the one before it. Change one character in an old entry, or delete or reorder a row, and its fingerprint no longer matches. Every entry after it breaks too.</p>
        <p className="text-ink-3">Verification re-computes every fingerprint from the stored content and checks each link. Only appending a new entry keeps the chain valid.</p>
      </div>
      <div className="flex items-center gap-2 overflow-x-auto pb-1">
        {[['#41', 'a91f…', '7c02…'], ['#42', '7c02…', 'e5d8…'], ['#43', 'e5d8…', '03bb…']].map(([id, prev, h], i) => (
          <Fragment key={id}>
            {i > 0 && <ArrowRight size={16} className="text-ink-4 shrink-0" />}
            <div className="rounded-xl border hair bg-paper-2 px-3 py-2.5 min-w-[150px] shrink-0">
              <div className="text-[11px] text-ink-3 mb-1.5">Entry {id}</div>
              <div className="text-[11px] font-mono text-ink-3">prev <span className={i ? 'text-ledger' : ''}>{prev}</span></div>
              <div className="text-[11px] text-ink-3">+ content</div>
              <div className="text-[11px] font-mono mt-1 pt-1 border-t hair">hash <span className="text-ledger font-medium">{h}</span></div>
            </div>
          </Fragment>
        ))}
      </div>
    </div>
  )
}

export default function Audit() {
  const { data: chain, reload: reverify, loading: verifying } = useApi<any>('/api/audit/verify', { poll: 30000 })
  const [range, setRange] = useState<Range>(() => presetRange('7d'))
  const [actor, setActor] = useState('')
  const [action, setAction] = useState('')
  const [claim, setClaim] = useState('')
  const [q, setQ] = useState('')
  const [live, setLive] = useState(true)
  const [open, setOpen] = useState<number | null>(null)
  const [explain, setExplain] = useState(false)
  const feed = useFeed<any>('/api/audit', 'events', { actor, action, claim, q, ...rangeParams(range), limit: '100' }, { poll: 6000, live })
  const actors: Record<string, number> = feed.meta?.actors || {}
  const actions: Record<string, number> = feed.meta?.actions || {}
  const rows = feed.rows

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <MonitorHead title="Audit trail" sub="Every automated and human action, append-only and tamper-evident." />

      {/* ---- integrity ---- */}
      <section className={`card px-5 py-4 mb-4 ${chain && !chain.ok ? '!border-signal/40' : ''}`}>
        <div className="flex flex-wrap items-center gap-4">
          <span className={`w-10 h-10 rounded-xl grid place-items-center ${!chain ? 'bg-paper-2 text-ink-3' : chain.ok ? 'bg-good-soft text-good' : 'bg-signal-soft text-signal'}`}>
            {chain && !chain.ok ? <ShieldAlert size={19} /> : <ShieldCheck size={19} />}
          </span>
          <div className="min-w-0">
            <div className="text-[14.5px] font-semibold text-ink">
              {!chain ? 'Verifying chain…' : chain.ok ? `Chain intact: all ${num(chain.count)} entries verified` : `Chain broken at entry #${chain.broken_at}`}
            </div>
            <div className="text-[12.5px] text-ink-3 mt-0.5">
              {!chain ? '\u00a0' : chain.ok
                ? <>Every link and every entry's content re-hashed and matched{chain.ms != null && <> in {chain.ms} ms</>}. Latest hash <Mono className="text-ink-2" >{short(chain.head || '')}</Mono></>
                : chain.reason === 'content' ? 'This entry was edited after it was written: its content no longer matches its hash.' : 'An entry before this one was deleted or reordered: its link to the previous hash is broken.'}
            </div>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setExplain(!explain)}>
              How the hash works <ChevronDown size={13} className={`transition-transform ${explain ? 'rotate-180' : ''}`} />
            </button>
            <button type="button" className="btn" disabled={verifying} onClick={() => reverify()}>
              {verifying ? <Loader2 size={13} className="animate-spin" /> : <ShieldCheck size={13} />}Verify now
            </button>
          </div>
        </div>
        {explain && <HowItWorks />}
      </section>

      <div className="card">
        <div className="sticky top-[48px] z-20 bg-paper rounded-t-[inherit] border-b hair px-4 py-3 space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <DateRange value={range} onChange={setRange} />
            <SearchBox value={q} onChange={setQ} placeholder="Search action, actor or claim" className="w-[270px]" />
            <div className="ml-auto"><LiveToggle live={live} onChange={setLive} stamp={feed.stamp} /></div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select className="field !h-8 !w-auto" value={actor} onChange={e => setActor(e.target.value)}>
              <option value="">Anyone</option>
              {Object.entries(actors).sort((a, b) => b[1] - a[1]).map(([k, n]) => <option key={k} value={k}>{k} ({n})</option>)}
            </select>
            <select className="field !h-8 !w-auto max-w-[260px]" value={action} onChange={e => setAction(e.target.value)}>
              <option value="">Any action</option>
              {Object.entries(actions).sort((a, b) => b[1] - a[1]).map(([k, n]) => <option key={k} value={k}>{k.replace(/_/g, ' ')} ({n})</option>)}
            </select>
            <SearchBox value={claim} onChange={setClaim} placeholder="Claim id, e.g. CLM008" className="w-[190px]" />
            {(actor || action || claim || q) && <button type="button" className="link text-[12px]" onClick={() => { setActor(''); setAction(''); setClaim(''); setQ('') }}>Clear filters</button>}
            <span className="ml-auto text-[11.5px] text-ink-3">{feed.meta ? `${num(feed.meta.total)} entries · click a row for full detail` : ''}</span>
          </div>
        </div>

        {feed.loading ? <div className="text-ink-3 py-12 text-center text-[13px]">Loading…</div>
          : rows.length === 0 ? <Empty title="No audit entries match">Try a wider date range or clear the filters.</Empty> : (
          <div className="overflow-x-auto">
            <table className="tbl text-[12.5px] [&_td]:!py-2.5 [&_td]:align-middle">
              <thead><tr><th className="w-8" /><th>When</th><th>Actor</th><th>Action</th><th>Claim</th><th>Detail</th><th>Hash chain</th></tr></thead>
              <tbody>
                {rows.map((e: any, i: number) => {
                  const older = rows[i + 1]
                  const linked = older && older.id === e.id - 1 ? older.hash === e.prev_hash : null    // only checkable when the entry just before is loaded
                  const sys = e.actor === 'system'
                  return (
                    <Fragment key={e.id}>
                      <tr className="row-link" onClick={() => setOpen(open === e.id ? null : e.id)}>
                        <td><ChevronRight size={14} className={`text-ink-4 transition-transform ${open === e.id ? 'rotate-90' : ''}`} /></td>
                        <td><When iso={e.at} /></td>
                        <td>
                          <span className="inline-flex items-center gap-1.5">
                            <span className={`w-5 h-5 rounded-full grid place-items-center ${sys ? 'bg-paper-3 text-ink-3' : 'bg-ledger-soft text-ledger'}`}>{sys ? <Bot size={11} /> : <User size={11} />}</span>
                            <span className={sys ? 'text-ink-3' : 'font-medium text-ink'}>{e.actor.replace('officer_', 'Officer ')}</span>
                          </span>
                        </td>
                        <td><span className={`inline-flex items-center h-[22px] px-2 rounded-md text-[12px] whitespace-nowrap ${actionTone(e.action)}`}>{e.action.replace(/_/g, ' ')}</span></td>
                        <td>{e.claim_pk ? <Link to={`/claims/${e.claim_pk}`} onClick={ev => ev.stopPropagation()} className="link font-mono text-[11.5px]">{e.claim_id || e.claim_pk.slice(0, 8)}</Link> : <span className="text-ink-4">—</span>}</td>
                        <td><DetailChips d={e.detail} /></td>
                        <td>
                          <span className="inline-flex items-center gap-1.5 font-mono text-[11px]" title={`hash ${e.hash}\nprev ${e.prev_hash}`}>
                            <Link2 size={12} className={linked === true ? 'text-good' : linked === false ? 'text-signal' : 'text-ink-4'} />
                            <span className="text-ink-4">{e.prev_hash.slice(0, 6)}</span><ArrowRight size={10} className="text-ink-4" /><span className="text-ink-2">{e.hash.slice(0, 8)}</span>
                          </span>
                        </td>
                      </tr>
                      {open === e.id && (
                        <tr><td colSpan={7} className="!bg-paper-2/60">
                          <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-4 py-1">
                            <pre className="font-mono text-[11px] bg-paper border hair rounded-lg px-3 py-2 whitespace-pre-wrap max-h-[260px] overflow-auto">{e.detail ? JSON.stringify(e.detail, null, 2) : 'No detail recorded.'}</pre>
                            <dl className="grid grid-cols-[92px_minmax(0,1fr)] gap-y-1.5 text-[12px] content-start">
                              <dt className="text-ink-3">Entry</dt><dd className="num">#{e.id}</dd>
                              <dt className="text-ink-3">Recorded</dt><dd>{new Date(e.at).toLocaleString('en-IN')}</dd>
                              <dt className="text-ink-3">Hash</dt><dd className="font-mono text-[11px] break-all text-ink">{e.hash}</dd>
                              <dt className="text-ink-3">Previous</dt><dd className="font-mono text-[11px] break-all text-ink-3">{e.prev_hash}</dd>
                              <dt className="text-ink-3">Link</dt><dd>{linked === true ? <span className="text-good">Matches the previous entry's hash</span> : linked === false ? <span className="text-signal">Doesn't match entry #{e.id - 1}</span> : <span className="text-ink-3">Entry #{e.id - 1} isn't in this view (filtered or not loaded); the chain check above covers it</span>}</dd>
                            </dl>
                          </div>
                        </td></tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {!feed.loading && rows.length > 0 && <FeedFooter feed={feed} noun="entries" />}
      </div>
    </div>
  )
}
