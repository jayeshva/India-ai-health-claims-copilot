import { useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { AlertCircle, ArrowRight, Check, Eye, EyeOff, FileCheck2, Loader2, LockKeyhole, MapPin, ScrollText } from 'lucide-react'
import { LogoMark } from '../components/Logo'
import { api } from '../lib/api'
import { useAuth, type User } from '../lib/auth'

/* Shared frame: brand panel on the left (desktop), form on the right. Flat, no motion. */
function Frame({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen grid lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)] bg-paper">
      <aside className="hidden lg:flex relative flex-col justify-between overflow-hidden bg-ledger-2 text-white px-14 py-12">
        {/* fine dot grid, fading out: texture only */}
        <div aria-hidden className="absolute inset-0 opacity-[0.12] [background-image:radial-gradient(#fff_1px,transparent_1px)] [background-size:18px_18px] [mask-image:linear-gradient(to_bottom,black,transparent_75%)]" />
        <div className="relative flex items-center gap-3">
          <span className="rounded-[7px] ring-1 ring-white/25"><LogoMark size={36} /></span>
          <span className="leading-none">
            <span className="block text-[17px] font-semibold tracking-[-0.01em]">ClaimProof</span>
            <span className="block mt-1 text-[12px] text-white/70">Starr Health claims desk</span>
          </span>
        </div>

        <div className="relative max-w-[480px]">
          <h1 className="text-[30px] leading-[1.2] font-semibold tracking-[-0.015em]">Every payable rupee, traced to the page and the policy clause.</h1>
          <p className="mt-4 text-[14.5px] leading-relaxed text-white/75">Documents are read, checked against the plan's rules and screened for fraud before a claim reaches you. You make the decision with the evidence beside it.</p>
          <ul className="mt-9 space-y-5">
            {([
              [FileCheck2, 'Evidence on every line', 'Each amount links to the bill page and the clause that allowed or reduced it.'],
              [MapPin, 'Data stays in India, or on your premises', 'Documents and model calls stay in Indian cloud regions, or fully on your own servers with local models.'],
              [ScrollText, 'Every action recorded', 'Sign-ins, decisions and changes go to a tamper-evident audit log.'],
            ] as const).map(([Icon, t, d]) => (
              <li key={t} className="flex gap-3.5">
                <span className="mt-0.5 w-8 h-8 shrink-0 grid place-items-center rounded-[6px] bg-white/10 ring-1 ring-white/15"><Icon size={16} /></span>
                <span><span className="block text-[14px] font-medium">{t}</span><span className="block text-[13px] text-white/65 mt-0.5 leading-snug">{d}</span></span>
              </li>
            ))}
          </ul>
        </div>

        <div className="relative flex items-center justify-between text-[12px] text-white/55">
          <span>© {new Date().getFullYear()} Starr Health · Claims operations</span>
          <span className="inline-flex items-center gap-1.5"><LockKeyhole size={12} />Encrypted connection</span>
        </div>
      </aside>

      <main className="flex flex-col min-h-screen">
        <div className="lg:hidden px-6 pt-6 flex items-center gap-2.5">
          <LogoMark size={30} />
          <span className="text-[15px] font-semibold">Claim<span className="text-ledger">Proof</span></span>
        </div>
        <div className="flex-1 grid place-items-center px-6 py-10">
          <div className="w-full max-w-[380px]">{children}</div>
        </div>
        <footer className="px-6 pb-6 text-center text-[12px] text-ink-4">Authorised Starr Health staff only. Access is monitored and recorded.</footer>
      </main>
    </div>
  )
}

function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="block">
      <span className="block text-[13px] font-medium text-ink-2 mb-1.5">{label}</span>
      {children}
      {hint}
    </label>
  )
}

function PasswordInput({ value, onChange, autoComplete, autoFocus, id }: { value: string; onChange: (v: string) => void; autoComplete: string; autoFocus?: boolean; id?: string }) {
  const [show, setShow] = useState(false)
  const [caps, setCaps] = useState(false)
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => setCaps(e.getModifierState?.('CapsLock') ?? false)
  return (
    <>
      <div className="relative">
        <input id={id} type={show ? 'text' : 'password'} value={value} onChange={e => onChange(e.target.value)} onKeyUp={onKey} onKeyDown={onKey}
          autoComplete={autoComplete} autoFocus={autoFocus} required spellCheck={false}
          className="field w-full !h-10 pr-10 text-[14px]" />
        <button type="button" onClick={() => setShow(s => !s)} aria-label={show ? 'Hide password' : 'Show password'} title={show ? 'Hide password' : 'Show password'}
          className="absolute right-1 top-1 h-8 w-8 grid place-items-center rounded-[4px] text-ink-3 hover:text-ink hover:bg-paper-2">
          {show ? <EyeOff size={16} /> : <Eye size={16} />}
        </button>
      </div>
      {caps && <span className="mt-1.5 block text-[12px] text-ochre">Caps Lock is on.</span>}
    </>
  )
}

