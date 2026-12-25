import { useEffect, useRef, useState } from 'react'
import { ExternalLink, FileText, ZoomIn, ZoomOut } from 'lucide-react'
import { Pill } from '../../components/ui'
import { type Sel } from './types'

/* =========================== document viewer =========================== */
export function DocViewer({ pages, sel, setSel }: { pages: any[]; sel: Sel; setSel: (s: Sel) => void }) {
  const [zoom, setZoom] = useState(1)
  const box = useRef<HTMLDivElement>(null)
  const page = pages.find(p => p.id === sel?.page_id) || pages[0]
  useEffect(() => {
    if (sel?.bbox && box.current) {
      const el = box.current.querySelector('[data-hl]') as HTMLElement | null
      el?.scrollIntoView({ block: 'center', behavior: 'smooth' })
    }
  }, [sel])
  if (!page) return <div className="card p-10 text-ink-3 text-center">No pages.</div>
  return (
    <section id="doc-viewer" className="card overflow-hidden flex flex-col h-[min(80vh,780px)] xl:h-[calc(100vh-136px)] scroll-mt-[124px]">
      <div className="h-[56px] px-5 flex items-center gap-3 border-b hair shrink-0">
        <FileText size={16} className="text-ink-3 shrink-0" />
        <span className="card-title shrink-0 hidden sm:inline">Documents</span><span className="font-mono text-[12px] text-ink-3 truncate">{page.file}{pages.filter(p => p.file === page.file).length > 1 ? ` · p${page.page_no}` : ''}</span>
        <Pill tone="neutral" className="capitalize">{page.page_type}</Pill>
        {sel?.label && sel.page_id === page.id && <span className="text-[12.5px] text-ledger truncate hidden md:inline">Showing: {sel.label}</span>}
        <span className="ml-auto flex items-center gap-0.5 shrink-0">
          <button className="btn btn-ghost !h-8 !px-2" aria-label="Zoom out" onClick={() => setZoom(Math.max(0.6, zoom - 0.2))}><ZoomOut size={15} /></button>
          <span className="num text-[12px] text-ink-3 w-10 text-center">{Math.round(zoom * 100)}%</span>
          <button className="btn btn-ghost !h-8 !px-2" aria-label="Zoom in" onClick={() => setZoom(Math.min(2.4, zoom + 0.2))}><ZoomIn size={15} /></button>
          <a className="btn btn-ghost !h-8 !px-2" href={`/api/claims/files/${page.file_id}/original`} target="_blank" rel="noreferrer" title="Open original"><ExternalLink size={15} /></a>
        </span>
      </div>
      <div className="flex-1 flex min-h-0">
        <div className="w-[72px] sm:w-[88px] shrink-0 overflow-y-auto border-r hair bg-paper-2/60 py-3 flex flex-col gap-3 items-center">
          {pages.map((p, i) => (
            <button key={p.id} onClick={() => setSel({ page_id: p.id })} className="w-[56px] sm:w-[64px] text-center group">
              <div className={`aspect-[3/4] rounded-md overflow-hidden border bg-white transition ${p.id === page.id ? 'border-ledger ring-2 ring-ledger/25' : 'border-rule group-hover:border-ink-4'}`}>
                <img src={`/api/claims/pages/${p.id}/image`} className="w-full h-full object-cover object-top" loading="lazy" />
              </div>
              <div className={`text-[11px] mt-1 truncate capitalize ${p.id === page.id ? 'text-ink font-medium' : 'text-ink-3'}`}>{i + 1}. {p.page_type}</div>
            </button>
          ))}
        </div>
        <div ref={box} className="flex-1 overflow-auto p-6 bg-paper-2 bg-[radial-gradient(var(--color-rule-strong)_1px,transparent_1px)] [background-size:18px_18px]">
          <div className="relative mx-auto bg-white rounded-md overflow-hidden shadow-[0_1px_2px_rgba(15,23,42,.06),0_12px_32px_-12px_rgba(15,23,42,.25)]"
            style={{ width: `${zoom * 100}%`, maxWidth: zoom <= 1 ? 820 : undefined }}>
            <img src={`/api/claims/pages/${page.id}/image`} className="w-full block" />
            {sel && sel.bbox && sel.page_id === page.id && (
              <div data-hl className="absolute rounded-sm border-2 border-ledger bg-highlight/40 mix-blend-multiply transition-all"
                style={{ left: `${sel.bbox[0] * 100 - 0.6}%`, top: `${sel.bbox[1] * 100 - 0.4}%`, width: `${(sel.bbox[2] - sel.bbox[0]) * 100 + 1.2}%`, height: `${(sel.bbox[3] - sel.bbox[1]) * 100 + 0.8}%` }} />
            )}
          </div>
          {sel && sel.page_id === page.id && sel.label && !sel.bbox && <div className="text-center text-[12.5px] text-ink-3 mt-3">The reader gave no position for “{sel.label}”, so the whole page is shown.</div>}
        </div>
      </div>
    </section>
  )
}
