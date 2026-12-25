import { useEffect, useState, type FormEvent, type MouseEvent } from 'react'
import { ArrowRightLeft, Ban, Check, Copy, KeyRound, Loader2, MoreHorizontal, Plus, RotateCcw, ShieldCheck, UserRound, X } from 'lucide-react'
import { api, useApi } from '../../lib/api'
import { initials, useAuth } from '../../lib/auth'
import { ago, dateFmt } from '../../lib/format'

const ROLE_TEXT: Record<string, string> = { admin: 'Administrator', officer: 'Claims officer' }

function SecretOnce({ email, password, onClose }: { email: string; password: string; onClose: () => void }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="rounded-[8px] border border-good/30 bg-good-soft p-4">
      <div className="text-[13.5px] font-semibold text-ink flex items-center gap-2"><Check size={15} className="text-good" />Temporary password for {email}</div>
      <p className="text-[12.5px] text-ink-2 mt-1">Share it with the person directly. It is shown only now; they must choose their own password at first sign-in.</p>
      <div className="mt-3 flex items-center gap-2">
        <code className="flex-1 min-w-0 rounded-[4px] border hair bg-paper px-3 h-9 flex items-center font-mono text-[14px] tracking-wide select-all">{password}</code>
        <button type="button" className="btn" onClick={() => navigator.clipboard?.writeText(password).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) })}>
          {copied ? <Check size={14} /> : <Copy size={14} />}{copied ? 'Copied' : 'Copy'}
        </button>
        <button type="button" className="btn btn-ghost" onClick={onClose}>Done</button>
      </div>
    </div>
  )
}

function AddUser({ onDone, onCancel }: { onDone: (email: string, pw: string | null) => void; onCancel: () => void }) {
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState<'officer' | 'admin'>('officer')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null)
    try {
      const r = await api<any>('/api/users', { method: 'POST', json: { email, name, role } })
      onDone(r.user.email, r.temporary_password)
    } catch (e: any) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit} className="card p-5 space-y-4">
      <div className="text-[14px] font-semibold">Add a user</div>
      <div className="grid sm:grid-cols-2 gap-3">
        <label className="block"><span className="kicker">Full name</span><input className="field w-full mt-1.5" value={name} onChange={e => setName(e.target.value)} placeholder="Priya Krishnan" required autoFocus /></label>
        <label className="block"><span className="kicker">Work email</span><input type="email" className="field w-full mt-1.5" value={email} onChange={e => setEmail(e.target.value)} placeholder="priya.k@starrhealth.in" required /></label>
      </div>
      <div>
        <span className="kicker">Role</span>
        <div className="mt-1.5 grid sm:grid-cols-2 gap-2">
          {([['officer', 'Claims officer', 'Claims queue, claim review and decisions, rules (read only), own dashboard', UserRound],
            ['admin', 'Administrator', 'Everything officers do, plus settings, users, costs, evaluations, logs and audit', ShieldCheck]] as const).map(([v, t, n, Icon]) => (
            <button key={v} type="button" onClick={() => setRole(v)}
              className={`rounded-[8px] border p-3 text-left ${role === v ? 'border-ledger/50 bg-ledger-soft ring-1 ring-inset ring-ledger/20' : 'hair hover:bg-paper-2'}`}>
              <div className="flex items-center gap-2 text-[13px] font-semibold"><Icon size={15} className={role === v ? 'text-ledger' : 'text-ink-3'} />{t}</div>
              <div className="text-[12px] text-ink-3 mt-1 leading-snug">{n}</div>
            </button>
          ))}
        </div>
      </div>
      <p className="text-[12.5px] text-ink-3">A temporary password is generated and shown once. The person sets their own at first sign-in.</p>
      {err && <div className="text-[12.5px] rounded-[6px] px-3 py-2 bg-signal-soft text-signal">{err}</div>}
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <button type="submit" className="btn btn-primary" disabled={busy || !email.trim() || !name.trim()}>{busy && <Loader2 size={14} className="animate-spin" />}Create user</button>
      </div>
    </form>
  )
}

/** Administrators can switch only into active claims officer accounts. */
const canSwitch = (u: any) => u.role === 'officer' && u.status === 'active'

