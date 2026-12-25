import { useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, ChevronRight, FileText, Sparkles } from 'lucide-react'
import ProcessLog from '../../components/ProcessLog'
import AgentReview from '../../components/AgentReview'
import ClaimAssistant, { type DraftAction } from '../../components/ClaimAssistant'
import ClaimSummary, { useSummary } from '../../components/ClaimSummary'
import { useClaim } from '../../hooks/useClaim'
import { useStuck } from '../../hooks/useStuck'
import { FLAG_LABELS, dateFmt } from '../../lib/format'
import { DecisionMark, Money, Pill, StatusPill } from '../../components/ui'
import { type Jump, type Sel } from './types'
import { Figure } from './Parts'
import { Pipeline } from './Pipeline'
import { DocViewer } from './DocViewer'
import { DecisionCard } from './DecisionCard'
import { Ledger } from './Ledger'
import { PolicyBand } from './PolicyBand'
import { Facts } from './Facts'
import { History } from './History'

/** The claim proof. Used as its own page, or embedded in a panel (e.g. on Evaluations) via `pk` + `onClose`. */
export default function ClaimView({ pk, onClose, backLabel = 'Back' }: { pk?: string; onClose?: () => void; backLabel?: string } = {}) {
  const params0 = useParams()
  const id = pk || params0.id
  const embedded = !!pk
  const { data: c, reload, error } = useClaim(id)
  const [sel, setSel] = useState<Sel>(null)
  const [side, setSide] = useState<'doc' | 'assistant'>('doc')
  const [prefill, setPrefill] = useState<{ action: DraftAction; text: string; n: number } | null>(null)
  const [params, setParams] = useSearchParams()
  const [localTab, setLocalTab] = useState('review')
  // embedded: keep the tab locally so the host page's URL is left alone
  const tab = embedded ? localTab : (params.get('tab') || 'review')
  const setTab = (t: string) => embedded ? setLocalTab(t) : setParams(t === 'review' ? {} : { tab: t }, { replace: true })
  const { data: summary } = useSummary(id!, c?.status || '')
  const pages = useMemo(() => (c?.files || []).flatMap((f: any) => f.pages.map((p: any) => ({ ...p, file: f.filename, file_id: f.id }))), [c])
  useEffect(() => { if (!sel && pages.length) setSel({ page_id: pages[0].id }) }, [pages, sel])
  // the identity bar compacts once it pins under the 48px top nav
  const { setSentinel, stuck } = useStuck(!embedded)

  if (!c && error) return (
    <div className="p-6 lg:p-10">
      <div className="card p-8 max-w-lg">
        <div className="text-[17px] font-semibold">Claim not found</div>
        <p className="text-ink-3 mt-1">It may have been deleted. {error}</p>
        <Link to="/queue" className="btn mt-5"><ArrowLeft size={15} />Back to queue</Link>
      </div>
    </div>
  )
  if (!c) return <div className="p-10 text-ink-3">Loading…</div>

  const busy = ['queued', 'processing'].includes(c.status)
  const facts = c.facts || {}
  const policy = c.policy || {}
  const jump: Jump = (s, label) => {
    if (!s?.page_id) return
    setSel({ page_id: s.page_id, bbox: s.bbox, label })
    setSide('doc')
    // on wide screens the viewer is pinned beside the data, so only scroll when it sits below
    if (window.innerWidth < 1280) document.getElementById('doc-viewer')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  const nights = facts.admission_date && facts.discharge_date
    ? Math.round((+new Date(facts.discharge_date) - +new Date(facts.admission_date)) / 864e5) : null

  return (
    <div className="min-h-screen">
      {/* ================= header: one continuous paper block ================= */}
      {/* compact identity bar: slides in under the top nav once the full header has scrolled away */}
      {!embedded && <div aria-hidden={!stuck} className={`fixed top-[48px] inset-x-0 z-30 bg-paper/95 backdrop-blur border-b hair shadow-[0_10px_24px_-18px_rgba(40,25,15,.45)] transition-[transform,opacity] duration-200 ${stuck ? 'translate-y-0 opacity-100' : '-translate-y-2 opacity-0 pointer-events-none'}`}>
        <div className="max-w-[1560px] mx-auto px-5 lg:px-8 py-2.5">
            <div className="flex items-center gap-4 min-w-0">
              <div className="min-w-0 flex items-center gap-2.5">
                <div className="text-[18px] leading-tight font-semibold tracking-[-0.02em] truncate">{c.patient_name || policy.member_name || 'Reading documents…'}</div>
                <span className="hidden sm:inline font-mono text-[12px] text-ink-3">{c.claim_id}</span>
                <span className="hidden md:inline-flex"><StatusPill status={c.status} stage={c.stage} /></span>
                {(c.flags || []).map((f: string) => <span key={f} className="hidden lg:inline-flex"><Pill tone="bad" icon={AlertTriangle}>{FLAG_LABELS[f] || f}</Pill></span>)}
              </div>
              {!busy && c.adjudication && (
                <div className="ml-auto shrink-0 flex items-center gap-4 sm:gap-5">
                  <span className="hidden sm:inline text-[12.5px] text-ink-3">Billed <Money v={c.total_billed} className="text-ink-2 font-medium" /></span>
                  <span className="text-[12.5px] text-ink-3">Payable <Money v={c.payable_amount} className="text-[17px] text-ink font-semibold tracking-[-0.02em]" /></span>
                  <DecisionMark d={c.recommendation} />
                </div>
              )}
            </div>
        </div>
      </div>}

      <header className={`hero-bg relative z-20 border-b hair ${embedded ? '' : 'sm:rounded-t-[8px]'}`}>
        <div className="max-w-[1560px] mx-auto px-5 lg:px-8">
          <nav className="pt-5 pb-3 flex items-center gap-2 text-[13px] text-ink-3">
            {embedded
              ? <button type="button" onClick={onClose} className="inline-flex items-center gap-1.5 hover:text-ink transition-colors"><ArrowLeft size={15} />{backLabel}</button>
              : <Link to="/queue" className="inline-flex items-center gap-1.5 hover:text-ink transition-colors"><ArrowLeft size={15} />Claims queue</Link>}
            <ChevronRight size={14} className="text-ink-4" />
            <span className="font-mono text-ink-2">{c.claim_id}</span>
          </nav>
          <div className="flex flex-col xl:flex-row xl:items-center gap-5 xl:gap-10">
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <h1 className="text-[24px] leading-tight font-semibold tracking-[-0.01em] truncate">{c.patient_name || policy.member_name || 'Reading documents…'}</h1>
                <StatusPill status={c.status} stage={c.stage} />
                {(c.flags || []).map((f: string) => <Pill key={f} tone="bad" icon={AlertTriangle}>{FLAG_LABELS[f] || f}</Pill>)}
              </div>
              <div className="mt-2 text-[13px] text-ink-3">Claim <span className="font-mono text-ink-2">{c.claim_id}</span>{c.received_at && <> · received {dateFmt(c.received_at)}</>}</div>
            </div>

            {!busy && c.adjudication && (
              <div className="w-full sm:w-auto shrink-0 self-start xl:self-center flex items-stretch rounded-[8px] border hair bg-paper divide-x divide-[var(--color-rule)] shadow-[inset_0_1px_0_rgba(255,255,255,.6)]">
                <Figure label="Billed"><Money v={c.total_billed} className="text-[16px] sm:text-[18px] text-ink-2" /></Figure>
                <Figure label="Payable"><Money v={c.payable_amount} className="text-[20px] sm:text-[24px] font-semibold text-ink" /></Figure>
                <Figure label="Recommendation"><DecisionMark d={c.recommendation} size="lg" /></Figure>
              </div>
            )}
          </div>
          <div ref={setSentinel} aria-hidden className="h-0" />

          <PolicyBand c={c} nights={nights} onChanged={reload} />

          <div className="mt-5 flex items-end gap-6 overflow-x-auto">
            {[['review', busy ? 'Progress' : 'Review'], ['summary', 'Summary'], ['log', 'Processing log'], ['history', 'History']].map(([k, l]) => (
              <button key={k} type="button" onClick={() => setTab(k)}
                className={`pb-3 border-b-2 text-[14px] whitespace-nowrap transition-colors ${tab === k ? 'border-ledger text-ink font-medium' : 'border-transparent text-ink-3 hover:text-ink'}`}>
                {l}
              </button>
            ))}
          </div>
        </div>
      </header>

      {/* ================= body ================= */}
      {tab === 'log' ? (
        <ProcessLog pk={id!} live={busy} onRerun={reload} />
      ) : tab === 'history' ? (
        <div className="max-w-[1100px] mx-auto px-5 lg:px-8 py-6 lg:py-7"><History c={c} /></div>
      ) : tab === 'summary' ? (
        <ClaimSummary s={summary} onLog={() => setTab('log')} />
      ) : busy || c.status === 'failed' ? (
        <Pipeline c={c} reload={reload} pages={pages} />
      ) : (
        <div className="max-w-[1560px] mx-auto px-5 lg:px-8 py-6 lg:py-7">
          {/* work on the left, the document pinned on the right: clicking a source shows the page beside it */}
          <div className="grid grid-cols-[minmax(0,1fr)] xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] gap-6 items-start">
            <div className="space-y-6 min-w-0">
              <DecisionCard c={c} summary={summary} reload={reload} openSummary={() => setTab('summary')} jump={jump} prefill={prefill} />
              <Facts c={c} jump={jump} pages={pages} />
              <Ledger c={c} jump={jump} />
              <AgentReview c={c} reload={reload} />
            </div>
            <div className={`min-w-0 xl:sticky ${embedded ? 'xl:top-4' : 'xl:top-[120px]'} space-y-3`}>
              <div className="flex gap-1 p-1 bg-paper-3 rounded-[10px] w-fit" role="tablist">
                {([['doc', 'Documents', FileText], ['assistant', 'Ask the assistant', Sparkles]] as const).map(([k, l, Icon]) => (
                  <button key={k} type="button" role="tab" aria-selected={side === k} onClick={() => setSide(k)}
                    className={`h-[30px] px-3 rounded-lg text-[13px] inline-flex items-center gap-1.5 ${side === k ? 'bg-paper text-ink font-medium shadow-[0_1px_2px_rgba(16,24,40,.08)]' : 'text-ink-3 hover:text-ink'}`}>
                    <Icon size={14} className={side === k ? 'text-ledger' : ''} />{l}</button>
                ))}
              </div>
              {side === 'doc'
                ? <DocViewer pages={pages} sel={sel} setSel={setSel} />
                : <ClaimAssistant pk={c.id}
                    onPage={ct => { if (ct.page_id) { setSel({ page_id: ct.page_id, label: ct.ref }); setSide('doc') } }}
                    onDraft={(action, text) => { setPrefill({ action, text, n: Date.now() }); window.scrollTo({ top: 0, behavior: 'smooth' }) }} />}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
