import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useEffect, useState, type ReactElement } from 'react'
import {
  Activity, BookOpenCheck, Menu, X, ChevronDown, FlaskConical, Inbox, LayoutDashboard, ScrollText, Settings as SettingsIcon, Gauge, Palette, Check,
  IndianRupee, KeyRound, LogOut, Loader2, ArrowRightLeft, Undo2, type LucideIcon,
} from 'lucide-react'
import { useApi } from './lib/api'
import { AuthProvider, initials, isAdmin, useAuth } from './lib/auth'
import Login, { ChangePassword } from './pages/Login'
import OfficerDashboard from './pages/OfficerDashboard'
import Costs from './pages/Costs'
import { LogoMark, Wordmark } from './components/Logo'
import { THEMES, applyTheme, storedTheme, type ThemeId } from './lib/theme'
import Dashboard from './pages/Dashboard'
import Queue from './pages/Queue'
import ClaimView from './pages/ClaimView'
import Evals from './pages/Evals'
import Rules from './pages/Rules'
import Settings from './pages/Settings'
import Ops from './pages/Ops'
import Audit from './pages/Audit'
import Logs from './pages/Logs'

type NavItem = { to: string; label: string; icon: LucideIcon; end?: boolean; badge?: boolean }
const ADMIN_NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/queue', label: 'Claims', icon: Inbox, badge: true },
  { to: '/evals', label: 'Evaluations', icon: FlaskConical },
  { to: '/rules', label: 'Rules', icon: BookOpenCheck },
  { to: '/costs', label: 'Costs', icon: IndianRupee },
  { to: '/logs', label: 'Logs', icon: Activity },
  { to: '/ops', label: 'Operations', icon: Gauge },
  { to: '/audit', label: 'Audit', icon: ScrollText },
]
const OFFICER_NAV: NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/queue', label: 'Claims', icon: Inbox, badge: true },
  { to: '/rules', label: 'Rules', icon: BookOpenCheck },
]

function UserMenu({ compact = false }: { compact?: boolean }) {
  const { user, logout, switchTo, switchBack } = useAuth()
  const [open, setOpen] = useState(false)
  const [pw, setPw] = useState(false)
  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('click', close); window.addEventListener('keydown', esc)
    return () => { window.removeEventListener('click', close); window.removeEventListener('keydown', esc) }
  }, [open])
  if (!user) return null
  return (
    <div className="relative" onClick={e => e.stopPropagation()}>
      <button type="button" onClick={() => setOpen(o => !o)} aria-haspopup="menu" aria-expanded={open}
        className={`flex items-center gap-2 h-8 pl-1 pr-2 rounded-[4px] ${open ? 'bg-paper-3' : 'hover:bg-paper-3'}`}>
        <span className="w-6 h-6 rounded-full bg-ledger text-[var(--color-primary-fg)] grid place-items-center text-[10.5px] font-semibold">{initials(user.name)}</span>
        <span className={`${compact ? '' : 'hidden 2xl:inline'} whitespace-nowrap text-[13px] font-medium text-ink-2`}>{user.name}</span>
        <ChevronDown size={14} className="text-ink-4" />
      </button>
      {open && (
        <div role="menu" className={`absolute ${compact ? 'left-0 bottom-10' : 'right-0 top-full mt-1'} w-[260px] card p-1 z-50 shadow-[var(--shadow-pop)]`}>
          <div className="px-3 py-2.5 border-b hair mb-1">
            <div className="text-[13.5px] font-semibold text-ink truncate">{user.name}</div>
            <div className="text-[12px] text-ink-3 truncate">{user.email}</div>
            <span className={`mt-2 inline-flex h-[20px] items-center px-1.5 rounded-[3px] text-[11px] font-medium ${user.role === 'admin' ? 'bg-ledger-soft text-ledger-2' : 'bg-paper-3 text-ink-2'}`}>{user.role === 'admin' ? 'Administrator' : 'Claims officer'}</span>
          </div>
          {user.switched_by
            ? <button role="menuitem" onClick={switchBack} className="w-full flex items-center gap-2.5 px-3 py-2 rounded-[4px] text-[13px] text-ink-2 hover:bg-paper-2"><Undo2 size={15} className="text-ink-3" />Return to {user.switched_by}</button>
            : <button role="menuitem" onClick={() => { setPw(true); setOpen(false) }} className="w-full flex items-center gap-2.5 px-3 py-2 rounded-[4px] text-[13px] text-ink-2 hover:bg-paper-2"><KeyRound size={15} className="text-ink-3" />Change password</button>}
          {isAdmin(user) && <SwitchList onPick={id => { setOpen(false); switchTo(id) }} />}
          <button role="menuitem" onClick={logout} className="w-full flex items-center gap-2.5 px-3 py-2 rounded-[4px] text-[13px] text-ink-2 hover:bg-paper-2"><LogOut size={15} className="text-ink-3" />Sign out</button>
        </div>
      )}
      {pw && (
        <div className="fixed inset-0 z-[60] grid place-items-center p-4" role="dialog" aria-modal="true" aria-label="Change password">
          <div className="absolute inset-0 bg-ink/30" onClick={() => setPw(false)} />
          <div className="relative w-full max-w-[420px] card p-7">
            <button type="button" onClick={() => setPw(false)} className="absolute right-3 top-3 btn btn-ghost !px-2" aria-label="Close"><X size={16} /></button>
            <ChangePassword forced={false} onDone={() => setPw(false)} />
          </div>
        </div>
      )}
    </div>
  )
}

