"""Sign in / out, the current user, and changing your own password."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi import HTTPException as E
from pydantic import BaseModel
from sqlalchemy import select

from ..config import get_settings
from ..core import audit
from ..core.auth import (
    COOKIE,
    DEMO_EMAILS,
    is_first_admin_password,
    LOCK_MINUTES,
    MAX_FAILED,
    RETURN_COOKIE,
    SWITCH_HOURS,
    _aware,
    end_all_sessions,
    end_session,
    hash_password,
    password_problem,
    public,
    require_user,
    session_user,
    start_session,
    verify_password,
)
from ..db import now, session
from ..models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])
BAD = "The email or password is incorrect."


class LoginIn(BaseModel):
    email: str
    password: str


def _set_cookie(resp: Response, token: str, name: str = COOKIE, hours: int | None = None) -> None:
    s = get_settings()
    resp.set_cookie(name, token, httponly=True, samesite="lax", secure=s.cookie_secure,
                    max_age=(hours or s.session_hours) * 3600, path="/")


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    email = body.email.strip().lower()
    ip = request.client.host if request.client else None
    err: tuple[int, str] | None = None
    uid = out = None
    with session() as s:          # decide inside, raise outside: the failed-attempt count must be saved
        u = s.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if u and u.locked_until and _aware(u.locked_until) > now():
            mins = max(1, int((_aware(u.locked_until) - now()).total_seconds() // 60) + 1)
            err = (429, f"Too many attempts. Try again in {mins} minute{'s' if mins > 1 else ''}.")
        elif not u or not verify_password(body.password, u.password_hash):
            if u:
                u.failed_logins = (u.failed_logins or 0) + 1
                if u.failed_logins >= MAX_FAILED:
                    u.locked_until, u.failed_logins = now() + timedelta(minutes=LOCK_MINUTES), 0
            err = (401, BAD)
        elif u.status != "active":
            err = (403, "This account is blocked. Contact your administrator.")
        else:
            u.failed_logins, u.locked_until, u.last_login_at = 0, None, now()
            if is_first_admin_password(email, body.password):      # the first password is temporary: replace it first
                u.must_change_password = True
            uid, out = u.id, public(u)
    if err:
        audit.log({401: "login_failed", 403: "login_blocked", 429: "login_locked"}[err[0]], actor=email or "unknown", detail={"ip": ip})
        raise HTTPException(*err)
    _set_cookie(response, start_session(uid, ip, request.headers.get("user-agent")))
    audit.log("login", actor=email, detail={"ip": ip})
    return {"user": out}


@router.post("/logout")
def logout(request: Request, response: Response):
    end_session(request.cookies.get(COOKIE))
    end_session(request.cookies.get(RETURN_COOKIE))          # signing out while switched signs the admin out too
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(RETURN_COOKIE, path="/")
    return {"ok": True}


def switch_into(target_id: str, admin: User, request: Request, response: Response) -> dict:
    """Called by POST /api/users/{id}/switch (admins only). Keeps the admin's own session to return to."""
    if getattr(admin, "_switched_by", None):
        raise E(400, "Return to your own account before switching to another user.")
    with session() as s:
        t = s.get(User, target_id)
        if not t:
            raise E(404, "User not found.")
        if t.id == admin.id:
            raise E(400, "This is your own account.")
        if t.role != "officer":
            raise E(400, "You can switch only to claims officer accounts.")
        if t.status != "active":
            raise E(400, "This account is blocked. Unblock it first.")
        out, email = public(t), t.email
    ip = request.client.host if request.client else None
    _set_cookie(response, request.cookies.get(COOKIE), RETURN_COOKIE)
    _set_cookie(response, start_session(target_id, ip, request.headers.get("user-agent"), by_admin=admin.email), hours=SWITCH_HOURS)
    audit.log("user_switch_started", actor=admin.email, detail={"user": email, "ip": ip})
    return {"user": {**out, "switched_by": admin.email}}


@router.post("/switch-back")
def switch_back(request: Request, response: Response, u: User = Depends(require_user)):
    by = getattr(u, "_switched_by", None)
    if not by:
        raise HTTPException(400, "You are signed in to your own account.")
    admin_token = request.cookies.get(RETURN_COOKIE)
    admin = session_user(admin_token)
    end_session(request.cookies.get(COOKIE))
    response.delete_cookie(RETURN_COOKIE, path="/")
    if not admin or admin.role != "admin" or admin.email != by:
        response.delete_cookie(COOKIE, path="/")
        audit.log("user_switch_ended", actor=by, detail={"user": u.email, "signed_out": True})
        raise HTTPException(401, "Your administrator session has ended. Please sign in again.")
    _set_cookie(response, admin_token)
    audit.log("user_switch_ended", actor=admin.email, detail={"user": u.email})
    return {"user": public(admin)}


@router.get("/me")
def me(u: User = Depends(require_user)):
    return {"user": public(u)}


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/password")
def change_password(body: PasswordIn, request: Request, response: Response, u: User = Depends(require_user)):
    if getattr(u, "_switched_by", None):
        raise HTTPException(403, "You are switched into this account. Only its owner can change its password.")
    if u.email in DEMO_EMAILS:
        raise HTTPException(403, "This is a shared demo account: its password is published and cannot be changed.")
    if problem := password_problem(body.new_password):
        raise HTTPException(400, problem)
    with session() as s:
        row = s.get(User, u.id)
        if not verify_password(body.current_password, row.password_hash):
            raise HTTPException(400, "Your current password is incorrect.")
        if verify_password(body.new_password, row.password_hash):
            raise HTTPException(400, "Choose a password different from the current one.")
        row.password_hash, row.must_change_password = hash_password(body.new_password), False
        out = public(row)
    end_all_sessions(u.id)                      # sign out everywhere else, then keep this browser signed in
    _set_cookie(response, start_session(u.id, request.client.host if request.client else None, request.headers.get("user-agent")))
    audit.log("password_changed", actor=u.email)
    return {"user": out}
