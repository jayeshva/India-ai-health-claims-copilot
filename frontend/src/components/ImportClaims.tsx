import { useMemo, useState } from 'react'
import PackNotice from './PackNotice'
import { CheckCircle2, Download, FileArchive, FolderTree, Package, RotateCcw, Upload, X } from 'lucide-react'
import { api, useApi } from '../lib/api'
import { DecisionMark, Mono, StatusPill } from './ui'

type PackRow = { claim_id: string; policy_number: string; files: string[]; in_queue: null | { id: string; status: string; recommendation: string | null } }
type Result = { title: string; ok: string[]; skipped: { claim_id: string; reason: string }[] }

/** Bulk intake: upload a ZIP of claims, or pick claims from the development pack. Also re-runs pack claims. */
export function ImportClaims({ onClose, onChanged, onStarted }: { onClose: () => void; onChanged: () => void; onStarted: (note: string) => void }) {
  const [tab, setTab] = useState<'zip' | 'pack'>('pack')
  const [result, setResult] = useState<Result | null>(null)
  const { data: pack, reload } = useApi<{ available: boolean; claims: PackRow[]; structure: any }>('/api/claims/pack', { poll: 5000 })
  const done = () => { reload(); onChanged() }
  // Something started processing: hand back to the queue (it switches to In progress); otherwise keep the panel open with the reasons.
  const finish = (r: Result) => {
    done()
    if (r.ok.length) onStarted(`${r.title}${r.skipped.length ? ` · ${r.skipped.length} skipped (${[...new Set(r.skipped.map(s => s.reason))].slice(0, 2).join('; ')})` : ''}`)
    else setResult(r)
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/15" onClick={onClose}>
      <div className="w-[760px] max-w-[96vw] h-full bg-paper border-l hair flex flex-col shadow-[-12px_0_40px_-20px_rgba(0,0,0,.25)]" onClick={e => e.stopPropagation()}>
        <div className="px-6 pt-5 pb-0 border-b hair">
          <div className="flex items-start justify-between">
            <div><div className="eyebrow">Intake</div><h2 className="text-[18px] font-semibold">Import claims</h2></div>
            <button className="btn btn-ghost px-1.5" aria-label="Close" onClick={onClose}><X size={16} /></button>
          </div>
          <div className="flex gap-5 mt-3">
            {([['pack', 'Development pack', Package], ['zip', 'Upload ZIP', FileArchive]] as const).map(([k, l, I]) => (
              <button key={k} onClick={() => { setTab(k); setResult(null) }}
                className={`pb-2.5 -mb-px border-b-2 text-[13px] inline-flex items-center gap-1.5 ${tab === k ? 'border-ledger text-ink font-semibold' : 'border-transparent text-ink-3 hover:text-ink'}`}>
                <I size={14} />{l}{k === 'pack' && pack?.available && <span className="text-ink-4 font-normal">{pack.claims.length}</span>}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
          {result && <ResultBox r={result} onClose={() => setResult(null)} />}
          {tab === 'zip'
            ? <ZipTab structure={pack?.structure} onResult={finish} />
            : <PackTab pack={pack} onResult={finish} />}
        </div>
      </div>
    </div>
  )
}

function ResultBox({ r, onClose }: { r: Result; onClose: () => void }) {
  return (
    <div className={`rounded-[6px] border px-4 py-3 text-[13px] ${r.skipped.length && !r.ok.length ? 'border-signal/30 bg-signal-soft' : 'border-good/30 bg-good-soft'}`}>
      <div className="flex items-start gap-2">
        <CheckCircle2 size={16} className={`mt-0.5 shrink-0 ${r.ok.length ? 'text-good' : 'text-ink-4'}`} />
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-ink">{r.title}</div>
          {r.ok.length > 0 && <div className="text-ink-2 mt-0.5">{r.ok.join(', ')}</div>}
          {r.skipped.length > 0 && (
            <ul className="mt-2 space-y-0.5 text-[12.5px]">
              <li className="text-ink-2 font-medium">Skipped {r.skipped.length}:</li>
              {r.skipped.slice(0, 12).map((s, i) => <li key={i}><Mono>{s.claim_id}</Mono> <span className="text-ink-3">· {s.reason}</span></li>)}
              {r.skipped.length > 12 && <li className="text-ink-3">…and {r.skipped.length - 12} more</li>}
            </ul>
          )}
        </div>
        <button className="text-ink-4 hover:text-ink" aria-label="Dismiss" onClick={onClose}><X size={14} /></button>
      </div>
    </div>
  )
}

function ZipTab({ structure, onResult }: { structure: any; onResult: (r: Result) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [stage, setStage] = useState('Importing…')

  async function submit() {
    if (!file) return
    setBusy(true); setErr(null)
    try {
      // With Cloud Storage the ZIP goes straight to the bucket (hosts such as Cloud Run cap a request at 32 MiB);
      // with local disk it is sent in the request.
      type R = { created: { claim_id: string }[]; skipped: any[] }
      const how = await api<{ mode: 'direct' | 'signed'; url?: string; object?: string; content_type?: string }>('/api/claims/import-zip/upload-url', { method: 'POST' })
      let r: R
      if (how.mode === 'signed' && how.url && how.object) {
        setStage('Uploading…')
        const put = await fetch(how.url, { method: 'PUT', headers: { 'content-type': how.content_type || 'application/zip' }, body: file })
        if (!put.ok) throw new Error(`Upload to storage failed (${put.status}). Check the bucket's CORS setting.`)
        setStage('Importing…')
        r = await api<R>('/api/claims/import-zip/from-storage', { method: 'POST', json: { object: how.object } })
      } else {
        setStage('Importing…')
        const fd = new FormData(); fd.append('file', file)
        r = await api<R>('/api/claims/import-zip', { method: 'POST', body: fd })
      }
      onResult({ title: r.created.length ? `${r.created.length} claim${r.created.length > 1 ? 's' : ''} imported and queued for processing` : 'Nothing was imported', ok: r.created.map(c => c.claim_id), skipped: r.skipped })
      setFile(null)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <>
      <label className="block border border-dashed border-rule-strong rounded-[6px] p-6 text-center cursor-pointer hover:bg-paper-2"
        onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) setFile(f) }}>
        <input type="file" accept=".zip,application/zip" className="hidden" onChange={e => setFile(e.target.files?.[0] || null)} />
        <FileArchive size={22} className="mx-auto text-ink-3" />
        {file
          ? <div className="mt-2 text-[13.5px] font-medium text-ink"><Mono>{file.name}</Mono> <span className="text-ink-3 font-normal">· {(file.size / 1048576).toFixed(1)} MB</span></div>
          : <><div className="mt-2 text-[13.5px] font-medium text-ink-2">Drop a .zip with many claims, or click to choose</div>
              <div className="text-[12px] text-ink-3 mt-1">Up to 500 claims · 300 MB · claims already in the queue are skipped</div></>}
      </label>
      {err && <div className="text-signal text-[12.5px]">{err}</div>}
      <div className="flex items-center gap-2">
        <button className="btn btn-primary" disabled={!file || busy} onClick={submit}><Upload size={14} />{busy ? stage : 'Import and process'}</button>
        <a className="btn btn-ghost" href="/api/claims/pack/sample.zip"><Download size={14} />Download a sample ZIP</a>
      </div>

      <section className="card overflow-hidden">
        <div className="card-head"><h3 className="card-title flex items-center gap-2"><FolderTree size={15} className="text-ink-3" />What the ZIP must contain</h3></div>
        <div className="grid md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-[var(--color-rule)]">
          <div className="p-4">
            <div className="kicker mb-2">Folder layout</div>
            <pre className="font-mono text-[12px] leading-[1.7] text-ink-2 whitespace-pre">{`claims.zip
├── claims_index.json
└── claims/
    ├── CLM101/
    │   ├── discharge.pdf
    │   ├── bill.pdf
    │   └── IMG_0042.jpg
    └── CLM102/
        └── …`}</pre>
            <p className="text-[12px] text-ink-3 mt-2">One folder per claim, named by its claim ID. PDF, JPG, PNG, TIFF or WEBP. One wrapping folder around everything is fine.</p>
          </div>
          <div className="p-4">
            <div className="kicker mb-2">claims_index.json</div>
            <pre className="font-mono text-[11.5px] leading-[1.6] text-ink-2 bg-paper-2 border hair rounded-[4px] p-2.5 overflow-x-auto">{JSON.stringify(structure?.example || [], null, 2)}</pre>
            <dl className="mt-2.5 text-[12px] grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
              {Object.entries(structure?.fields || {}).map(([k, v]) => <div key={k} className="contents"><dt className="font-mono text-ink-2">{k}</dt><dd className="text-ink-3">{String(v)}</dd></div>)}
            </dl>
          </div>
        </div>
      </section>
    </>
  )
}

function PackTab({ pack, onResult }: { pack: { available: boolean; claims: PackRow[] } | null | undefined; onResult: (r: Result) => void }) {
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const rows = pack?.claims || []
  const notIn = useMemo(() => rows.filter(r => !r.in_queue), [rows])
  const sel = rows.filter(r => picked.has(r.claim_id))
  const toImport = sel.filter(r => !r.in_queue)
  const toRerun = sel.filter(r => r.in_queue && !['decided', 'queued', 'processing'].includes(r.in_queue.status))
  const toggle = (id: string) => setPicked(p => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n })

  async function importSel() {
    setBusy(true); setErr(null)
    try {
      const r = await api<{ created: number }>('/api/claims/import-pack', { method: 'POST', json: { claim_ids: toImport.map(r => r.claim_id) } })
      onResult({ title: `${r.created} claim${r.created === 1 ? '' : 's'} imported and queued for processing`, ok: toImport.map(r => r.claim_id), skipped: [] })
      setPicked(new Set())
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  async function rerunSel(list: PackRow[]) {
    setBusy(true); setErr(null)
    try {
      const r = await api<{ queued: string[]; skipped: any[] }>('/api/claims/rerun', { method: 'POST', json: { ids: list.map(r => r.in_queue!.id) } })
      onResult({ title: `${r.queued.length} claim${r.queued.length === 1 ? '' : 's'} sent for re-processing`, ok: r.queued, skipped: r.skipped })
      setPicked(new Set())
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  if (pack && !pack.available) return <PackNotice />
  return (
    <>
      <p className="text-[13px] text-ink-3">The sample claims shipped with the project. Tick the ones to load; claims already in the queue can be processed again.</p>
      <div className="flex flex-wrap items-center gap-2">
        <button className="btn btn-primary" disabled={busy || !toImport.length} onClick={importSel}><Upload size={14} />Import {toImport.length || ''} selected</button>
        <button className="btn" disabled={busy || !toRerun.length} onClick={() => rerunSel(toRerun)}
          title="Read the documents again and re-assess. Claims an officer already acted on are not re-run."><RotateCcw size={14} />Re-run {toRerun.length || ''} selected</button>
        <span className="ml-auto text-[12.5px] text-ink-3 flex gap-3">
          <button className="link" onClick={() => setPicked(new Set(notIn.map(r => r.claim_id)))}>Select all not imported ({notIn.length})</button>
          {picked.size > 0 && <button className="link" onClick={() => setPicked(new Set())}>Clear</button>}
        </span>
      </div>
      {err && <div className="text-signal text-[12.5px]">{err}</div>}
      <div className="card overflow-hidden">
        <table className="tbl text-[13px] [&_td]:align-middle">
          <thead><tr><th className="w-[34px]" /><th>Claim</th><th>Policy</th><th className="r">Files</th><th>In queue</th><th /></tr></thead>
          <tbody>
            {rows.map(r => {
              const q = r.in_queue
              const canRerun = q && !['decided', 'queued', 'processing'].includes(q.status)
              return (
                <tr key={r.claim_id} className="row-link" onClick={() => toggle(r.claim_id)}>
                  <td><input type="checkbox" className="accent-ledger" checked={picked.has(r.claim_id)} onChange={() => toggle(r.claim_id)} onClick={e => e.stopPropagation()} /></td>
                  <td><Mono>{r.claim_id}</Mono></td>
                  <td><Mono className="text-ink-3">{r.policy_number}</Mono></td>
                  <td className="r num text-ink-3" title={r.files.join(', ')}>{r.files.length}</td>
                  <td>{q ? <span className="inline-flex items-center gap-2"><StatusPill status={q.status} />{q.recommendation && <DecisionMark d={q.recommendation} />}</span> : <span className="text-ink-4 text-[12.5px]">Not imported</span>}</td>
                  <td className="text-right">
                    {canRerun && <button className="btn btn-ghost !h-7 !px-2 text-[12.5px]" disabled={busy} onClick={e => { e.stopPropagation(); rerunSel([r]) }}><RotateCcw size={13} />Re-run</button>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}
