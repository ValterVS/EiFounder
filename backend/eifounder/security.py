import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Cookie, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from .config import SESSION_COOKIE, settings
from .db import DB
from .models import AuthAttempt, SessionRecord, User

password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
dummy_hash = password_hasher.hash(secrets.token_urlsafe(32))


def now() -> datetime:
    return datetime.now(UTC)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def verify_password(stored: str, password: str) -> bool:
    try:
        return password_hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def token_digest(raw: str | None) -> str | None:
    if raw and len(raw) == 43 and raw.isascii():
        return digest(raw)
    return None


def current_user(db: DB, token: SessionCookie = None) -> User:
    key = token_digest(token)
    user = (
        db.scalar(
            select(User)
            .join(SessionRecord)
            .where(SessionRecord.token_hash == key, SessionRecord.expires_at > now())
        )
        if key
        else None
    )
    if user is None:
        raise HTTPException(401, detail="unauthenticated")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def start_session(db: DB, response: Response, user: User, previous: str | None) -> None:
    raw = secrets.token_urlsafe(32)
    lifetime = timedelta(hours=settings.session_hours)
    key = token_digest(previous)
    db.execute(delete(SessionRecord).where(SessionRecord.expires_at <= now()))
    if key:
        db.execute(delete(SessionRecord).where(SessionRecord.token_hash == key))
    db.add(SessionRecord(token_hash=digest(raw), user_id=user.id, expires_at=now() + lifetime))
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        raw,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def charge_attempt(db: DB, email: str, purpose: str) -> None:
    timestamp = now()
    # Persist quotas across API restarts and serialize concurrent increments in PostgreSQL.
    db.execute(delete(AuthAttempt).where(AuthAttempt.expires_at <= timestamp))
    limited = False
    for key, limit in ((f"global:{purpose}", 300), (f"{purpose}:{email}", 8)):
        bucket = digest(key)
        statement = insert(AuthAttempt).values(
            bucket=bucket, count=1, expires_at=timestamp + timedelta(minutes=15)
        )
        statement = statement.on_conflict_do_update(
            index_elements=[AuthAttempt.bucket],
            set_={"count": AuthAttempt.count + 1},
            where=AuthAttempt.count < limit,
        ).returning(AuthAttempt.count)
        if db.scalar(statement) is None:
            limited = True
            break
    db.commit()
    if limited:
        raise HTTPException(429, detail="try_later")
