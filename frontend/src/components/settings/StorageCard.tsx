import { useEffect, useState } from 'react'
import { AlertTriangle, Check, Cloud, Copy, HardDrive, Loader2, Lock, RefreshCw, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'

/** One storage setting for every file the app keeps: claim files, page images, policy documents,
 *  rule versions and evaluation reports. Local disk by default; a Cloud Storage bucket when deployed. */
export default function StorageCard() {
  const { data, reload } = useApi<any>('/api/storage')
  const [backend, setBackend] = useState<'local' | 'gcs'>('local')
  const [bucket, setBucket] = useState('')
  const [folder, setFolder] = useState('')
  const [test, setTest] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [note, setNote] = useState<string | null>(null)
  useEffect(() => { if (data) { setBackend(data.deployed ? 'gcs' : data.backend); setBucket(data.bucket || ''); setFolder(data.folder || '') } }, [data])
  const dirty = data && (backend !== data.backend || bucket !== (data.bucket || '') || folder !== (data.folder || ''))
  const deployed = !!data?.deployed
  const where = backend === 'gcs' ? `gs://${bucket || '<bucket>'}/${folder ? folder + '/' : ''}` : `${data?.local_dir ?? ''}/`

  async function run(kind: 'test' | 'save' | 'sync') {
    setBusy(kind); setErr(null); setNote(null); if (kind === 'test') setTest(null)
    try {
      if (kind === 'test') setTest(await api('/api/storage/test', { method: 'POST', json: { backend, bucket, folder } }))
      else if (kind === 'save') {
        const r = await api<any>('/api/storage', { method: 'PUT', json: { backend, bucket, folder } })
        if (r.synced) setNote(`Saved. Copied ${r.synced.rules.up} rule version(s) and ${r.synced.reports.up} report file(s) to the bucket; fetched ${r.synced.rules.down + r.synced.reports.down}.`)
        else setNote('Saved. New files go to local disk.')
        reload()
      } else {
        const r = await api<any>('/api/storage/sync', { method: 'POST' })
        setNote(`Synced. Up: ${r.rules.up + r.reports.up} file(s) · down: ${r.rules.down + r.reports.down} file(s).`)
      }
    } catch (e: any) { setErr(e.message) } finally { setBusy(null) }
  }

  return (
    <div className="grid lg:grid-cols-[minmax(0,440px)_minmax(0,1fr)] gap-5 items-start">
      <div className="card overflow-hidden">
        <div className="card-head">
          <h3 className="card-title flex items-center gap-2"><HardDrive size={15} className="text-ink-3" />Storage</h3>
          {data && <span className="text-[12px] text-ink-3">now: {data.backend === 'gcs' ? `Cloud Storage · ${data.bucket}` : 'local disk'}</span>}
        </div>
        <div className="p-5 space-y-4">
          <p className="text-[12.5px] text-ink-2 leading-relaxed">One setting for every file the application stores. Local disk is the default; choose a Cloud Storage bucket when deployed so every server shares the same files.</p>
          <div className="grid grid-cols-2 gap-2">
            {([['local', 'Local disk', deployed ? 'Off on a deployed server' : 'Files on this server', HardDrive], ['gcs', 'Cloud Storage', 'Google Cloud bucket', Cloud]] as const).map(([v, t, n, Icon]) => {
              const off = v === 'local' && deployed
              return (
                <button key={v} type="button" disabled={off} aria-disabled={off}
                  title={off ? 'Local disk is turned off on a deployed server' : undefined}
                  onClick={() => { setBackend(v); setTest(null) }}
                  className={`rounded-xl border p-3 text-left transition-colors ${off ? 'hair opacity-50 cursor-not-allowed bg-paper-2'
                    : backend === v ? 'border-ledger/50 bg-ledger-soft ring-1 ring-inset ring-ledger/20' : 'hair hover:bg-paper-2'}`}>
                  <div className="flex items-center justify-between">
                    <Icon size={17} className={backend === v && !off ? 'text-ledger' : 'text-ink-3'} />
                    {off && <Lock size={13} className="text-ink-3" />}
                  </div>
                  <div className="mt-1.5 text-[13px] font-semibold">{t}</div>
                  <div className="text-[11.5px] text-ink-3">{n}</div>
                </button>
              )
            })}
          </div>
          {deployed && (
            <div className={`rounded-lg px-3 py-2.5 text-[12.5px] leading-relaxed flex gap-2 ${data?.backend === 'local' ? 'bg-ochre-soft text-ochre' : 'bg-paper-2 text-ink-2'}`}>
              {data?.backend === 'local' ? <AlertTriangle size={14} className="mt-0.5 shrink-0" /> : <Lock size={14} className="mt-0.5 shrink-0 text-ink-3" />}
              <span>{data?.backend === 'local'
                ? <><b>This deployed server is still writing to its local disk.</b> Those files are lost when the server is replaced and other servers can't see them. Choose a Cloud Storage bucket and save.</>
                : <>Local disk is turned off on a deployed server (<span className="font-mono">APP_ENV=production</span>): files there are lost when the server is replaced and are not shared between servers.</>}</span>
            </div>
          )}
          {backend === 'gcs' ? (
            <div className="space-y-3">
              <label className="block"><span className="kicker">Bucket</span>
                <input className="field w-full mt-1 font-mono" placeholder="claimproof-files-asia-south1" value={bucket} onChange={e => setBucket(e.target.value)} /></label>
              <label className="block"><span className="kicker">Folder in the bucket <span className="normal-case tracking-normal text-ink-3">(optional)</span></span>
                <input className="field w-full mt-1 font-mono" placeholder="e.g. prod" value={folder} onChange={e => setFolder(e.target.value)} /></label>
              <p className="text-[12px] text-ink-3 leading-relaxed">Uses the server's Google credentials (the Cloud Run service account, or <span className="font-mono">GOOGLE_APPLICATION_CREDENTIALS</span> locally). Keep the bucket in asia-south1 for data residency.
                {data && !data.gcs_available && <span className="block mt-1 text-ochre">The google-cloud-storage package is not installed on this server. The Docker image includes it.</span>}</p>
            </div>
          ) : null}
          <div className="rounded-lg bg-paper-2 px-3 py-2 text-[12px] text-ink-3">New files go to <span className="font-mono break-all text-ink-2">{where}</span></div>
          <p className="text-[12px] text-ink-3 leading-relaxed">Every file remembers where it was stored, so switching later never loses existing files: old ones are read from where they are, new ones go to the new place.</p>
          <div className="flex gap-2">
            <button type="button" className="btn flex-1" disabled={!!busy} onClick={() => run('test')}>{busy === 'test' && <Loader2 size={14} className="animate-spin" />}Test connection</button>
            <button type="button" className="btn btn-primary flex-1" disabled={!!busy || !dirty} onClick={() => run('save')}>{busy === 'save' && <Loader2 size={14} className="animate-spin" />}Save</button>
          </div>
          {test && (
            <div className={`text-[12.5px] rounded-lg px-3 py-2 flex items-start gap-2 ${test.ok ? 'bg-good-soft text-good' : 'bg-signal-soft text-signal'}`}>
              {test.ok ? <Check size={14} className="mt-0.5 shrink-0" /> : <X size={14} className="mt-0.5 shrink-0" />}
              <span className="break-words min-w-0">{test.ok ? `Write, read and delete worked in ${test.latency_ms} ms.` : test.error}</span>
            </div>
          )}
          {note && <div className="text-[12.5px] rounded-lg px-3 py-2 bg-good-soft text-good">{note}</div>}
          {err && <div className="text-[12.5px] rounded-lg px-3 py-2 bg-signal-soft text-signal">{err}</div>}
        </div>
      </div>

      <div className="space-y-5 min-w-0">
        <div className="card overflow-hidden">
          <div className="card-head">
            <h3 className="card-title">What this setting covers</h3>
            {data?.backend === 'gcs' && (
              <button type="button" className="btn h-8 text-[12.5px]" disabled={!!busy} onClick={() => run('sync')}>
                {busy === 'sync' ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}Sync rules and reports</button>
            )}
          </div>
          <table className="w-full text-[13px]">
            <thead><tr className="text-left text-[11.5px] text-ink-3 border-b hair">
              <th className="px-4 py-2 font-medium">Files</th><th className="px-4 py-2 font-medium">Folder</th>
              <th className="px-4 py-2 font-medium text-right">On local disk</th><th className="px-4 py-2 font-medium text-right">In the bucket</th></tr></thead>
            <tbody>
              {(data?.contents ?? []).map((r: any) => (
                <tr key={r.id} className="border-b hair last:border-0 align-top">
                  <td className="px-4 py-2.5">
                    <div className="font-medium flex items-center gap-1.5">{r.label}
                      {r.how === 'mirrored' && <span className="pill text-[10.5px] inline-flex items-center gap-1" title={r.note}><Copy size={10} />mirrored</span>}</div>
                    <div className="text-[11.5px] text-ink-3 leading-snug mt-0.5">{r.note}</div>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[12px] text-ink-2 whitespace-nowrap">{r.path}</td>
                  {r.how === 'stored' ? (<>
                    <td className="px-4 py-2.5 text-right tabular-nums">{r.local.toLocaleString('en-IN')}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{r.cloud.toLocaleString('en-IN')}</td>
                  </>) : (
                    <td colSpan={2} className="px-4 py-2.5 text-right text-ink-3 text-[12px]">{r.count} file(s){data?.backend === 'gcs' ? ', also in the bucket' : ' on disk'}</td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card overflow-hidden">
          <div className="card-head"><h3 className="card-title flex items-center gap-2"><Lock size={14} className="text-ink-3" />Not covered, on purpose</h3></div>
          <ul className="divide-y hair">
            {(data?.local_only ?? []).map((r: any) => (
              <li key={r.label} className="px-4 py-2.5 text-[13px] flex gap-4">
                <div className="min-w-0 flex-1"><div className="font-medium">{r.label}</div><div className="text-[11.5px] text-ink-3">{r.note}</div></div>
                <span className="font-mono text-[12px] text-ink-2 shrink-0">{r.path}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}