function ErrorBox({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-[6px] border border-signal/25 bg-signal-soft px-3 py-2.5 text-[13px] text-signal">
      <AlertCircle size={16} className="mt-px shrink-0" /><span>{children}</span>
    </div>
  )
}

export default function Login() {
  const { login, expired } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setErr(null)
    try { await login(email.trim(), password) }
    catch (e: any) { setErr(e.message || 'Could not sign in.'); setPassword('') }
    finally { setBusy(false) }
  }

  return (
    <Frame>
      <h2 className="text-[24px] font-semibold tracking-[-0.015em] text-ink">Sign in</h2>
      <p className="mt-1.5 text-[14px] text-ink-3">Use your Starr Health work account.</p>
      {expired && !err && <div className="mt-6 rounded-[6px] border hair bg-paper-2 px-3 py-2.5 text-[13px] text-ink-2">Your session ended. Sign in again to continue.</div>}
      <form onSubmit={submit} className="mt-7 space-y-4" noValidate>
        {err && <ErrorBox>{err}</ErrorBox>}
        <Field label="Work email">
          <input type="email" value={email} onChange={e => setEmail(e.target.value)} autoComplete="username" autoFocus required
            placeholder="name@starrhealth.in" className="field w-full !h-10 text-[14px]" />
        </Field>
        <Field label="Password">
          <PasswordInput value={password} onChange={setPassword} autoComplete="current-password" />
        </Field>
        <button type="submit" disabled={busy || !email.trim() || !password} className="btn btn-primary w-full justify-center !h-10 text-[14px]">
          {busy ? <><Loader2 size={16} className="animate-spin" />Signing in…</> : <>Sign in<ArrowRight size={16} /></>}
        </button>
      </form>
      <p className="mt-6 text-[13px] text-ink-3 leading-relaxed">Forgotten your password or locked out? Ask your administrator to reset it. After 5 wrong attempts the account is locked for 15 minutes.</p>
    </Frame>
  )
}

const RULES: [string, (p: string) => boolean][] = [
  ['At least 10 characters', p => p.length >= 10],
  ['Upper- and lower-case letters', p => /[a-z]/.test(p) && /[A-Z]/.test(p)],
  ['At least one number', p => /\d/.test(p)],
]

/** First sign-in (or after a reset): choose a new password before using the app. */
export function ChangePassword({ forced = true, onDone }: { forced?: boolean; onDone?: () => void }) {
  const { user, setUser, logout } = useAuth()
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [again, setAgain] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const ok = RULES.every(([, f]) => f(next)) && next === again && !!cur
  const firstAdmin = forced && user?.created_by === 'system'

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setErr(null)
    try {
      const r = await api<{ user: User }>('/api/auth/password', { method: 'POST', json: { current_password: cur, new_password: next } })
      setUser(r.user); onDone?.()
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }

  const form = (
    <>
      <h2 className="text-[24px] font-semibold tracking-[-0.015em] text-ink">{forced ? 'Set your password' : 'Change password'}</h2>
      <p className="mt-1.5 text-[14px] text-ink-3">{!forced ? 'You will stay signed in here; other browsers are signed out.'
        : firstAdmin ? <>Welcome. This is the first administrator account, still on its default password, which anyone with the setup guide knows. Choose your own before you continue.</>
        : <>Welcome, {user?.name}. Replace the temporary password before you continue.</>}</p>
      <form onSubmit={submit} className="mt-7 space-y-4">
        {err && <ErrorBox>{err}</ErrorBox>}
        <Field label={forced ? (firstAdmin ? 'Default password' : 'Temporary password') : 'Current password'}><PasswordInput value={cur} onChange={setCur} autoComplete="current-password" autoFocus /></Field>
        <Field label="New password"
          hint={<ul className="mt-2 space-y-1">{RULES.map(([t, f]) => (
            <li key={t} className={`flex items-center gap-2 text-[12.5px] ${f(next) ? 'text-good' : 'text-ink-3'}`}>
              <span className={`w-4 h-4 grid place-items-center rounded-full border ${f(next) ? 'bg-good border-good text-white' : 'hair'}`}>{f(next) && <Check size={10} strokeWidth={3} />}</span>{t}
            </li>))}</ul>}>
          <PasswordInput value={next} onChange={setNext} autoComplete="new-password" />
        </Field>
        <Field label="Confirm new password" hint={again && next !== again ? <span className="mt-1.5 block text-[12px] text-signal">The passwords do not match.</span> : null}>
          <PasswordInput value={again} onChange={setAgain} autoComplete="new-password" />
        </Field>
        <button type="submit" disabled={busy || !ok} className="btn btn-primary w-full justify-center !h-10 text-[14px]">
          {busy ? <><Loader2 size={16} className="animate-spin" />Saving…</> : forced ? 'Save and continue' : 'Change password'}
        </button>
      </form>
      {forced && <button type="button" onClick={logout} className="mt-5 text-[13px] text-ink-3 hover:text-ink">Sign out instead</button>}
    </>
  )
  return forced ? <Frame>{form}</Frame> : form
}
