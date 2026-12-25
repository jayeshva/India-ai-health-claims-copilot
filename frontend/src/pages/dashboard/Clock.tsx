import { useEffect, useState, type ReactNode } from 'react'
import { Clock } from 'lucide-react'

/** Ticks every second. Kept in its own component so only the clock re-renders. */
export function useNow(step = 1000) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), step); return () => clearInterval(t) }, [step])
  return now
}


export function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

export function LiveClock({ fresh }: { fresh?: ReactNode }) {
  const now = useNow()
  const tzName = Intl.DateTimeFormat().resolvedOptions().timeZone
  const tz = tzName === 'Asia/Calcutta' || tzName === 'Asia/Kolkata' ? 'IST' : now.toLocaleTimeString('en-IN', { timeZoneName: 'short' }).split(' ').pop()
  return (
    <div className="shrink-0 self-start rounded-[8px] border hair bg-paper/90 backdrop-blur px-4 py-3 shadow-[var(--shadow-panel)] min-w-[210px]" aria-live="off">
      <div className="flex items-center gap-2 text-[11.5px] font-medium text-ink-3"><Clock size={13} />{now.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'short', year: 'numeric' })}</div>
      <div className="font-mono text-[22px] font-semibold text-ink tabular-nums leading-none mt-2">
        {now.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })}
        <span className="ml-1.5 font-sans text-[12px] font-medium text-ink-3">{tz}</span>
      </div>
      {fresh && <div className="mt-2.5 pt-2.5 border-t hair">{fresh}</div>}
    </div>
  )
}

/** "Updated 4s ago", counting up each second from the last time data arrived. */
export function Freshness({ at }: { at: number }) {
  const now = useNow()
  const s = Math.max(0, Math.round((now.getTime() - at) / 1000))
  const txt = s < 60 ? `${s}s ago` : `${Math.floor(s / 60)}m ${s % 60}s ago`
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-ink-3" title="The dashboard refreshes on its own every 10–20 seconds">
      <span className="w-2 h-2 rounded-full bg-good" />
      Live · updated <span className="num tabular-nums text-ink-2">{txt}</span>
    </span>
  )
}
