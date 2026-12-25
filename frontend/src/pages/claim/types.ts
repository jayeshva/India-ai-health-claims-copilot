import { type SourceRef } from '../../lib/api'

export type Sel = { page_id: string; bbox?: number[] | null; label?: string } | null
export type Jump = (s?: SourceRef | null, label?: string) => void
