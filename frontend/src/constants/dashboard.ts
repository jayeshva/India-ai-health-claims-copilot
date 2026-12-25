

export const DECISION_ORDER = ['approve', 'partial', 'query', 'reject'] as const
export const DECISION_BAR: Record<string, string> = { approve: 'bg-good', partial: 'bg-info', query: 'bg-ochre', reject: 'bg-signal' }
export const DECISION_STROKE: Record<string, string> = { approve: 'stroke-good', partial: 'stroke-info', query: 'stroke-ochre', reject: 'stroke-signal' }
export const DECISION_NAME: Record<string, string> = { approve: 'Approve', partial: 'Partial', query: 'Query', reject: 'Reject' }

export const ESS_TONE: Record<string, string> = { ochre: 'bg-ochre-soft text-ochre', info: 'bg-info-soft text-info', signal: 'bg-signal-soft text-signal', good: 'bg-good-soft text-good' }
