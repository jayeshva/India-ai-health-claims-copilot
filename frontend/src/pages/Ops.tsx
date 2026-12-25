import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, Clock, Cpu, Gauge, RefreshCw, ShieldCheck, Undo2, Users, Workflow } from 'lucide-react'
import { api, useApi } from '../lib/api'
import { FLAG_LABELS, RULE_LABELS, hours, ms, num, pct, rupees } from '../lib/format'
import { Empty, Mono, Pill, Section } from '../components/ui'
import { Kpi } from '../components/Kpi'
import { Chip, DateRange, FeedFooter, LiveToggle, MonitorHead, SearchBox, When, presetRange, rangeParams, useFeed, type Range } from '../components/LogKit'

const SYNC = ['pending', 'sent', 'confirmed', 'mismatch', 'failed'] as const
const SYNC_DOT: Record<string, string> = { pending: 'bg-ochre', sent: 'bg-info', confirmed: 'bg-good', mismatch: 'bg-signal', failed: 'bg-signal' }
const SYNC_TONE: Record<string, any> = { pending: 'warn', sent: 'info', confirmed: 'good', mismatch: 'bad', failed: 'bad' }
const SYNC_TEXT: Record<string, string> = {
  pending: 'Waiting to be sent', sent: 'Sent, awaiting confirmation', confirmed: 'Starr confirmed the decision',
  mismatch: 'Starr holds a different result', failed: 'Gave up after retries',
}
const DEC = ['approve', 'partial', 'query', 'reject'] as const
const DEC_BAR: Record<string, string> = { approve: 'bg-good', partial: 'bg-info', query: 'bg-ochre', reject: 'bg-signal' }

function Rows({ rows, fmt, tone = 'bg-ledger', empty }: { rows: [string, string, number][]; fmt: (v: number) => string; tone?: string; empty: string }) {
  if (!rows.length) return <div className="text-[12.5px] text-ink-3 py-6 text-center">{empty}</div>
  const max = Math.max(...rows.map(r => r[2]), 1e-9)
  return (
    <div className="space-y-3">
      {rows.map(([k, label, v]) => (
        <div key={k} title={`${label}: ${fmt(v)}`}>
          <div className="flex justify-between text-[12.5px] mb-1"><span className="text-ink-2 truncate">{label}</span><span className="num font-medium">{fmt(v)}</span></div>
          <div className="h-[6px] bg-paper-3 rounded-full overflow-hidden"><div className={`h-full rounded-full ${tone}`} style={{ width: `${Math.max(2, (v / max) * 100)}%` }} /></div>
        </div>
      ))}
    </div>
  )
}