function RowMenu({ u, me, onAction }: { u: any; me: boolean; onAction: (a: string) => void }) {
  // fixed position from the button's rect: the table card clips overflow, so the menu must not live inside it
  const [pos, setPos] = useState<{ top?: number; bottom?: number; right: number } | null>(null)
  useEffect(() => {
    if (!pos) return
    const close = () => setPos(null)
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setPos(null) }
    window.addEventListener('click', close); window.addEventListener('scroll', close, true)
    window.addEventListener('resize', close); window.addEventListener('keydown', esc)
    return () => {
      window.removeEventListener('click', close); window.removeEventListener('scroll', close, true)
      window.removeEventListener('resize', close); window.removeEventListener('keydown', esc)
    }
  }, [pos])
  if (me) return <span className="text-[12px] text-ink-4">you</span>
  const toggle = (e: MouseEvent<HTMLButtonElement>) => {
    e.stopPropagation()
    if (pos) return setPos(null)
    const r = e.currentTarget.getBoundingClientRect()
    const right = window.innerWidth - r.right
    setPos(window.innerHeight - r.bottom < 160 ? { bottom: window.innerHeight - r.top + 4, right } : { top: r.bottom + 4, right })
  }
  const item = (a: string, label: string, Icon: any, danger = false) => (
    <button type="button" role="menuitem" onClick={() => { setPos(null); onAction(a) }}
      className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-[4px] text-[13px] text-left hover:bg-paper-2 ${danger ? 'text-signal' : 'text-ink-2'}`}><Icon size={14} />{label}</button>
  )
  return (
    <>
      <button type="button" className={`btn btn-ghost !px-2 ${pos ? 'bg-paper-3' : ''}`} aria-label={`Actions for ${u.name}`} aria-haspopup="menu" aria-expanded={!!pos} onClick={toggle}>
        <MoreHorizontal size={16} />
      </button>
      {pos && (
        <div role="menu" style={{ position: 'fixed', top: pos.top, bottom: pos.bottom, right: pos.right }} onClick={e => e.stopPropagation()}
          className="w-[220px] card p-1 z-[70] shadow-[var(--shadow-pop)] text-left">
          {canSwitch(u) && item('switch', 'Switch to this user', ArrowRightLeft)}
          {item(u.role === 'admin' ? 'make_officer' : 'make_admin', u.role === 'admin' ? 'Change to claims officer' : 'Make administrator', ShieldCheck)}
          {item('reset', 'Reset password', KeyRound)}
          {u.status === 'active' ? item('block', 'Block access', Ban, true) : item('unblock', 'Unblock', RotateCcw)}
        </div>
      )}
    </>
  )
}

export default function UsersAdmin() {
  const { data, reload } = useApi<any>('/api/users')
  const [adding, setAdding] = useState(false)
  const [secret, setSecret] = useState<{ email: string; password: string } | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [confirm, setConfirm] = useState<{ u: any; action: string } | null>(null)
  const { switchTo } = useAuth()

  async function act(u: any, action: string) {
    setMsg(null)
    try {
      if (action === 'switch') {
        await switchTo(u.id)
      } else if (action === 'reset') {
        const r = await api<any>(`/api/users/${u.id}/reset-password`, { method: 'POST' })
        setSecret({ email: u.email, password: r.temporary_password })
      } else {
        const body = action === 'block' ? { status: 'blocked' } : action === 'unblock' ? { status: 'active' } : { role: action === 'make_admin' ? 'admin' : 'officer' }
        await api(`/api/users/${u.id}`, { method: 'PATCH', json: body })
        setMsg({ ok: true, text: action === 'block' ? `${u.name} is blocked and has been signed out.` : action === 'unblock' ? `${u.name} can sign in again.` : `${u.name} is now ${action === 'make_admin' ? 'an administrator' : 'a claims officer'}; they need to sign in again.` })
      }
      reload()
    } catch (e: any) { setMsg({ ok: false, text: e.message }) }
    setConfirm(null)
  }
  const ask = (u: any, action: string) => (action === 'block' || action === 'reset' || action === 'make_admin') ? setConfirm({ u, action }) : act(u, action)
  const users = data?.users || []
  const counts = { admin: users.filter((u: any) => u.role === 'admin').length, officer: users.filter((u: any) => u.role === 'officer').length, blocked: users.filter((u: any) => u.status === 'blocked').length }

  return (
    <div className="space-y-4 max-w-[1100px]">
      <div className="flex flex-wrap items-center gap-3">
        <div className="text-[13px] text-ink-3"><b className="text-ink">{counts.officer}</b> claims officers · <b className="text-ink">{counts.admin}</b> administrators{counts.blocked ? <> · <b className="text-signal">{counts.blocked}</b> blocked</> : ''}</div>
        {!adding && <button type="button" className="btn btn-primary ml-auto" onClick={() => { setAdding(true); setSecret(null) }}><Plus size={15} />Add user</button>}
      </div>
      {adding && <AddUser onCancel={() => setAdding(false)} onDone={(email, pw) => { setAdding(false); if (pw) setSecret({ email, password: pw }); reload() }} />}
      {secret && <SecretOnce {...secret} onClose={() => setSecret(null)} />}
      {msg && <div className={`text-[13px] rounded-[6px] px-3 py-2 ${msg.ok ? 'bg-good-soft text-good' : 'bg-signal-soft text-signal'}`}>{msg.text}</div>}
      {confirm && (
        <div className="rounded-[8px] border hair bg-paper-2 p-4 flex flex-wrap items-center gap-3">
          <span className="text-[13px] text-ink-2 flex-1 min-w-[240px]">
            {confirm.action === 'block' ? <>Block <b>{confirm.u.name}</b>? They are signed out at once and cannot sign in until unblocked.</>
              : confirm.action === 'reset' ? <>Reset the password for <b>{confirm.u.name}</b>? Their current password stops working and they are signed out.</>
              : <>Make <b>{confirm.u.name}</b> an administrator? They will be able to change settings, users and keys.</>}
          </span>
          <button type="button" className="btn" onClick={() => setConfirm(null)}><X size={14} />Cancel</button>
          <button type="button" className={`btn ${confirm.action === 'block' ? '!bg-signal !border-signal !text-white' : 'btn-primary'}`} onClick={() => act(confirm.u, confirm.action)}>
            {confirm.action === 'block' ? 'Block access' : confirm.action === 'reset' ? 'Reset password' : 'Make administrator'}
          </button>
        </div>
      )}
      <div className="card overflow-hidden">
        <table className="tbl [&_td]:align-middle">
          <thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last sign-in</th><th>Added</th><th className="r w-[130px]" /></tr></thead>
          <tbody>
            {users.map((u: any) => (
              <tr key={u.id} className={u.status === 'blocked' ? 'opacity-70' : ''}>
                <td>
                  <div className="flex items-center gap-2.5">
                    <span className={`w-8 h-8 rounded-full grid place-items-center text-[11.5px] font-semibold ${u.role === 'admin' ? 'bg-ledger text-[var(--color-primary-fg)]' : 'bg-paper-3 text-ink-2'}`}>{initials(u.name)}</span>
                    <span className="min-w-0"><span className="block text-[13px] font-medium text-ink truncate">{u.name}</span><span className="block text-[12px] text-ink-3 truncate">{u.email}</span></span>
                  </div>
                </td>
                <td><span className={`pill ${u.role === 'admin' ? 'bg-ledger-soft text-ledger-2' : 'bg-paper-3 text-ink-2'}`}>{ROLE_TEXT[u.role]}</span></td>
                <td>
                  {u.status === 'blocked' ? <span className="pill bg-signal-soft text-signal">Blocked</span>
                    : u.must_change_password ? <span className="pill bg-ochre-soft text-ochre" title="Has not set their own password yet">Invited</span>
                    : <span className="pill bg-good-soft text-good">Active</span>}
                  {u.sessions > 0 && u.status === 'active' && <span className="ml-2 text-[11.5px] text-ink-4">{u.sessions} session{u.sessions > 1 ? 's' : ''}</span>}
                </td>
                <td className="text-[12.5px] text-ink-2">{u.last_login_at ? <span title={dateFmt(u.last_login_at)}>{ago(u.last_login_at)}</span> : <span className="text-ink-4">Never</span>}</td>
                <td className="text-[12.5px] text-ink-3">{u.created_at ? dateFmt(u.created_at) : '—'}{u.created_by && u.created_by !== 'system' ? <span className="block text-[11.5px] text-ink-4">by {u.created_by}</span> : null}</td>
                <td className="r whitespace-nowrap">
                  {u.id !== data.me && canSwitch(u) && (
                    <button type="button" className="btn btn-ghost !h-7 !px-2 text-[12px] mr-1" title={`See and work in ClaimProof exactly as ${u.name} does`}
                      onClick={() => act(u, 'switch')}><ArrowRightLeft size={13} />Switch</button>
                  )}
                  <RowMenu u={u} me={u.id === data.me} onAction={a => ask(u, a)} />
                </td>
              </tr>
            ))}
            {!data && <tr><td colSpan={6} className="text-center text-ink-3 py-6">Loading…</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="text-[12px] text-ink-3">Passwords are stored as scrypt hashes, never in readable form. Blocking or a role change signs the person out everywhere at once. Switch opens ClaimProof as that claims officer (for up to 2 hours, without their password); everything you do there is recorded in the audit log under both names. Every change here is written to the audit log.</p>
    </div>
  )
}
