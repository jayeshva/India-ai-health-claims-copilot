import { type ReactNode } from 'react'

export function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex-1 sm:flex-none px-3.5 sm:px-5 py-3 flex flex-col justify-center min-w-0 sm:min-w-[120px]">
      <div className="kicker mb-1.5">{label}</div>
      <div className="leading-none">{children}</div>
    </div>
  )
}

export function Card({ title, aside, icon: Icon, children, pad = true, className = '' }: { title: ReactNode; aside?: ReactNode; icon?: any; children: ReactNode; pad?: boolean; className?: string }) {
  return (
    <section className={`card ${className}`}>
      <div className="card-head">
        <h3 className="card-title flex items-center gap-2">{Icon && <Icon size={16} className="text-ink-3" strokeWidth={1.8} />}{title}</h3>
        {aside && <div className="text-[12.5px] text-ink-3 min-w-0 truncate">{aside}</div>}
      </div>
      <div className={pad ? 'p-5' : ''}>{children}</div>
    </section>
  )
}
