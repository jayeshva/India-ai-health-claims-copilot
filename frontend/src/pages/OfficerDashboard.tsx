import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight, BookOpenCheck, CheckCircle2, Clock, Hourglass, Inbox, ListChecks, ShieldAlert, Users } from 'lucide-react'
import { useApi } from '../lib/api'
import { useAuth } from '../lib/auth'
import { FLAG_LABELS, ago, dateFmt, hours, timeFmt } from '../lib/format'
import { Kpi } from '../components/Kpi'
import { DecisionMark, Empty, Money } from '../components/ui'
import { Freshness, LiveClock } from './dashboard/Clock'

const KIND_TEXT: Record<string, string> = { approve: 'Approved', override: 'Overridden', query: 'Query raised', reject: 'Rejected' }
const KIND_TONE: Record<string, string> = { approve: 'bg-good-soft text-good', override: 'bg-ochre-soft text-ochre', query: 'bg-info-soft text-info', reject: 'bg-signal-soft text-signal' }
const REC_ORDER = ['approve', 'partial', 'query', 'reject']
const REC_BAR: Record<string, string> = { approve: 'bg-good', partial: 'bg-info', query: 'bg-ochre', reject: 'bg-signal' }

function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

function ClaimRow({ c }: { c: any }) {
  const nav = useNavigate()
  return (
    <tr className="cursor-pointer group" onClick={() => nav(`/claims/${c.id}`)}>
      <td className="group-hover:!bg-paper-2">
        <div className="font-mono text-[12.5px] text-ledger">{c.claim_id}</div>
        <div className="text-[12.5px] text-ink-2 truncate max-w-[200px]">{c.patient || 'Reading…'}</div>
      </td>
      <td className="group-hover:!bg-paper-2"><DecisionMark d={c.recommendation} /></td>
      <td className="group-hover:!bg-paper-2 r"><Money v={c.payable_amount} className="font-medium" /></td>
      <td className="group-hover:!bg-paper-2">
        <div className="flex flex-wrap gap-1">
          {c.flags.map((f: string) => <span key={f} className="pill bg-signal-soft text-signal">{FLAG_LABELS[f] || f}</span>)}
          {c.needs_checking && <span className="pill bg-ochre-soft text-ochre">Needs checking</span>}
          {!c.flags.length && !c.needs_checking && <span className="text-ink-4">—</span>}
        </div>
      </td>
      <td className={`group-hover:!bg-paper-2 r num ${c.age_hours > 24 ? 'text-ochre font-medium' : 'text-ink-2'}`} title={`Received ${dateFmt(c.received_at)}`}>{hours(c.age_hours)}</td>
      <td className="group-hover:!bg-paper-2 r w-8"><ArrowRight size={14} className="text-ink-4 group-hover:text-ledger" /></td>
    </tr>
  )
}

