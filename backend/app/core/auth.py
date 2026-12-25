"""Sign-in, sessions and roles.

- Passwords: scrypt (memory-hard, standard library) with a random salt per user. Never stored or logged in clear.
- Sessions: a random 256-bit token in an httpOnly, SameSite=Lax cookie. Only its SHA-256 is stored, so a database
  leak does not give working sessions. Sessions expire (SESSION_HOURS) and are deleted on sign-out, block or
  password reset.
- Lockout: 5 wrong passwords lock the account for 15 minutes.
- Roles: `require_user` for any signed-in person, `require_admin` for configuration, users, costs, evaluations, logs.
- Switching: an administrator can switch into a claims officer's account to see and do exactly what they can. The
  switched session records the admin (`switched_by`), every audit entry made in it carries `switched_by`, it lasts
  at most SWITCH_HOURS, and the admin's own session is kept in a second httpOnly cookie to return to.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import uuid
from contextvars import ContextVar
from datetime import timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, func, select

from ..config import get_settings
from ..db import now, session
from ..models import AuthSession, User

log = logging.getLogger("auth")
COOKIE = "cp_session"
RETURN_COOKIE = "cp_return"          # the administrator's own session while they are switched into an officer
SWITCH_HOURS = 2
switched_by: ContextVar[str | None] = ContextVar("switched_by", default=None)
ROLES = ("admin", "officer")
MAX_FAILED, LOCK_MINUTES = 5, 15
_N, _R, _P = 2 ** 14, 8, 1


# ---- passwords ------------------------------------------------------------------------------
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got, base64.b64decode(dk))
    except Exception:
        return False


def password_problem(pw: str) -> str | None:
    if len(pw) < 10:
        return "Use at least 10 characters."
    if pw.lower() == pw or pw.upper() == pw or not any(ch.isdigit() for ch in pw):
        return "Use upper- and lower-case letters and at least one number."
    return None


def temp_password() -> str:
    return secrets.token_urlsafe(9) + "a7Q"


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def _aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- sessions -------------------------------------------------------------------------------
def start_session(user_id: str, ip: str | None, ua: str | None, by_admin: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    hours = SWITCH_HOURS if by_admin else get_settings().session_hours
    with session() as s:
        s.add(AuthSession(token_hash=_h(token), user_id=user_id, expires_at=now() + timedelta(hours=hours),
                          ip=(ip or "")[:64], user_agent=(ua or "")[:300], switched_by=by_admin))
    return token


def session_user(token: str | None) -> User | None:
    """The active user a token belongs to, or None (used to check the admin's saved session before returning to it)."""
    if not token:
        return None
    with session() as s:
        row = s.get(AuthSession, _h(token))
        if not row or _aware(row.expires_at) < now():
            return None
        u = s.get(User, row.user_id)
        if not u or u.status != "active":
            return None
        s.expunge(u)
        return u


def end_session(token: str | None) -> None:
    if token:
        with session() as s:
            s.execute(delete(AuthSession).where(AuthSession.token_hash == _h(token)))


def end_all_sessions(user_id: str) -> None:
    with session() as s:
        s.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


def public(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "status": u.status,
            "switched_by": getattr(u, "_switched_by", None),
            "must_change_password": u.must_change_password,
            "last_login_at": _aware(u.last_login_at).isoformat() if u.last_login_at else None,
            "created_at": _aware(u.created_at).isoformat() if u.created_at else None, "created_by": u.created_by}


def user_from_request(request: Request) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else None
    if not token:
        return None
    with session() as s:
        row = s.get(AuthSession, _h(token))
        if not row or _aware(row.expires_at) < now():
            if row:
                s.delete(row)
            return None
        u = s.get(User, row.user_id)
        if not u or u.status != "active":
            return None
        if (now() - _aware(row.last_seen_at)).total_seconds() > 60:
            row.last_seen_at = now()
        s.expunge(u)
        u._switched_by = row.switched_by
        return u


def require_user(request: Request) -> User:
    u = getattr(request.state, "user", None) or user_from_request(request)
    if not u:
        raise HTTPException(401, "Please sign in.")
    request.state.user = u
    switched_by.set(getattr(u, "_switched_by", None))
    return u


def require_admin(u: User = Depends(require_user)) -> User:
    if u.role != "admin":
        raise HTTPException(403, "Only an administrator can do this.")
    return u


def actor(u: User = Depends(require_user)) -> str:
    """The name recorded in the audit log, decisions and job history: the user's email."""
    return u.email


def admin_actor(u: User = Depends(require_admin)) -> str:
    return u.email


# ---- first start ----------------------------------------------------------------------------
# Shared test logins for reviewers (README), seeded only when DEMO_OFFICERS=true with DEMO_OFFICER_PASSWORD set. Their
# passwords are published on purpose and fixed: no forced change, and they cannot be changed, so one reviewer can
# never lock the others out. Nothing about them is in the code but the e-mail addresses.
DEMO_EMAILS = {f"officer{i}@claimproof.com" for i in range(1, 6)}


def demo_officers() -> list[tuple[str, str]]:
    pattern = get_settings().demo_officer_password
    return [(f"officer{i}@claimproof.com", pattern.replace("{n}", str(i))) for i in range(1, 6)] if pattern else []


def ensure_demo_officers() -> None:
    """Create the demo officers, or put them back as configured (active, officer, the configured password)."""
    if not get_settings().demo_officers:
        return
    officers = demo_officers()
    if not officers:
        log.warning("DEMO_OFFICERS is on but DEMO_OFFICER_PASSWORD is empty: no demo officers created.")
        return
    with session() as s:
        for i, (email, pw) in enumerate(officers, 1):
            u = s.execute(select(User).where(User.email == email)).scalar_one_or_none()
            if u is None:
                s.add(User(id=new_id(), email=email, name=f"Officer {i} (demo)", role="officer",
                           password_hash=hash_password(pw), must_change_password=False, created_by="demo"))
                continue
            if not verify_password(pw, u.password_hash):
                u.password_hash = hash_password(pw)
            u.role, u.must_change_password, u.failed_logins, u.locked_until = "officer", False, 0, None
            u.status = "active"
    log.info("Demo officers ready: %s", ", ".join(sorted(DEMO_EMAILS)))


def is_first_admin_password(email: str, password: str) -> bool:
    """The configured first password is temporary: signing in with it always asks for a new one."""
    s = get_settings()
    return bool(s.admin_password) and email == s.admin_email.lower() and password == s.admin_password


def bootstrap_admin() -> None:
    """On a brand-new database (no users at all), create the first administrator (ADMIN_EMAIL). Its password is
    ADMIN_PASSWORD, or, when that is not set, a random one written once to the server log. Stored only as a scrypt
    hash. It must be replaced at the first sign-in: until then the API answers nothing but sign-in, sign-out and the
    password change. On an existing database, an administrator still on ADMIN_PASSWORD is flagged the same way."""
    cfg = get_settings()
    email = cfg.admin_email.lower()
    with session() as s:
        if (s.execute(select(func.count(User.id))).scalar() or 0) > 0:
            u = s.execute(select(User).where(User.email == email)).scalar_one_or_none()
            if (u and cfg.admin_password and not u.must_change_password
                    and verify_password(cfg.admin_password, u.password_hash)):
                u.must_change_password = True
                log.warning("%s still uses its first password: it must be changed at the next sign-in.", email)
            return
        pw = cfg.admin_password or temp_password()
        s.add(User(id=new_id(), email=email, name="Administrator", role="admin",
                   password_hash=hash_password(pw), must_change_password=True, created_by="system"))
    if cfg.admin_password:
        log.warning("Created the first administrator %s with ADMIN_PASSWORD; it must be changed at the first sign-in.", email)
    else:
        log.warning("Created the first administrator %s with the one-time password %s (ADMIN_PASSWORD was not set). "
                    "It must be changed at the first sign-in.", email, pw)
