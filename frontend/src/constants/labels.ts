/** Display labels for API codes (plans, fraud flags, pipeline steps, rule kinds). */
export const PLAN_NAMES: Record<string, string> = { smart: 'Smart Health', family: 'Family Floater', senior: 'Senior Care' }

export const FLAG_LABELS: Record<string, string> = {
  duplicate_bill: 'Duplicate bill', impossible_dates: 'Impossible dates',
  total_mismatch: 'Total mismatch', name_age_mismatch: 'Name / age mismatch',
}

export const STEP_LABELS: Record<string, string> = {
  receive: 'Receive', render: 'Split pages', read: 'Read pages', reconcile: 'Reconcile', fetch_policy: 'Fetch policy',
  categorise: 'Label lines', fraud: 'Fraud checks', adjudicate: 'Adjudicate', stress_test: 'Stress test', chat: 'Officer assistant',
  agent_review: 'AI agent review', policy_index: 'Policy index', embed: 'Embeddings',
}

export const RULE_LABELS: Record<string, string> = {
  initial_wait: 'Initial waiting period', specific_wait: 'Specific waiting period', waiting_period: 'Waiting period',
  non_payables: 'Non-payable items', room_rent_cap: 'Room rent limit', proportional_deduction: 'Proportionate deduction',
  cataract_limit: 'Cataract sub-limit', sub_limit: 'Sub-limit', co_pay: 'Co-payment', sum_insured_limit: 'Sum insured',
  rounding: 'Rounding', percent_cap: 'Limit', exclude_category: 'Exclusion', benefit_limit: 'Benefit limit', officer_check: 'Officer check',
}

/** Extracted claim fields, as named on the evaluation screens. */
export const FIELD_LABELS: Record<string, string> = {
  patient_name: 'Patient name', admission_date: 'Admission date', discharge_date: 'Discharge date', diagnosis: 'Diagnosis', total_billed: 'Total billed',
}
export const FIELDS = Object.keys(FIELD_LABELS)

/** Shorter field names used in the agent-vs-pipeline comparison. */
export const FIELD_LABELS_SHORT: Record<string, string> = {
  patient_name: 'Patient', admission_date: 'Admitted', discharge_date: 'Discharged', diagnosis: 'Diagnosis', total_billed: 'Total billed',
}

export const TOOL_LABELS: Record<string, string> = {
  get_policy: 'Read the policy', search_policy: 'Searched the policy wording', get_clause: 'Opened a clause',
  prior_claims: 'Checked earlier claims', calc: 'Calculated',
}

/** AI task routing names (Settings > Models). */
export const TASK_LABELS: Record<string, string> = {
  read_page: 'Read pages (vision)', label_item: 'Label bill lines', officer_chat: 'Officer chat', agent_review: 'AI agent review',
}

export const REGION_NOTE: Record<string, string> = {
  india: 'Processing stays inside India', local: 'Runs on your own hardware', global: 'May process outside India',
}
