

/* ================================== jobs ================================== */
export const STATUS_CLS: Record<string, string> = { failed: 'text-signal', running: 'text-ledger', queued: 'text-ochre', done: 'text-ink-2' }
export const KIND_LABEL: Record<string, string> = {
  process_claim: 'Claim processing', eval_case: 'Evaluation case', eval_ingest: 'Eval hook claim', policy_compile: 'Policy compile',
  core_sync: 'Send decision to Starr', core_sweep: 'Retry unsent decisions to Starr',
}
export const ST_ORDER = ['running', 'queued', 'failed', 'done'] as const
export const ST_BAR: Record<string, string> = { done: 'bg-good', running: 'bg-info', queued: 'bg-ochre', failed: 'bg-signal' }
export const ST_TONE: Record<string, any> = { failed: 'bad', running: 'info', queued: 'warn', done: 'good' }