export default function OfficerDashboard() {
  const { user } = useAuth()
  const { data: d } = useApi<any>('/api/dashboard/officer', { poll: 20000 })
  const q = d?.queue, mine = d?.mine
  const [freshAt, setFreshAt] = useState(Date.now())
  useEffect(() => { if (d) setFreshAt(Date.now()) }, [d])
  const recTotal = q ? REC_ORDER.reduce((a, k) => a + (q.by_recommendation[k] || 0), 0) : 0

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      {/* hero: same layout as the admin dashboard (text and actions left, clock pinned top-right) */}
      <section className="card overflow-hidden mb-4">
        <div className="hero-bg px-5 lg:px-6 py-5">
          <div className="relative flex flex-col lg:flex-row lg:items-start justify-between gap-5">
            <div className="min-w-0">
              <div className="text-[12px] text-ink-3 mb-2"><Link to="/" className="link">Home</Link> <span className="mx-1 text-ink-4">/</span> Dashboard</div>
              <div className="text-[13px] text-ink-3">{greeting()}, {user?.name}</div>
              <h1 className="page-title mt-0.5">Your claims desk</h1>
              <p className="page-sub max-w-[720px]">
                {!q ? 'Loading your queue…' : q.ready ? <>
                  <b className="font-semibold text-ink">{q.ready} claim{q.ready === 1 ? '' : 's'}</b> ready for your decision
                  {q.flagged ? <>, <b className="font-semibold text-signal">{q.flagged} with fraud signals</b></> : null}
                  {q.over_24h ? <>, <b className="font-semibold text-ochre">{q.over_24h} waiting over a day</b></> : null}.
                </> : 'Nothing is waiting for a decision right now. New claims appear once their documents are read and checked.'}
              </p>
              <div className="flex flex-wrap items-center gap-2 mt-4">
                <Link to="/queue" className="btn btn-primary"><Inbox size={15} />Open the claims queue</Link>
                {d?.next_up?.[0] && <Link to={`/claims/${d.next_up[0].id}`} className="btn"><ArrowRight size={15} className="text-ledger" />Review oldest claim</Link>}
                <Link to="/rules" className="btn btn-ghost"><BookOpenCheck size={15} />Rules</Link>
              </div>
            </div>
            <LiveClock fresh={<Freshness at={freshAt} />} />
          </div>
        </div>
      </section>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <Kpi icon={Inbox} label="Ready for decision" value={q?.ready ?? '—'} note={q ? `${q.processing} still being read` : ' '} to="/queue" tone={q?.ready ? 'info' : undefined} />
        <Kpi icon={ShieldAlert} label="With fraud signals" value={q?.flagged ?? '—'} note={q ? `${q.needs_checking} need a reading checked` : ' '} tone={q?.flagged ? 'bad' : undefined} to="/queue" />
        <Kpi icon={Hourglass} label="Oldest waiting" value={q ? hours(q.oldest_hours) : '—'} note={q ? `${q.over_24h} over 24 hours` : ' '} tone={q?.over_24h ? 'warn' : undefined} />
        <Kpi icon={CheckCircle2} label="Your decisions today" value={mine?.today ?? '—'} note={d ? `${mine.week} this week · team today ${d.team_today}` : ' '} tone="good" />
      </div>

      <div className="mt-6 grid xl:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)] gap-6 items-start">
        <div className="space-y-6 min-w-0">
          <section className="card overflow-hidden">
            <div className="card-head">
              <h3 className="card-title flex items-center gap-2"><ListChecks size={15} className="text-ink-3" />Next up</h3>
              <span className="text-[12px] text-ink-3">oldest first · flagged claims are marked, not moved ahead</span>
            </div>
            {!d ? <div className="p-6 text-ink-3 text-[13px]">Loading…</div> : d.next_up.length === 0 ? (
              <Empty title="All caught up">New claims appear here once their documents are read and checked.</Empty>
            ) : (
              <div className="overflow-x-auto">
                <table className="tbl [&_td]:align-middle">
                  <thead><tr><th>Claim</th><th>Recommendation</th><th className="r">Payable</th><th>Fraud signals</th><th className="r">Waiting</th><th /></tr></thead>
                  <tbody>{d.next_up.map((c: any) => <ClaimRow key={c.id} c={c} />)}</tbody>
                </table>
              </div>
            )}
            {d && q.ready > d.next_up.length && (
              <Link to="/queue" className="block border-t hair px-4 py-2.5 text-[13px] text-ledger hover:bg-paper-2">See all {q.ready} claims ready for decision →</Link>
            )}
          </section>

          {d && d.flagged.length > 0 && (
            <section className="card overflow-hidden">
              <div className="card-head">
                <h3 className="card-title flex items-center gap-2"><AlertTriangle size={15} className="text-signal" />Fraud signals to review</h3>
                <span className="text-[12px] text-ink-3">{q.flagged} waiting</span>
              </div>
              <div className="overflow-x-auto">
                <table className="tbl [&_td]:align-middle">
                  <thead><tr><th>Claim</th><th>Recommendation</th><th className="r">Payable</th><th>Fraud signals</th><th className="r">Waiting</th><th /></tr></thead>
                  <tbody>{d.flagged.map((c: any) => <ClaimRow key={c.id} c={c} />)}</tbody>
                </table>
              </div>
            </section>
          )}
        </div>

        <div className="space-y-6 min-w-0">
          <section className="card overflow-hidden">
            <div className="card-head"><h3 className="card-title">Waiting, by recommendation</h3><span className="text-[12px] text-ink-3">{recTotal} claims</span></div>
            <div className="p-4 space-y-3">
              {recTotal > 0 && (
                <div className="flex h-2.5 rounded-full overflow-hidden gap-[2px] bg-paper-3">
                  {REC_ORDER.filter(k => q.by_recommendation[k]).map(k => <div key={k} className={REC_BAR[k]} style={{ width: `${(q.by_recommendation[k] / recTotal) * 100}%` }} />)}
                </div>
              )}
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[13px]">
                {REC_ORDER.map(k => (
                  <div key={k} className="flex items-center justify-between gap-2">
                    <dt><DecisionMark d={k} /></dt><dd className="num font-medium">{q?.by_recommendation[k] || 0}</dd>
                  </div>
                ))}
              </dl>
              {q && <div className="pt-2 border-t hair text-[12.5px] text-ink-3 flex justify-between"><span>Billed, waiting</span><Money v={q.billed_waiting} className="text-ink-2 font-medium" /></div>}
            </div>
          </section>

          <section className="card overflow-hidden">
            <div className="card-head"><h3 className="card-title flex items-center gap-2"><Users size={15} className="text-ink-3" />Your week</h3><span className="text-[12px] text-ink-3">last 7 days</span></div>
            <div className="p-4">
              <div className="grid grid-cols-4 gap-2 text-center">
                {(['approve', 'override', 'query', 'reject'] as const).map(k => (
                  <div key={k} className="rounded-[6px] bg-paper-2 py-2.5">
                    <div className="num text-[18px] font-semibold">{mine?.by_kind[k] || 0}</div>
                    <div className="text-[11.5px] text-ink-3">{KIND_TEXT[k]}</div>
                  </div>
                ))}
              </div>
              <div className="mt-3 text-[12.5px] text-ink-3 flex items-center gap-1.5"><Clock size={13} />Median time from receipt to your decision: <span className="text-ink-2 font-medium">{mine?.median_hours_to_act != null ? hours(mine.median_hours_to_act) : '—'}</span></div>
            </div>
          </section>

          <section className="card overflow-hidden">
            <div className="card-head"><h3 className="card-title">Your recent decisions</h3></div>
            {!d ? <div className="p-6 text-ink-3 text-[13px]">Loading…</div> : d.recent.length === 0 ? (
              <div className="p-5 text-[13px] text-ink-3">Your decisions from the last 7 days appear here.</div>
            ) : (
              <ul>
                {d.recent.map((r: any, i: number) => (
                  <li key={i} className="border-b hair last:border-0">
                    <Link to={`/claims/${r.claim_pk}`} className="block px-4 py-2.5 hover:bg-paper-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[12.5px] text-ledger">{r.claim_id}</span>
                        <span className="text-[12.5px] text-ink-2 truncate">{r.patient}</span>
                        <span className={`ml-auto pill ${KIND_TONE[r.kind] || 'bg-paper-3 text-ink-2'}`}>{KIND_TEXT[r.kind] || r.kind}</span>
                      </div>
                      {r.reason && <div className="text-[12px] text-ink-3 mt-1 truncate">“{r.reason}”</div>}
                      <div className="text-[11.5px] text-ink-4 mt-0.5" title={timeFmt(r.at)}>{ago(r.at)}</div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
