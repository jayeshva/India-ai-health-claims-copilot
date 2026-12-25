"""User administration (admins only): create, change role, block / unblock, reset password."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from ..core import audit
from ..core.auth import ROLES, end_all_sessions, hash_password, new_id, password_problem, public, require_admin, temp_password
from ..db import session
from ..models import AuthSession, User
from .auth import switch_into

router = APIRouter(prefix="/api/users", tags=["users"])


def _active_admins(s) -> int:
    return s.execute(select(func.count(User.id)).where(User.role == "admin", User.status == "active")).scalar() or 0


@router.get("")
def list_users(admin: User = Depends(require_admin)):
    with session() as s:
        users = s.execute(select(User).order_by(User.role, User.name)).scalars().all()
        live = dict(s.execute(select(AuthSession.user_id, func.count()).group_by(AuthSession.user_id)).all())
        return {"users": [{**public(u), "sessions": live.get(u.id, 0)} for u in users], "me": admin.id}


class UserIn(BaseModel):
    email: str
    name: str
    role: str = "officer"
    password: str | None = None        # empty: generate a temporary one, shown once


@router.post("")
def create_user(body: UserIn, admin: User = Depends(require_admin)):
    email, name = body.email.strip().lower(), body.name.strip()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(400, "Enter a valid email address.")
    if not name:
        raise HTTPException(400, "Enter the person's name.")
    if body.role not in ROLES:
        raise HTTPException(400, "Role must be admin or officer.")
    pw = body.password or temp_password()
    if body.password and (problem := password_problem(pw)):
        raise HTTPException(400, problem)
    with session() as s:
        if s.execute(select(User).where(User.email == email)).scalar_one_or_none():
            raise HTTPException(409, "A user with this email already exists.")
        u = User(id=new_id(), email=email, name=name, role=body.role, password_hash=hash_password(pw), must_change_password=True,
                 created_by=admin.email)
        s.add(u)
        s.flush()
        out = public(u)
    audit.log("user_created", actor=admin.email, detail={"user": email, "role": body.role})
    return {"user": out, "temporary_password": None if body.password else pw}


class UserPatch(BaseModel):
    name: str | None = None
    role: str | None = None
    status: str | None = None          # active | blocked


@router.patch("/{uid}")
def update_user(uid: str, body: UserPatch, admin: User = Depends(require_admin)):
    with session() as s:
        u = s.get(User, uid)
        if not u:
            raise HTTPException(404, "User not found.")
        changes = {}
        if body.role is not None and body.role != u.role:
            if body.role not in ROLES:
                raise HTTPException(400, "Role must be admin or officer.")
            if u.id == admin.id:
                raise HTTPException(400, "You cannot change your own role.")
            if u.role == "admin" and u.status == "active" and _active_admins(s) <= 1:
                raise HTTPException(400, "At least one active administrator is required.")
            changes["role"], u.role = [u.role, body.role], body.role
        if body.status is not None and body.status != u.status:
            if body.status not in ("active", "blocked"):
                raise HTTPException(400, "Status must be active or blocked.")
            if u.id == admin.id:
                raise HTTPException(400, "You cannot block yourself.")
            if body.status == "blocked" and u.role == "admin" and _active_admins(s) <= 1:
                raise HTTPException(400, "At least one active administrator is required.")
            changes["status"], u.status = [u.status, body.status], body.status
            if body.status == "active":
                u.failed_logins, u.locked_until = 0, None
        if body.name is not None and body.name.strip() and body.name.strip() != u.name:
            changes["name"], u.name = [u.name, body.name.strip()], body.name.strip()
        out, email = public(u), u.email
    if changes.get("status", [None, None])[1] == "blocked" or "role" in changes:
        end_all_sessions(uid)            # takes effect immediately
    if changes:
        action = {"blocked": "user_blocked", "active": "user_unblocked"}.get((changes.get("status") or [None, None])[1], "user_updated")
        audit.log(action, actor=admin.email, detail={"user": email, **changes})
    return {"user": out}


@router.post("/{uid}/reset-password")
def reset_password(uid: str, admin: User = Depends(require_admin)):
    pw = temp_password()
    with session() as s:
        u = s.get(User, uid)
        if not u:
            raise HTTPException(404, "User not found.")
        u.password_hash, u.must_change_password, u.failed_logins, u.locked_until = hash_password(pw), True, 0, None
        email = u.email
    end_all_sessions(uid)
    audit.log("user_password_reset", actor=admin.email, detail={"user": email})
    return {"temporary_password": pw}


@router.post("/{uid}/switch")
def switch_to_user(uid: str, request: Request, response: Response, admin: User = Depends(require_admin)):
    """Switch into a claims officer's account to see and do exactly what they can; return from the banner."""
    return switch_into(uid, admin, request, response)
