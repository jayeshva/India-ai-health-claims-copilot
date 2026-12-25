import { useMemo } from 'react'
import { PageHeader } from '../components/ui'
import { useSearchParams } from 'react-router-dom'
import { BookOpenCheck, FileStack, RefreshCw, Workflow } from 'lucide-react'
import { api, useApi } from '../lib/api'
import { isAdmin, useAuth } from '../lib/auth'
import RulePacks from '../components/rules/RulePacks'
import PolicyLibrary from '../components/rules/PolicyLibrary'
import CompileRuns from '../components/rules/CompileRuns'

type Tab = 'packs' | 'library' | 'runs'

export default function Rules() {
  const [params, setParams] = useSearchParams()
  const admin = isAdmin(useAuth().user)
  const asked = (params.get('tab') as Tab) || 'packs'
  const tab: Tab = !admin && asked === 'runs' ? 'packs' : asked     // compile runs are an administrator tool
  const runId = params.get('run')
  const go = (t: Tab, extra: Record<string, string> = {}) => setParams(t === 'packs' && !Object.keys(extra).length ? {} : { tab: t, ...extra })
  const { data: docs } = useApi<any>('/api/policies/documents')
  const { data: runs } = useApi<any[]>('/api/policies/runs', { poll: 5000 })
  const names = useMemo(() => Object.fromEntries((docs?.plans || []).map((p: any) => [p.plan, p.name])), [docs])
  const active = (runs || []).filter(r => r.status === 'queued' || r.status === 'running').length
  const review = (runs || []).filter(r => r.status === 'review').length

  const TABS: { k: Tab; label: string; icon: any; badge?: number; tone?: string }[] = [
    { k: 'packs', label: 'Rule versions', icon: BookOpenCheck },
    { k: 'library', label: 'Policy library', icon: FileStack, badge: docs?.documents?.length },
    ...(admin ? [{ k: 'runs' as Tab, label: 'Compile runs', icon: Workflow, badge: active || review || undefined, tone: active ? 'bg-info text-paper' : review ? 'bg-ochre text-paper' : undefined }] : []),
  ]

  return (
    <div className="px-5 lg:px-8 py-6 lg:py-8 max-w-[1560px] mx-auto">
      <PageHeader eyebrow="Quality" title="Rules & policies" className="mb-2"
        sub="Policy wordings are uploaded as versions and compiled into rule versions through a logged pipeline. A fixed engine runs the rules; no model sets an amount. Every change is a new version with an in-force date, replayed before it goes live."
        actions={admin && <button type="button" className="btn btn-ghost text-ink-3 hover:text-ink"
          title="Re-read the rule files in backend/config/claim_packs. Only needed after editing a YAML file by hand; uploads, compiles and publishing reload automatically."
          onClick={async () => { await api('/api/rules/reload', { method: 'POST' }); location.reload() }}><RefreshCw size={14} />Re-read rule files</button>} />

      <div className="sticky top-[48px] z-20 bg-canvas -mx-5 lg:-mx-8 px-5 lg:px-8 mt-4 mb-6"><div className="border-b hair flex items-end gap-1 overflow-x-auto">
        {TABS.map(t => (
          <button key={t.k} type="button" onClick={() => go(t.k)}
            className={`relative -mb-px inline-flex items-center gap-2 px-3.5 h-11 text-[14px] whitespace-nowrap border-b-2 transition-colors ${tab === t.k ? 'border-ledger text-ink font-medium' : 'border-transparent text-ink-3 hover:text-ink'}`}>
            <t.icon size={15} className={tab === t.k ? 'text-ledger' : ''} />{t.label}
            {t.badge ? <span className={`min-w-[20px] h-5 px-1.5 rounded-full text-[11px] font-semibold grid place-items-center ${t.tone || 'bg-paper-3 text-ink-2'}`}>{t.badge}</span> : null}
          </button>
        ))}
      </div></div>

      {tab === 'packs' && <RulePacks names={names} onOpenRun={id => admin && go('runs', { run: id })} />}
      {tab === 'library' && <PolicyLibrary readOnly={!admin} onStarted={() => go('runs')} onOpenRun={id => go('runs', { run: id })} />}
      {tab === 'runs' && <CompileRuns names={names} runId={runId} setRunId={id => go('runs', id ? { run: id } : {})} />}
    </div>
  )
}
