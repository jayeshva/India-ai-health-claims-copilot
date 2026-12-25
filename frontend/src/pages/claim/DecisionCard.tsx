import { useEffect, useState } from 'react'
import { ArrowLeft, Check, ClipboardCheck, ChevronRight, HelpCircle, X } from 'lucide-react'
import { type DraftAction } from '../../components/ClaimAssistant'
import { api } from '../../lib/api'
import { rupees, timeFmt } from '../../lib/format'
import { DecisionMark, Money } from '../../components/ui'
import { type Jump } from './types'
import { DecisionChecks } from './DecisionChecks'

/* =========================== decision =========================== */
export const REASON_CODES = [
  ['reading_error', 'Document misread'], ['policy_interpretation', 'Policy interpretation'], ['new_document', 'New document received'],
  ['medical_necessity', 'Medical necessity'], ['fraud_cleared', 'Flag reviewed and cleared'], ['other', 'Other'],
]

export type Mode = 'approve' | 'override' | 'query' | 'reject'
export const MODE_COPY: Record<Mode, { title: string; hint: string; placeholder: string }> = {
  approve: { title: 'Accept the recommendation', hint: 'Say what you checked. This message goes to Starr with the decision.',
    placeholder: 'e.g. Bills, discharge summary and policy terms checked; payable as calculated.' },
  override: { title: 'Override the recommendation', hint: 'Explain what you changed and why. This message goes to Starr with the decision.',
    placeholder: 'e.g. Pharmacy bill page 3 was misread; corrected total from the original bill.' },
  query: { title: 'Raise a query', hint: 'Say exactly what the hospital or member must send. This message goes to Starr with the query.',
    placeholder: 'e.g. Please send the corrected final bill; the printed total does not match the itemised lines.' },
  reject: { title: 'Recommend rejection', hint: 'Cite the policy clause. Rejections go to the claims review committee before the member is told.',
    placeholder: 'e.g. Excluded under clause 4.2: cosmetic procedure.' },
}

