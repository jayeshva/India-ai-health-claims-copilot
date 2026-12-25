// ---- types (subset of the API) ------------------------------------------
export type Decision = 'approve' | 'partial' | 'reject' | 'query'

export interface ClaimSummary {
  id: string; claim_id: string; policy_number: string; claim_type: string; source: string
  status: string; stage: string | null; progress: number; recommendation: Decision | null
  payable_amount: number | null; total_billed: number | null; patient_name: string | null; plan: string | null
  flags: string[]; received_at: string; decided_at: string | null; age_hours: number; stable: boolean | null
  at_stake: number | null; error: string | null; eval_run_id: string | null
  action?: OfficerAction | null
}

/** The officer's latest action on a decided claim. */
export interface OfficerAction { kind: 'approve' | 'override' | 'query' | 'reject' | string; decision: string; payable_amount: number; actor: string; system_decision?: string | null; at?: string | null }

export interface SourceRef { page_id?: string | null; file?: string | null; page_no?: number | null; page_type?: string | null; bbox?: number[] | null; text?: string | null }
