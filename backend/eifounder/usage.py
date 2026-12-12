from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, text, union_all, update
from sqlalchemy.orm import Session

from .config import settings
from .founder.models import Generation
from .research.models import Investigation
from .security import now

BUDGET_LOCK = 476321907


def estimate(input_tokens: int, output_tokens: int, input_price: int, output_price: int) -> int:
    return (input_tokens * input_price + output_tokens * output_price + 999_999) // 1_000_000


def lock_usage(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BUDGET_LOCK})


def utc_day(timestamp: datetime) -> datetime:
    return timestamp.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def recover_research(db: Session, business_id: UUID | None = None) -> None:
    timestamp = now()
    statement = update(Investigation).where(
        Investigation.mode != "manual",
        Investigation.status.in_(["pending", "running"]),
        Investigation.deadline <= timestamp,
    )
    if business_id:
        statement = statement.where(Investigation.business_id == business_id)
    db.execute(statement.values(status="interrupted", finished_at=timestamp))


def ledger():
    def columns(record):
        return select(
            record.business_id,
            record.owner_id,
            record.created_at,
            record.finished_at,
            record.status,
            record.mode,
            func.coalesce(record.estimated_microusd, record.reserved_microusd).label("cost"),
        )

    return union_all(
        columns(Generation), columns(Investigation).where(Investigation.mode != "manual")
    ).subquery()


def daily_totals(db: Session, owner_id: UUID, business_id: UUID) -> dict:
    entry = ledger().c
    day = utc_day(now())
    billable_day = (
        (entry.created_at >= day)
        | (entry.finished_at >= day)
        | entry.status.in_(["pending", "running"])
    )
    total, business = db.execute(
        select(
            func.coalesce(func.sum(entry.cost), 0),
            func.coalesce(func.sum(entry.cost).filter(entry.business_id == business_id), 0),
        ).where(entry.mode == "openai", entry.owner_id == owner_id, billable_day)
    ).one()
    return {
        "business_microusd": int(business),
        "account_microusd": int(total),
        "business_limit_microusd": settings.founder_business_daily_budget_microusd,
        "account_limit_microusd": settings.founder_account_daily_budget_microusd,
    }


def reserve(
    db: Session,
    business_id: UUID,
    owner_id: UUID,
    mode: str,
    amount: int,
    timestamp: datetime,
) -> None:
    # Both engines use this transaction-scoped lock before checking or writing any reservation.
    lock_usage(db)
    recover_research(db)
    rows = ledger()
    entry = rows.c
    active = entry.status.in_(["pending", "running"])
    owner = entry.owner_id == owner_id
    business = entry.business_id == business_id
    daily = entry.created_at >= utc_day(timestamp)
    total_active, account_active, business_active = db.execute(
        select(func.count(), func.count().filter(owner), func.count().filter(business))
        .select_from(rows)
        .where(active)
    ).one()
    if (
        total_active >= settings.founder_global_concurrency
        or account_active >= settings.founder_account_concurrency
        or business_active >= settings.founder_business_concurrency
    ):
        raise HTTPException(429, detail="generation_busy")

    requests = select(func.count()).select_from(rows)
    minute = entry.created_at >= timestamp - timedelta(minutes=1)
    if db.scalar(requests.where(owner, minute)) >= settings.founder_account_minute_requests:
        raise HTTPException(429, detail="generation_rate_limited")
    for scope, cap in (
        (owner, settings.founder_account_daily_requests),
        (business, settings.founder_business_daily_requests),
    ):
        if db.scalar(requests.where(scope, daily)) >= cap:
            raise HTTPException(429, detail="generation_rate_limited")

    if mode == "openai":
        paid = select(func.coalesce(func.sum(entry.cost), 0)).where(
            entry.mode == mode, daily | active | (entry.finished_at >= utc_day(timestamp))
        )
        for scope, cap in (
            (text("true"), settings.founder_global_daily_budget_microusd),
            (owner, settings.founder_account_daily_budget_microusd),
            (business, settings.founder_business_daily_budget_microusd),
        ):
            if amount <= 0 or db.scalar(paid.where(scope)) + amount > cap:
                raise HTTPException(429, detail="budget_exceeded")