/** Administrators: switch straight into an active claims officer's account (officers only, never another admin). */
function SwitchList({ onPick }: { onPick: (id: string) => void }) {
  const { data } = useApi<{ users: any[]; me: string }>('/api/users')
  const officers = (data?.users || []).filter(u => u.role === 'officer' && u.status === 'active')
  return (
    <div className="border-t hair mt-1 pt-1">
      <div className="px-3 pt-1.5 pb-1 text-[11px] font-medium uppercase tracking-wide text-ink-4">Switch to an officer</div>
      <div className="max-h-[220px] overflow-y-auto">
        {!data && <div className="px-3 py-2 text-[12.5px] text-ink-4">Loading…</div>}
        {data && !officers.length && <div className="px-3 py-2 text-[12.5px] text-ink-4">No active claims officers yet.</div>}
        {officers.map(u => (
          <button key={u.id} role="menuitem" onClick={() => onPick(u.id)} title={u.email}
            className="w-full flex items-center gap-2.5 px-3 py-1.5 rounded-[4px] text-[13px] text-ink-2 hover:bg-paper-2 text-left">
            <span className="w-5 h-5 rounded-full bg-paper-3 text-ink-2 grid place-items-center text-[9.5px] font-semibold shrink-0">{initials(u.name)}</span>
            <span className="flex-1 min-w-0 truncate">{u.name}</span>
            <ArrowRightLeft size={13} className="text-ink-4 shrink-0" />
          </button>
        ))}
      </div>
    </div>
  )
}

/** Shown on every screen while an administrator is switched into an officer's account. */
function SwitchBanner() {
  const { user, switchBack } = useAuth()
  const [busy, setBusy] = useState(false)
  if (!user?.switched_by) return null
  return (
    <div role="status" className="bg-ochre-soft border-b border-ochre/30 text-ink">
      <div className="max-w-[1560px] mx-auto px-5 lg:px-8 min-h-[38px] py-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
        <ArrowRightLeft size={14} className="text-ochre shrink-0" />
        <span className="flex-1 min-w-0">You are using ClaimProof as <b>{user.name}</b> ({user.email}), claims officer. Everything you do is recorded under your name, {user.switched_by}, too.</span>
        <button type="button" className="btn !h-7 text-[12.5px]" disabled={busy} onClick={() => { setBusy(true); switchBack() }}>
          {busy ? <Loader2 size={13} className="animate-spin" /> : <Undo2 size={13} />}Return to admin</button>
      </div>
    </div>
  )
}

function Forbidden() {
  return (
    <div className="p-10">
      <div className="card p-8 max-w-lg">
        <div className="text-[17px] font-semibold">This page is for administrators</div>
        <p className="text-ink-3 mt-1.5">Your account is a claims officer account. Ask an administrator if you need access.</p>
        <NavLink to="/" className="btn mt-5">Go to your dashboard</NavLink>
      </div>
    </div>
  )
}