export function DecisionCard({ c, summary, reload, openSummary, jump, prefill }: { c: any; summary: any; reload: () => void; openSummary: () => void; jump: Jump;
  prefill?: { action: DraftAction; text: string; n: number } | null }) {
  const [mode, setMode] = useState<null | Mode>(null)
  const [confirming, setConfirming] = useState(false)
  const [decision, setDecision] = useState(c.recommendation)
  const [amount, setAmount] = useState(String(c.payable_amount ?? ''))
  const [code, setCode] = useState('reading_error')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const decided = c.status === 'decided'
  const last = [...(c.decisions || [])].filter((d: any) => d.actor !== 'system').sort((a: any, b: any) => b.version - a.version)[0]
  const msgOk = reason.trim().length >= 3
  const open = (m: Mode) => { setMode(m); setConfirming(false); setErr(null) }
  const close = () => { setMode(null); setConfirming(false); setErr(null) }
  // a message drafted by the assistant: open that action with the text filled in, for the officer to edit
  useEffect(() => {
    if (!prefill) return
    open(prefill.action === 'approve' && c.status === 'decided' ? 'override' : prefill.action)
    setReason(prefill.text.slice(0, 500))
  }, [prefill?.n])   // eslint-disable-line react-hooks/exhaustive-deps

  // what will actually be recorded, shown on the final review step
  const outcome = mode === 'approve' ? { d: c.recommendation, amt: c.payable_amount }
    : mode === 'override' ? { d: decision, amt: Number(amount) || 0 }
    : mode === 'reject' ? { d: 'reject', amt: 0 }
    : { d: 'query', amt: c.payable_amount }

  async function submit() {
    if (!mode) return
    setBusy(true); setErr(null)
    try {
      await api(`/api/claims/${c.id}/review`, { method: 'POST', json: { action: mode, decision, payable_amount: Number(amount), reason: reason.trim(), reason_code: mode === 'override' ? code : mode } })
      close(); setReason(''); reload()
    } catch (e: any) { setErr(e.message); setConfirming(false) } finally { setBusy(false) }
  }

  return (
    <section className="card overflow-hidden">
      <div className="px-4 py-2.5 border-b hair bg-paper-2 flex items-center gap-3 text-[13px] font-semibold text-ink-2">
        <span className="inline-flex items-center gap-1.5"><ClipboardCheck size={15} className="text-ledger" />System recommendation</span>
        {summary?.ready && <button className="ml-auto font-normal link text-[13px]" onClick={openSummary}>View full summary</button>}
      </div>
      <div className="relative p-4 lg:p-5 flex flex-col gap-4">
        <div className="min-w-0 flex-1">
          <div className="text-[18px] font-semibold leading-snug text-ink">{summary?.ready ? `${summary.headline}.` : `${c.recommendation} ₹${rupees(c.payable_amount)}`}</div>
          {summary?.next_action && <p className="mt-1 text-[13.5px] text-ink-3">{summary.next_action}</p>}
        </div>
        {!mode && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {!decided && (
              <button className="btn btn-primary" onClick={() => open('approve')}>
                <Check size={16} />Accept<span className="font-normal opacity-75">₹{rupees(c.payable_amount)}</span>
              </button>
            )}
            <button className="btn" onClick={() => open('override')}>Override</button>
            <button className="btn" onClick={() => open('query')}><HelpCircle size={15} />Raise query</button>
            <button className="btn btn-danger" onClick={() => open('reject')}><X size={15} />Reject</button>
          </div>
        )}
      </div>

      <DecisionChecks c={c} jump={jump} />

      {decided && last && (
        <div className="px-4 lg:px-5 py-2.5 border-t hair bg-good-soft flex flex-wrap items-center gap-2 text-[13px] text-ink-2">
          <Check size={15} className="text-good" />
          Decided by <span className="font-medium text-ink">{last.actor}</span>
          <DecisionMark d={last.decision} /><Money v={last.payable_amount} className="font-semibold text-ink" />
          <span className="text-ink-3">· {timeFmt(last.created_at)} · an override creates a new version</span>
          {last.reason && <div className="basis-full text-[12.5px] text-ink-3 pl-6">“{last.reason}”</div>}
        </div>
      )}

      {mode && !confirming && (
        <div className="bg-paper-2 p-4 lg:p-5 space-y-3 border-t hair">
          <div className="flex items-baseline gap-3">
            <div className="text-[15px] font-semibold">{MODE_COPY[mode].title}</div>
            <span className="text-[12px] text-ink-3">Step 1 of 2 · your message</span>
          </div>
          {mode === 'override' && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label className="flex flex-col gap-1.5"><span className="kicker">Decision</span>
                <select className="field capitalize" value={decision} onChange={e => setDecision(e.target.value)}>
                  {['approve', 'partial', 'reject', 'query'].map(d => <option key={d}>{d}</option>)}
                </select></label>
              <label className="flex flex-col gap-1.5"><span className="kicker">Payable (₹)</span>
                <input className="field num" inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value.replace(/[^\d.]/g, ''))} /></label>
              <label className="flex flex-col gap-1.5"><span className="kicker">Reason code</span>
                <select className="field" value={code} onChange={e => setCode(e.target.value)}>{REASON_CODES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            </div>
          )}
          <label className="block">
            <span className="kicker">Officer message <span className="text-signal">*</span></span>
            <textarea className="field w-full mt-1.5" rows={3} value={reason} onChange={e => setReason(e.target.value)} maxLength={500}
              placeholder={MODE_COPY[mode].placeholder} autoFocus />
            <span className="mt-1 flex justify-between text-[12px] text-ink-3"><span>{MODE_COPY[mode].hint}</span><span className="num">{reason.length}/500</span></span>
          </label>
          {err && <div className="text-signal text-[12.5px]">{err}</div>}
          <div className="flex gap-2 justify-end">
            <button className="btn" onClick={close}>Cancel</button>
            <button className="btn btn-primary" disabled={!msgOk || (mode === 'override' && amount === '')} onClick={() => setConfirming(true)}>
              Review decision<ChevronRight size={15} />
            </button>
          </div>
        </div>
      )}

      {mode && confirming && (
        <div className="bg-paper-2 p-4 lg:p-5 space-y-3 border-t hair">
          <div className="flex items-baseline gap-3">
            <div className="text-[15px] font-semibold">Confirm and submit</div>
            <span className="text-[12px] text-ink-3">Step 2 of 2 · check before it is sent</span>
          </div>
          <div className="rounded-[8px] border hair bg-paper divide-y divide-[var(--color-rule)] text-[13px]">
            <div className="px-4 py-2.5 grid grid-cols-[140px_minmax(0,1fr)] gap-3 items-center">
              <span className="text-ink-3">Decision</span>
              <span className="flex items-center gap-2"><DecisionMark d={outcome.d} />{mode !== 'query' && <Money v={outcome.amt} className="font-semibold text-ink" />}
                {mode === 'override' && <span className="text-ink-3 text-[12px]">system said {c.recommendation} ₹{rupees(c.payable_amount)}</span>}</span>
            </div>
            {mode === 'override' && (
              <div className="px-4 py-2.5 grid grid-cols-[140px_minmax(0,1fr)] gap-3"><span className="text-ink-3">Reason code</span><span>{REASON_CODES.find(([k]) => k === code)?.[1]}</span></div>
            )}
            <div className="px-4 py-2.5 grid grid-cols-[140px_minmax(0,1fr)] gap-3"><span className="text-ink-3">Officer message</span><span className="text-ink whitespace-pre-wrap break-words">{reason.trim()}</span></div>
            <div className="px-4 py-2.5 grid grid-cols-[140px_minmax(0,1fr)] gap-3"><span className="text-ink-3">Claim</span><span><span className="font-mono">{c.claim_id}</span> · {c.patient_name || '—'}</span></div>
          </div>
          <p className="text-[12.5px] text-ink-3">On submit, the decision is recorded under your name in the audit log and sent to the Starr core system with your message as the remarks.{decided && ' This creates a new version; the earlier decision stays in History.'}</p>
          {err && <div className="text-signal text-[12.5px]">{err}</div>}
          <div className="flex gap-2 justify-end">
            <button className="btn" disabled={busy} onClick={() => setConfirming(false)}><ArrowLeft size={14} />Back to edit</button>
            <button className={`btn ${mode === 'reject' ? '!bg-signal !border-signal !text-white' : 'btn-primary'}`} disabled={busy} onClick={submit}>
              {busy ? 'Submitting…' : 'Submit decision'}
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
