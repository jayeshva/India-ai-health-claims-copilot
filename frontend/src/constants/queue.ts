import { type ClaimSummary } from '../lib/api'
import { type BadgeColor } from '../components/ui'

export const TABS = [
  { k: 'review', label: 'Needs decision', f: (c: ClaimSummary) => c.status === 'ready' },
  { k: 'flagged', label: 'Flagged', f: (c: ClaimSummary) => c.flags.length > 0 && c.status !== 'decided' },
  { k: 'processing', label: 'In progress', f: (c: ClaimSummary) => ['queued', 'processing'].includes(c.status) },
  { k: 'decided', label: 'Action taken', f: (c: ClaimSummary) => c.status === 'decided' },
  { k: 'failed', label: 'Failed', f: (c: ClaimSummary) => c.status === 'failed' },
  { k: 'all', label: 'All', f: () => true },
]

// Where a claim came from. eval_hook is Starr core pushing claims to the public intake hook; the rest are entered here.
export const SOURCES = [
  { k: 'all', label: 'All sources', f: () => true },
  { k: 'starr', label: 'Starr core', f: (c: ClaimSummary) => c.source === 'eval_hook' },
  { k: 'manual', label: 'Manual', f: (c: ClaimSummary) => c.source !== 'eval_hook' },
]

export const TAB_COLOR: Record<string, BadgeColor> = { review: 'teal', flagged: 'amber', processing: 'blue', decided: 'green', failed: 'red', all: 'grey' }