function ProfileChip({ dark = false }: { dark?: boolean }) {
  const { data } = useApi<any>('/api/ai/profiles')
  if (!data) return null
  const p = data.profiles.find((x: any) => x.active)
  const inIndia = p && p.allowed_regions && p.allowed_regions.every((r: string) => r === 'india' || r === 'local')
  return (
    <NavLink to="/settings/profiles" title="Active AI profile"
      className={`flex items-center gap-2 h-8 px-2 rounded-[3px] text-[12px] ${dark ? 'text-ink-2 hover:bg-paper-3' : 'text-ink-3 hover:bg-paper-3 border hair'}`}>
      <span className={`w-2 h-2 rounded-full ${inIndia ? 'bg-[#6CCB5F]' : 'bg-[#F2C94C]'}`} />
      <span className="font-mono">{data.active}</span>
      <span className={dark ? 'hidden 2xl:inline text-ink-4' : 'text-ink-4'}>{inIndia ? 'India' : 'Dev'}</span>
    </NavLink>
  )
}

function QueueCount() {
  const { data } = useApi<any>('/api/claims?limit=1&source=upload,dataset,eval_hook', { poll: 15000 })
  const n = data?.counts?.ready
  return n ? <span className="min-w-[18px] h-[18px] px-1 grid place-items-center rounded-[3px] bg-ledger-soft text-ledger-2 text-[11px] font-semibold num">{n}</span> : null
}

function Brand({ dark = false }: { dark?: boolean }) {
  return (
    <NavLink to="/" className="flex items-center gap-2.5 shrink-0 h-full" aria-label="ClaimProof home">
      <LogoMark size={dark ? 30 : 28} />
      <Wordmark />
    </NavLink>
  )
}

