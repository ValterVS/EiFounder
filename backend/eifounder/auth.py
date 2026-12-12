from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from .config import SESSION_COOKIE, settings
from .contracts import Account, Login, Preferences, Reauthenticate, Registration
from .db import DB
from .models import SessionRecord, User
from .security import (
    CurrentUser,
    SessionCookie,
    charge_attempt,
    dummy_hash,
    password_hasher,
    start_session,
    token_digest,
    verify_password,
)

router = APIRouter(prefix="/auth")


@router.post("/register", status_code=201)
def register(
    payload: Registration, response: Response, db: DB, previous: SessionCookie = None
) -> Account:
    charge_attempt(db, payload.email, "register")
    user = User(
        email=payload.email,
        password_hash=password_hasher.hash(payload.password),
        locale=payload.locale,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="registration_unavailable") from None
    start_session(db, response, user, previous)
    return Account.model_validate(user)


@router.post("/login")
def login(payload: Login, response: Response, db: DB, previous: SessionCookie = None) -> Account:
    charge_attempt(db, payload.email, "login")
    user = db.scalar(select(User).where(User.email == payload.email))
    stored_hash = user.password_hash if user else dummy_hash
    if not verify_password(stored_hash, payload.password) or not user:
        raise HTTPException(401, detail="invalid_credentials")
    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = password_hasher.hash(payload.password)
    start_session(db, response, user, previous)
    return Account.model_validate(user)


@router.post("/logout", status_code=204)
def logout(response: Response, db: DB, token: SessionCookie = None) -> None:
    key = token_digest(token)
    if key:
        db.execute(delete(SessionRecord).where(SessionRecord.token_hash == key))
        db.commit()
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=settings.cookie_secure, samesite="lax", path="/"
    )


@router.get("/me")
def account(user: CurrentUser) -> Account:
    return Account.model_validate(user)


@router.patch("/preferences")
def preferences(payload: Preferences, user: CurrentUser, db: DB) -> Account:
    user.locale = payload.locale
    db.commit()
    return Account.model_validate(user)


@router.post("/logout-all", status_code=204)
def revoke_sessions(payload: Reauthenticate, response: Response, db: DB, user: CurrentUser):
    charge_attempt(db, user.email, "revoke")
    if not verify_password(user.password_hash, payload.password):
        raise HTTPException(401, detail="invalid_credentials")
    db.execute(delete(SessionRecord).where(SessionRecord.user_id == user.id))
    db.commit()
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=settings.cookie_secure, samesite="lax", path="/"
    )
