import { useEffect, useState } from 'react'
import PackNotice from '../../components/PackNotice'
import { Link, useNavigate } from 'react-router-dom'
import { Activity, AlertTriangle, CheckCircle2, Clock, Cpu, FlaskConical, Inbox, IndianRupee, ShieldAlert, Timer, Undo2, Upload } from 'lucide-react'
import { useApi, type ClaimSummary } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { FLAG_LABELS, PLAN_NAMES, RULE_LABELS, STEP_LABELS, ago, cost, hours, ms, pct, rupees } from '../../lib/format'
import { DecisionMark, FlagTag, Money, Mono, Section } from '../../components/ui'
import { Kpi } from '../../components/Kpi'
import { DECISION_BAR, DECISION_NAME, DECISION_ORDER } from '../../constants/dashboard'
import { Bars, Blank, Donut, Essential } from './Parts'
import { Freshness, LiveClock, greeting } from './Clock'

export default function Dashboard() {
  const { user } = useAuth()
  const nav = useNavigate()
  const { data: m } = useApi<any>('/api/metrics', { poll: 15000 })
  const { data: o } = useApi<any>('/api/observability?days=14&include_eval=false', { poll: 20000 })
  const { data: cl } = useApi<{ claims: ClaimSummary[]; counts: Record<string, number> }>('/api/claims?limit=500&source=upload,dataset,eval_hook', { poll: 10000 })
  const [freshAt, setFreshAt] = useState(() => Date.now())
  useEffect(() => { setFreshAt(Date.now()) }, [m, o, cl])

  const claims = cl?.claims || []
  const waiting = claims.filter(c => c.status === 'ready')
  const flagged = waiting.filter(c => c.flags.length)
  const atStake = waiting.reduce((a, c) => a + (c.payable_amount || 0), 0)
  const processing = claims.filter(c => ['queued', 'processing'].includes(c.status)).length
  const failed = claims.filter(c => c.status === 'failed').length
  const decided = claims.filter(c => c.status === 'decided').length
  const attention = [...waiting].sort((a, b) => (b.flags.length - a.flags.length) || ((a.stable === false ? 0 : 1) - (b.stable === false ? 0 : 1)) || (b.age_hours - a.age_hours)).slice(0, 8)
  const rec = m?.recommendations || {}
  const recTotal = DECISION_ORDER.reduce((a, k) => a + (rec[k] || 0), 0)
  const signals = Object.values(m?.flags || {}).reduce((a: number, b: any) => a + b, 0) as number
  const name = user?.name || ''
  // Always show the full 14-day window; days with no calls render as an empty slot.
  const byDay: any[] = (() => {
    const got: Record<string, any> = Object.fromEntries((o?.by_day || []).map((d: any) => [d.day, d]))
    if (!Object.keys(got).length) return []
    return Array.from({ length: 14 }, (_, i) => {
      const d = new Date(); d.setDate(d.getDate() - 13 + i)
      const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
      return got[key] || { day: key, cost_inr: 0, calls: 0, claims: 0 }
    })
  })()
  const dayMax = Math.max(...byDay.map(d => d.cost_inr), 1e-9)

  const summary = waiting.length === 0
    ? (processing ? `Nothing is waiting on you yet — ${processing} claim${processing > 1 ? 's are' : ' is'} still being read.` : 'The queue is clear. Upload a claim or run an evaluation to get started.')
    : `${waiting.length} claim${waiting.length > 1 ? 's are' : ' is'} waiting for a decision${flagged.length ? `, ${flagged.length} with fraud signals` : ''}. ₹${rupees(atStake)} payable at stake.`

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <div className="mb-5 empty:hidden"><PackNotice dismissible /></div>
      {/* ---- hero: greeting, what needs doing, actions, clock, essentials ---- */}
      <section className="card overflow-hidden mb-4">
        <div className="hero-bg px-5 lg:px-6 pt-5 pb-5">
          <div className="relative flex flex-col lg:flex-row lg:items-start justify-between gap-5">
            <div className="min-w-0">
              <div className="text-[12px] text-ink-3 mb-2"><Link to="/" className="link">Home</Link> <span className="mx-1 text-ink-4">/</span> Dashboard</div>
              <div className="text-[13px] text-ink-3">{greeting()}, {name}</div>
              <h1 className="page-title mt-0.5">Claims desk overview</h1>
              <p className="page-sub max-w-[720px]">
                {waiting.length === 0 ? summary : <>
                  <b className="font-semibold text-ink">{waiting.length} claim{waiting.length > 1 ? 's' : ''}</b> waiting for a decision
                  {flagged.length > 0 && <>, <b className="font-semibold text-signal">{flagged.length} with fraud signals</b></>}
                  . <b className="font-semibold text-ink num">₹{rupees(atStake)}</b> payable at stake.
                </>}
              </p>
              <div className="flex flex-wrap items-center gap-2 mt-4">
                <button className="btn btn-primary" onClick={() => nav('/queue?new=1')}><Upload size={15} />New claim</button>
                <Link to="/queue" className="btn"><Inbox size={15} className="text-ledger" />Open queue</Link>
                <Link to="/evals" className="btn"><FlaskConical size={15} className="text-ledger" />Evaluations</Link>
                <Link to="/logs/jobs" className="btn btn-ghost"><Activity size={15} />Job logs</Link>
              </div>
            </div>
            <LiveClock fresh={<Freshness at={freshAt} />} />
          </div>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 border-t hair divide-x divide-rule">
          <Essential icon={Inbox} n={waiting.length} label="Awaiting officer" tone="ochre" to="/queue" />
          <Essential icon={Cpu} n={processing} label="Processing" tone="info" to="/queue" />
          <Essential icon={AlertTriangle} n={failed} label="Failed" tone="signal" to="/queue" />
          <Essential icon={CheckCircle2} n={decided} label="Action taken" tone="good" to="/queue" />
        </div>
      </section>

      {/* ---- KPI row ---- */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        <Kpi icon={Inbox} label="Awaiting decision" value={waiting.length} to="/queue" tone={waiting.length ? 'warn' : undefined}
          note={atStake ? <>₹{rupees(atStake)} payable at stake</> : 'Queue is clear'} />
        <Kpi icon={ShieldAlert} label="Flagged for fraud" value={flagged.length} to="/queue" tone={flagged.length ? 'bad' : undefined}
          note={`${signals} signal${signals === 1 ? '' : 's'} raised overall`} />
        <Kpi icon={Timer} label="Processing time p50" value={ms(o?.work_ms?.p50)} to="/logs/performance" hint="Median pipeline work per claim, last 14 days"
          note={o?.work_ms?.p90 != null ? `p90 ${ms(o.work_ms.p90)} · per claim` : 'No claims processed yet'} />
        <Kpi icon={Clock} label="Turnaround" value={hours(m?.turnaround_hours?.median)} hint="Median time from upload to officer decision"
          note={`median to decision · ${m?.decided_by_officer ?? 0} decided`} />
        <Kpi icon={IndianRupee} label="AI cost per claim" value={cost(o?.totals?.cost_per_claim ?? m?.cost_inr_per_claim)} to="/logs/performance"
          note={`${cost(o?.totals?.cost_inr)} in 14 days`} />
        <Kpi icon={Undo2} label="Officer overrides" value={pct(m?.override_rate)} hint="Share of decisions where the officer changed the recommendation"
          note={`stable under stress ${pct(m?.stable_share)}`} />
      </div>

      {/* ---- attention + decision mix ---- */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 mt-4">
        <Section className="xl:col-span-2" flush title={<span className="flex items-center gap-2">Needs attention{attention.length > 0 && <span className="pill bg-ochre-soft text-ochre !h-5 !text-[11px]">{waiting.length}</span>}</span>}
          aside={<Link to="/queue" className="link text-[12.5px]">View queue</Link>}>
          {attention.length === 0 ? (
            <Blank icon={Inbox} title="Nothing waiting on officers">
              Claims land here once they are read and priced, with fraud-flagged ones first.
              <div className="flex justify-center gap-2 mt-4">
                <button className="btn btn-primary" onClick={() => nav('/queue?new=1')}><Upload size={14} />Upload a claim</button>
                <Link to="/evals" className="btn"><FlaskConical size={14} />Run an evaluation</Link>
              </div>
            </Blank>
          ) : (
            <div className="overflow-x-auto"><table className="tbl min-w-[720px]">
              <thead><tr><th>Claim</th><th>Patient</th><th className="r">Billed</th><th className="r">Payable</th><th>Recommendation</th><th>Fraud signals</th><th className="r">Waiting</th></tr></thead>
              <tbody>
                {attention.map(c => (
                  <tr key={c.id} className="row-link" onClick={() => nav(`/claims/${c.id}`)}>
                    <td><div className="flex items-center gap-2">
                      <span className={`w-1 h-7 rounded-full ${c.flags.length ? 'bg-signal' : c.stable === false ? 'bg-ochre' : 'bg-rule-strong'}`} />
                      <div><Mono className="text-ink font-medium">{c.claim_id}</Mono><div className="text-[11.5px] text-ink-4">{c.plan ? PLAN_NAMES[c.plan] : '—'}</div></div>
                    </div></td>
                    <td className="text-ink-2">{c.patient_name || '—'}</td>
                    <td className="r text-ink-3"><Money v={c.total_billed} /></td>
                    <td className="r"><Money v={c.payable_amount} className="text-ink font-semibold" /></td>
                    <td><DecisionMark d={c.recommendation} /></td>
                    <td><div className="flex flex-wrap gap-1">{c.flags.map(f => <FlagTag key={f} flag={f} />)}
                      {!c.flags.length && c.stable === false && <span className="pill bg-ochre-soft text-ochre !h-5 !text-[11px]">Needs checking</span>}
                      {!c.flags.length && c.stable !== false && <span className="text-[12px] text-ink-4">None</span>}</div></td>
                    <td className="r num text-ink-3">{ago(c.received_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
        </Section>

        <Section title="Recommendations" aside={`${recTotal} claim${recTotal === 1 ? '' : 's'}`}>
          {recTotal === 0 ? <Blank icon={Activity} title="No recommendations yet">The decision mix appears after the first claim is priced.</Blank> : (
            <>
              <div className="flex items-center gap-5">
                <div className="relative">
                  <Donut rec={rec} total={recTotal} />
                  <div className="absolute inset-0 grid place-items-center text-center">
                    <div><div className="num text-[22px] font-semibold leading-none">{recTotal}</div><div className="text-[10.5px] text-ink-3 mt-1">claims</div></div>
                  </div>
                </div>
                <div className="flex-1 min-w-0 space-y-2">
                  {DECISION_ORDER.map(k => (
                    <div key={k} className="flex items-center gap-2.5 text-[13px]">
                      <span className={`w-2.5 h-2.5 rounded-sm ${DECISION_BAR[k]}`} />
                      <span className="text-ink-2">{DECISION_NAME[k]}</span>
                      <span className="ml-auto num font-medium">{rec[k] || 0}</span>
                      <span className="w-9 text-right num text-ink-3 text-[12px]">{Math.round(((rec[k] || 0) / recTotal) * 100)}%</span>
                    </div>
                  ))}
                </div>
              </div>
              <div className="mt-5 pt-4 border-t hair grid grid-cols-2 gap-3 text-[12px]">
                <div><div className="text-ink-3">Pipeline work p50</div><div className="text-[15px] font-semibold num">{ms(o?.work_ms?.p50)}</div></div>
                <div><div className="text-ink-3">Officer minutes p50</div><div className="text-[15px] font-semibold num">{m?.officer_minutes_per_claim ? m.officer_minutes_per_claim.toFixed(1) : '—'}</div></div>
              </div>
            </>
          )}
        </Section>
      </div>

      {/* ---- breakdowns ---- */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mt-4">
        <Section title="Pipeline latency by step" aside={<Link to="/logs/performance" className="link">Details</Link>}>
          <Bars empty="No processing in the last 14 days." fmt={v => ms(v)}
            rows={(o?.steps || []).filter((s: any) => s.p50 != null).map((s: any) => ({ k: s.step, label: STEP_LABELS[s.step] || s.step, v: s.p50, title: `${s.step}: p50 ${ms(s.p50)} · p90 ${ms(s.p90)} · ${s.count} runs` }))} />
          <div className="text-[11.5px] text-ink-3 mt-3">Median time per step, last 14 days.</div>
        </Section>
        <Section title="Fraud signals" aside="claims flagged">
          <Bars empty="No signals raised." tone="bg-signal" fmt={v => String(v)}
            rows={Object.entries(m?.flags || {}).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]: any) => ({ k, label: FLAG_LABELS[k] || k, v }))} />
        </Section>
        <Section title="Deductions by rule" aside="₹ deducted">
          <Bars empty="No deductions yet." fmt={v => `₹${rupees(v)}`}
            rows={Object.entries(m?.deductions_by_rule || {}).filter(([k]) => k !== 'rounding').slice(0, 7).map(([k, v]: any) => ({ k, label: RULE_LABELS[k] || k, v }))} />
        </Section>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 mt-4">
        <Section className="lg:col-span-2" title="AI spend by day" aside={<Link to="/logs/performance" className="link">Breakdown</Link>}>
          <div className="grid grid-cols-3 gap-3 mb-5">
            <div className="rounded-xl bg-paper-2 px-3.5 py-2.5"><div className="text-[11.5px] text-ink-3">Spend, 14 days</div><div className="num text-[18px] font-semibold mt-0.5">{cost(o?.totals?.cost_inr)}</div></div>
            <div className="rounded-xl bg-paper-2 px-3.5 py-2.5"><div className="text-[11.5px] text-ink-3">Model calls</div><div className="num text-[18px] font-semibold mt-0.5">{o?.totals?.ai_calls ?? 0}</div></div>
            <div className="rounded-xl bg-paper-2 px-3.5 py-2.5"><div className="text-[11.5px] text-ink-3">Average per call</div><div className="num text-[18px] font-semibold mt-0.5">{o?.totals?.ai_calls ? cost((o.totals.cost_inr || 0) / o.totals.ai_calls) : '—'}</div></div>
          </div>
          {!byDay.length ? <Blank icon={IndianRupee} title="No model calls yet" /> : (
            <div className="relative h-[160px] flex items-end gap-2 border-b hair pb-0">
              <div className="absolute inset-x-0 top-[18px] border-t border-dashed hair pointer-events-none" />
              <span className="absolute right-0 top-0 text-[10.5px] text-ink-4 num">{cost(dayMax)}</span>
              {byDay.map((d: any) => (
                <div key={d.day} className="group flex-1 min-w-0 flex flex-col items-center h-full justify-end pt-[18px]" title={`${d.day}: ${cost(d.cost_inr)} · ${d.calls} calls · ${d.claims} claims`}>
                  <span className="text-[10.5px] text-ink-2 num opacity-0 group-hover:opacity-100 transition-opacity mb-1">{cost(d.cost_inr)}</span>
                  <div className="w-full max-w-[40px] bg-ledger/85 group-hover:bg-ledger rounded-t-[4px] transition-colors" style={{ height: d.cost_inr ? `${Math.max(2, (d.cost_inr / dayMax) * 100)}%` : '2px', opacity: d.cost_inr ? undefined : 0.25 }} />
                </div>
              ))}
            </div>
          )}
          {byDay.length > 0 && (
            <div className="flex gap-2 mt-1.5">
              {byDay.map((d: any, i: number) => <span key={d.day} className={`flex-1 min-w-0 text-center text-[10.5px] text-ink-4 ${i % 2 && i !== byDay.length - 1 ? 'invisible sm:visible' : ''}`}>{new Date(d.day + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>)}
            </div>
          )}
        </Section>
        <Section title="Sent to Starr" aside={<Link to="/ops" className="link">Outbox</Link>}>
          {Object.keys(m?.core_sync || {}).length === 0 ? <Blank icon={Activity} title="Nothing pushed yet">Decisions are sent to the Starr core system over SOAP once an officer signs off.</Blank> : (
            <div className="space-y-2">
              {Object.entries(m.core_sync).map(([k, v]: any) => (
                <div key={k} className="flex items-center gap-2 text-[13px] rounded-lg bg-paper-2 px-3 py-2">
                  <span className={`w-2 h-2 rounded-full ${k === 'confirmed' ? 'bg-good' : ['failed', 'mismatch'].includes(k) ? 'bg-signal' : 'bg-ochre pulse-soft'}`} />
                  <span className="capitalize text-ink-2">{k}</span><span className="ml-auto num font-medium">{v}</span>
                </div>
              ))}
            </div>
          )}
          <div className="mt-4 pt-3 border-t hair text-[12px] text-ink-3 space-y-1">
            {(o?.core || []).map((c: any) => <div key={c.op} className="flex justify-between"><Mono>{c.op}</Mono><span className="num">{c.calls} calls · p50 {ms(c.latency.p50)}</span></div>)}
            {!(o?.core || []).length && 'No core calls logged in 14 days.'}
          </div>
        </Section>
      </div>
    </div>
  )
}