function ThemePicker({ dark = false }: { dark?: boolean }) {
  const [t, setT] = useState<ThemeId>(storedTheme())
  const [open, setOpen] = useState(false)
  useEffect(() => { applyTheme(t) }, [t])
  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [open])
  return (
    <div className="relative" onClick={e => e.stopPropagation()}>
      <button title="Theme" aria-label="Change theme" onClick={() => setOpen(!open)}
        className={dark ? `topbar-btn ${open ? 'bg-paper-3' : ''}` : 'h-8 px-2 flex items-center gap-1.5 rounded-[3px] text-ink-3 hover:bg-paper-3 border hair'}>
        <Palette size={16} /><span className="text-[13px] hidden 2xl:inline">{THEMES.find(x => x.id === t)?.name}</span>
      </button>
      {open && (
        <div className={`absolute ${dark ? 'right-0 top-full' : 'left-0 bottom-11'} mt-1 w-[260px] card p-1 z-50 text-ink shadow-[var(--shadow-pop)]`}>
          <div className="section-label px-2.5 pt-1.5 pb-2">Theme</div>
          {THEMES.map(x => (
            <button key={x.id} onClick={() => { setT(x.id); setOpen(false) }}
              className={`w-full flex items-center gap-3 px-2.5 py-2 rounded-lg text-left transition-colors ${t === x.id ? 'bg-paper-3' : 'hover:bg-paper-2'}`}>
              <span className="flex -space-x-1.5 shrink-0">{x.swatch.map((c, i) => <span key={i} className="w-5 h-5 rounded-full ring-2 ring-paper border border-black/10" style={{ background: c }} />)}</span>
              <span className="min-w-0 flex-1"><span className="block text-[13px] font-medium">{x.name}</span><span className="block text-[11.5px] text-ink-3">{x.note}</span></span>
              {t === x.id && <Check size={15} className="text-ledger shrink-0" />}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export default function App() {
  return <AuthProvider><Gate /></AuthProvider>
}

function Gate() {
  const { user, ready } = useAuth()
  if (!ready) return <div className="min-h-screen grid place-items-center bg-paper text-ink-3"><Loader2 size={20} className="animate-spin" /></div>
  if (!user) return <Login />
  if (user.must_change_password && !user.switched_by) return <ChangePassword />   // a switched admin never sets the officer's password
  return <Shell />
}

function Shell() {
  const { user } = useAuth()
  const admin = isAdmin(user)
  const NAV = admin ? ADMIN_NAV : OFFICER_NAV
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => { setOpen(false) }, [loc.pathname])
  const A = (el: ReactElement) => admin ? el : <Forbidden />
  return (
    <div className="min-h-screen bg-chrome">
      <SwitchBanner />
      <header className="sticky top-0 z-40 bg-chrome text-ink-2">
        <div className="max-w-[1560px] mx-auto h-[48px] px-5 lg:px-8 flex items-center gap-5">
          <Brand dark />
          <span className="hidden lg:block w-px h-6 bg-rule" />
          <nav aria-label="Main" className="hidden lg:flex items-center gap-0.5 h-full min-w-0 overflow-x-auto">
            {NAV.map(n => (
              <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `topnav-link ${isActive || (n.to === '/queue' && loc.pathname.startsWith('/claims/')) ? 'active' : ''}`}>
                <n.icon size={15} strokeWidth={1.9} />{n.label}{n.badge && <QueueCount />}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto hidden lg:flex items-center gap-1">
            {admin && <ProfileChip dark />}
            <ThemePicker dark />
            {admin && <NavLink to="/settings" title="Settings" aria-label="Settings" className={({ isActive }) => `topbar-btn ${isActive ? 'bg-paper-3 text-ink' : ''}`}><SettingsIcon size={16} /></NavLink>}
            <span className="w-px h-5 bg-rule mx-1.5" />
            <UserMenu />
          </div>
          <button className="lg:hidden ml-auto topbar-btn" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={20} /></button>
        </div>
      </header>

      {open && (
        <div className="lg:hidden fixed inset-0 z-50 flex justify-end" onClick={() => setOpen(false)}>
          <div className="absolute inset-0 bg-espresso/40 backdrop-blur-[2px]" />
          <aside className="relative w-[290px] max-w-[85vw] h-full bg-paper flex flex-col shadow-2xl" onClick={e => e.stopPropagation()}>
            <div className="h-[48px] px-4 flex items-center justify-between border-b hair">
              <Brand />
              <button className="btn btn-ghost !px-2" aria-label="Close menu" onClick={() => setOpen(false)}><X size={18} /></button>
            </div>
            <nav className="flex-1 overflow-y-auto p-3 space-y-0.5">
              {[...NAV, ...(admin ? [{ to: '/settings', label: 'Settings', icon: SettingsIcon } as NavItem] : [])].map(n => (
                <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
                  <n.icon size={17} strokeWidth={1.8} /><span className="flex-1">{n.label}</span>{n.badge && <QueueCount />}
                </NavLink>
              ))}
            </nav>
            <div className="p-3 border-t hair flex flex-wrap items-center justify-between gap-2">{admin && <ProfileChip />}<ThemePicker /><UserMenu compact /></div>
          </aside>
        </div>
      )}

      <main className="min-w-0 min-h-[calc(100vh-56px)] bg-canvas border-t hair sm:border sm:mx-2 sm:mb-2 sm:rounded-[8px] shadow-[0_1px_3px_rgba(17,23,28,.04)]">
        <Routes>
          <Route path="/" element={admin ? <Dashboard /> : <OfficerDashboard />} />
          <Route path="/queue" element={<Queue />} />
          <Route path="/claims/:id" element={<ClaimView />} />
          <Route path="/rules" element={<Rules />} />
          <Route path="/evals" element={A(<Evals />)} />
          <Route path="/evals/:runId" element={A(<Evals />)} />
          <Route path="/costs" element={A(<Costs />)} />
          <Route path="/ai" element={A(<Settings />)} />
          <Route path="/settings" element={A(<Settings />)} />
          <Route path="/settings/:tab" element={A(<Settings />)} />
          <Route path="/ops" element={A(<Ops />)} />
          <Route path="/audit" element={A(<Audit />)} />
          <Route path="/logs" element={A(<Logs />)} />
          <Route path="/logs/:tab" element={A(<Logs />)} />
          <Route path="/logs/:tab/:jobId" element={A(<Logs />)} />
        </Routes>
      </main>
    </div>
  )
}