export default function Ops() {
  const { data: m } = useApi<any>('/api/metrics', { poll: 10000 })
  const { data: core } = useApi<any>('/api/core/health', { poll: 10000 })
  const { data: o } = useApi<any>('/api/observability?days=30&include_eval=false', { poll: 20000 })
  const [sweeping, setSweeping] = useState(false)
  const [range, setRange] = useState<Range>(() => presetRange('7d'))
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const [live, setLive] = useState(true)
  const [open, setOpen] = useState<number | null>(null)
  const feed = useFeed<any>('/api/core/outbox', 'items', { status, q, ...rangeParams(range), limit: '100' }, { poll: 5000, live })
  const counts: Record<string, number> = feed.meta?.counts || {}
  const countAll = Object.values(counts).reduce((a, b) => a + b, 0)

  const sweep = async () => {
    setSweeping(true)
    try { await api('/api/core/sweep', { method: 'POST' }); setTimeout(feed.refresh, 1500) } finally { setTimeout(() => setSweeping(false), 1500) }
  }

  const rec = m?.recommendations || {}
  const recTotal = DEC.reduce((a, k) => a + (rec[k] || 0), 0)
  const overrides = Object.entries(m?.override_reasons || {}) as [string, number][]
  const sync = m?.core_sync || {}
  const syncTotal = Object.values(sync).reduce((a: number, b: any) => a + b, 0) as number

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <MonitorHead title="Operations"
        sub="Throughput, officer workload and the hand-off to the Starr core system. Every figure is counted from saved records; nothing here is estimated by a model."
        right={<button className="btn" disabled={sweeping} onClick={sweep} title="Resend any decision the Starr core system has not confirmed yet. Also runs automatically every 5 minutes."><RefreshCw size={13} className={sweeping ? 'animate-spin' : ''} />Retry unsent decisions to Starr</button>} />

      {!m ? <div className="text-ink-3 py-10">Loading…</div> : <>
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
          <Kpi icon={Workflow} label="Claims" value={num(m.claims)} to="/queue"
            note={Object.entries(m.by_status).map(([k, v]) => `${v} ${k}`).join(' · ') || 'None yet'} />
          <Kpi icon={Clock} label="Turnaround" value={hours(m.turnaround_hours?.median)} hint="Upload to officer decision, median"
            note={`median · slowest 10% ${hours(m.turnaround_hours?.p90)}`} />
          <Kpi icon={Gauge} label="Pipeline work" value={ms(o?.work_ms?.p50)} to="/logs/performance" hint="Machine time spent per claim"
            note={`median per claim · p90 ${ms(o?.work_ms?.p90)}`} />
          <Kpi icon={Users} label="Officer minutes" value={m.officer_minutes_per_claim ? m.officer_minutes_per_claim.toFixed(1) : '—'}
            hint="From an officer opening a claim to deciding it" note="opened → decided, median" />
          <Kpi icon={Undo2} label="Override rate" value={pct(m.override_rate)} tone={m.override_rate > 0.2 ? 'warn' : undefined}
            hint="Share of officer decisions that changed the recommendation" note={`${m.decided_by_officer} officer decisions`} />
          <Kpi icon={ShieldCheck} label="Stable share" value={pct(m.stable_share)} tone={m.stable_share != null ? 'good' : undefined}
            hint="Share of results that survive the stress test (re-run with perturbed reads)" note="result survives stress test" />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 xl:grid-cols-4 gap-4 mt-4">
          <Section title="Recommendations" aside={`${recTotal} claims`}>
            {recTotal === 0 ? <div className="text-[12.5px] text-ink-3 py-6 text-center">No recommendations yet.</div> : <>
              <div className="flex h-2.5 rounded-full overflow-hidden gap-[2px] bg-paper-3">
                {DEC.filter(k => rec[k]).map(k => <div key={k} className={DEC_BAR[k]} style={{ width: `${(rec[k] / recTotal) * 100}%` }} title={`${k}: ${rec[k]}`} />)}
              </div>
              <div className="mt-3 grid grid-cols-2 gap-2">
                {DEC.map(k => (
                  <div key={k} className="rounded-lg bg-paper-2 px-3 py-2">
                    <div className="flex items-center gap-1.5 text-[11.5px] text-ink-3 capitalize"><span className={`w-2 h-2 rounded-sm ${DEC_BAR[k]}`} />{k}</div>
                    <div className="num text-[17px] font-semibold mt-0.5">{rec[k] || 0}<span className="text-[11.5px] font-normal text-ink-3 ml-1.5">{Math.round(((rec[k] || 0) / recTotal) * 100)}%</span></div>
                  </div>
                ))}
              </div>
            </>}
            {overrides.length > 0 && <div className="mt-4 pt-3 border-t hair">
              <div className="section-label mb-2">Why officers overrode</div>
              <div className="flex flex-wrap gap-1.5">{overrides.map(([k, v]) => <Pill key={k}>{k.replace(/_/g, ' ')} <span className="num text-ink-3">{v}</span></Pill>)}</div>
            </div>}
          </Section>

          <Section title="Deductions by rule" aside="₹ deducted">
            <Rows empty="No deductions yet." fmt={v => `₹${rupees(v)}`}
              rows={(Object.entries(m.deductions_by_rule || {}) as [string, number][]).filter(([k]) => k !== 'rounding').map(([k, v]) => [k, RULE_LABELS[k] || k, v])} />
          </Section>

          <Section title="Fraud signals" aside="claims">
            <Rows empty="No signals raised." tone="bg-signal" fmt={v => String(v)}
              rows={(Object.entries(m.flags || {}) as [string, number][]).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, FLAG_LABELS[k] || k, v])} />
          </Section>

          <Section title="Starr core system" aside="SOAP">
            <div className="font-mono text-[11px] text-ink-3 truncate mb-2" title={core?.url}>{core?.url?.replace(/^https?:\/\//, '') || '—'}</div>
            <div className="flex items-center gap-2 mb-3">
              <span className={`w-2 h-2 rounded-full ${core?.has_session ? 'bg-good' : 'bg-ink-4'}`} />
              <span className="text-[12.5px] text-ink-2">{core?.has_session ? 'Session open' : 'No session yet (opens on first call)'}</span>
            </div>
            <div className="grid grid-cols-3 gap-2">
              {[['Calls', core?.stats?.calls], ['Logins', core?.stats?.logins], ['Retries', core?.stats?.retries], ['Busy', core?.stats?.busy], ['Expired', core?.stats?.expired], ['Pushed', syncTotal]].map(([l, v]) => (
                <div key={l as string} className="rounded-lg bg-paper-2 px-2.5 py-2">
                  <div className="text-[11px] text-ink-3">{l}</div><div className="num text-[15px] font-semibold">{v ?? 0}</div>
                </div>
              ))}
            </div>
            <div className="text-[11px] text-ink-4 mt-2.5">Counts are for this API process since it started.</div>
          </Section>
        </div>
      </>}

      {/* ---- outbox ---- */}
      <div className="card mt-4">
        <div className="sticky top-[48px] z-20 bg-paper rounded-t-[inherit] border-b hair px-4 py-3 space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="card-title mr-2 flex items-center gap-2"><Cpu size={15} className="text-ink-3" />Decisions sent to Starr</h3>
            <DateRange value={range} onChange={setRange} />
            <SearchBox value={q} onChange={setQ} placeholder="Claim, request id or Starr ref" className="w-[240px]" />
            <div className="ml-auto"><LiveToggle live={live} onChange={setLive} stamp={feed.stamp} /></div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <Chip on={!status} onClick={() => setStatus('')} label="All" n={countAll} />
            {SYNC.map(s => <Chip key={s} on={status === s} onClick={() => setStatus(status === s ? '' : s)} label={s[0].toUpperCase() + s.slice(1)} n={counts[s] || 0} dot={SYNC_DOT[s]} />)}
            <span className="ml-auto text-[11.5px] text-ink-3">Each officer decision is queued here, sent to Starr over SOAP with a request id that prevents duplicates, then checked against Starr's record.</span>
          </div>
        </div>
        {feed.loading ? <div className="text-ink-3 py-12 text-center text-[13px]">Loading…</div>
          : feed.rows.length === 0 ? <Empty title="Nothing in the outbox for this range">Officer decisions appear here once they are sent to Starr.</Empty> : (
          <div className="overflow-x-auto">
            <table className="tbl text-[12.5px] [&_td]:!py-2.5 [&_td]:align-middle">
              <thead><tr><th className="w-8" /><th>Claim</th><th>Decision</th><th>Status</th><th className="r">Attempts</th><th>Starr ref</th><th>Request id</th><th>Queued</th><th>Updated</th></tr></thead>
              <tbody>
                {feed.rows.map((x: any) => (
                  <Fragment key={x.id}>
                    <tr className="row-link" onClick={() => setOpen(open === x.id ? null : x.id)}>
                      <td><ChevronRight size={14} className={`text-ink-4 transition-transform ${open === x.id ? 'rotate-90' : ''}`} /></td>
                      <td><Link to={`/claims/${x.claim_pk}`} onClick={e => e.stopPropagation()} className="font-mono link">{x.claim_id}</Link> <span className="text-ink-4 num">v{x.version}</span></td>
                      <td><span className="capitalize">{x.payload?.decision}</span> · <span className="money">₹{rupees(x.payload?.payable)}</span></td>
                      <td><Pill tone={SYNC_TONE[x.status] || 'neutral'}><span className={`w-1.5 h-1.5 rounded-full ${SYNC_DOT[x.status]}`} />{x.status}</Pill>
                        {x.last_error && <div className="text-[11px] text-signal truncate max-w-[220px] mt-0.5" title={x.last_error}>{x.last_error}</div>}</td>
                      <td className={`r num ${x.attempts > 1 ? 'text-ochre' : 'text-ink-3'}`}>{x.attempts}</td>
                      <td><Mono className="text-[11.5px]">{x.reference_number || '—'}</Mono></td>
                      <td><Mono className="text-[11px] text-ink-3">{x.request_id}</Mono></td>
                      <td>{x.created_at ? <When iso={x.created_at} /> : '—'}</td>
                      <td><When iso={x.updated_at} /></td>
                    </tr>
                    {open === x.id && (
                      <tr><td colSpan={9} className="!bg-paper-2/60">
                        <div className="grid md:grid-cols-[260px_minmax(0,1fr)] gap-4 py-1">
                          <dl className="grid grid-cols-[96px_1fr] gap-y-1 text-[12px]">
                            <dt className="text-ink-3">Meaning</dt><dd>{SYNC_TEXT[x.status] || x.status}</dd>
                            <dt className="text-ink-3">Starr status</dt><dd>{x.core_status || '—'}</dd>
                            <dt className="text-ink-3">Request id</dt><dd className="font-mono text-[11px] break-all">{x.request_id}</dd>
                          </dl>
                          <pre className="font-mono text-[11px] bg-paper border hair rounded-lg px-3 py-2 whitespace-pre-wrap max-h-[220px] overflow-auto">{JSON.stringify(x.payload, null, 2)}</pre>
                        </div>
                        {x.last_error && <pre className="mt-2 font-mono text-[11px] text-signal whitespace-pre-wrap">{x.last_error}</pre>}
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {!feed.loading && feed.rows.length > 0 && <FeedFooter feed={feed} noun="outbox items" />}
      </div>
    </div>
  )
}
