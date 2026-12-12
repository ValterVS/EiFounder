from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Business, User
from ..security import now
from .context import PreparedContext, prepare
from .contracts import TurnInput
from .engine import PROMPT_VERSION, Completion, ProviderSelection, text_selection
from .models import Conversation, Generation, Message, Nature, Proposal, Topic

BUDGET_LOCK = 476321907
MAX_OUTPUT_BYTES = 48 * 1024


def estimate(input_tokens: int, output_tokens: int, input_price: int, output_price: int) -> int:
    return (input_tokens * input_price + output_tokens * output_price + 999_999) // 1_000_000


def charged_amount():
    return func.coalesce(Generation.estimated_microusd, Generation.reserved_microusd)


def utc_day(timestamp: datetime) -> datetime:
    return timestamp.replace(hour=0, minute=0, second=0, microsecond=0)


def recover_expired(db: Session, conversation_id: UUID | None = None) -> None:
    timestamp = now()
    statement = update(Generation).where(
        Generation.status == "running", Generation.deadline <= timestamp
    )
    if conversation_id:
        statement = statement.where(Generation.conversation_id == conversation_id)
    message_ids = list(
        db.scalars(
            statement.values(
                status="interrupted", error_code="generation_interrupted", finished_at=timestamp
            ).returning(Generation.assistant_message_id)
        )
    )
    if message_ids:
        db.execute(update(Message).where(Message.id.in_(message_ids)).values(status="interrupted"))


def reserve(
    db: Session, business_id: UUID, owner_id: UUID, mode: str, amount: int, timestamp: datetime
) -> None:
    today = utc_day(timestamp)
    running = Generation.status == "running"
    owner = Generation.owner_id == owner_id
    business = Generation.business_id == business_id
    total_active, account_active, business_active = db.execute(
        select(func.count(), func.count().filter(owner), func.count().filter(business))
        .select_from(Generation)
        .where(running)
    ).one()
    if (
        total_active >= settings.founder_global_concurrency
        or account_active >= settings.founder_account_concurrency
        or business_active >= settings.founder_business_concurrency
    ):
        raise HTTPException(429, detail="generation_busy")
    recent = select(func.count()).select_from(Generation)
    count = db.scalar(
        recent.where(owner, Generation.created_at >= timestamp - timedelta(minutes=1))
    )
    if count >= settings.founder_account_minute_requests:
        raise HTTPException(429, detail="generation_rate_limited")
    daily = Generation.created_at >= today
    for scope, cap in (
        (owner, settings.founder_account_daily_requests),
        (business, settings.founder_business_daily_requests),
    ):
        if db.scalar(recent.where(scope, daily)) >= cap:
            raise HTTPException(429, detail="generation_rate_limited")
    if mode == "openai":
        # Include active calls across midnight until their reservation is reconciled.
        paid = select(func.coalesce(func.sum(charged_amount()), 0)).where(
            Generation.mode == "openai", daily | running
        )
        for scope, cap in (
            (text("true"), settings.founder_global_daily_budget_microusd),
            (owner, settings.founder_account_daily_budget_microusd),
            (business, settings.founder_business_daily_budget_microusd),
        ):
            if db.scalar(paid.where(scope)) + amount > cap:
                raise HTTPException(429, detail="budget_exceeded")


@dataclass
class Admission:
    run_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    selection: ProviderSelection
    prepared: PreparedContext | None
    status: str

    def payload(self) -> dict:
        return {
            "generation_id": str(self.run_id),
            "user_message_id": str(self.user_message_id),
            "assistant_message_id": str(self.assistant_message_id),
            "status": self.status,
            "replayed": self.prepared is None,
        }


def retry_message(db: Session, conversation_id: UUID, retry_id: UUID) -> Message:
    previous = db.scalar(
        select(Generation).where(
            Generation.id == retry_id, Generation.conversation_id == conversation_id
        )
    )
    if previous is None:
        raise HTTPException(404, detail="generation_not_found")
    latest = db.scalar(
        select(Generation.id)
        .join(Message, Message.id == Generation.assistant_message_id)
        .where(Generation.conversation_id == conversation_id)
        .order_by(Message.position.desc())
        .limit(1)
    )
    if previous.status not in {"failed", "interrupted"} or latest != previous.id:
        raise HTTPException(409, detail="retry_conflict")
    return db.get(Message, previous.user_message_id)


def admit(
    db: Session, business: Business, conversation: Conversation, user: User, payload: TurnInput
) -> Admission:
    # All quotas and the idempotency check share a short, transaction-scoped lock.
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BUDGET_LOCK})
    recover_expired(db)
    existing = db.scalar(
        select(Generation).where(
            Generation.conversation_id == conversation.id,
            Generation.request_id == payload.request_id,
        )
    )
    if existing:
        original = db.get(Message, existing.user_message_id)
        if payload.retry_of != existing.retry_of_id or (
            payload.content is not None and payload.content != original.content
        ):
            raise HTTPException(409, detail="request_conflict")
        result = Admission(
            existing.id,
            existing.user_message_id,
            existing.assistant_message_id,
            ProviderSelection(existing.mode, existing.model),
            None,
            existing.status,
        )
        db.commit()
        return result
    if business.archived_at:
        raise HTTPException(409, detail="business_archived")
    selection = text_selection(settings)
    if selection is None:
        raise HTTPException(503, detail="intelligence_disabled")
    if db.scalar(
        select(Generation.id).where(
            Generation.conversation_id == conversation.id, Generation.status == "running"
        )
    ):
        raise HTTPException(409, detail="generation_busy")

    source = retry_message(db, conversation.id, payload.retry_of) if payload.retry_of else None
    content = source.content if source else payload.content
    if len(content) > settings.founder_message_limit:
        raise HTTPException(422, detail="message_too_long")
    prepared = prepare(
        db,
        business,
        conversation.id,
        content,
        user.locale,
        selection.model,
        settings.founder_context_limit,
        settings.founder_output_tokens,
        omit_message_id=source.id if source else None,
    )
    if prepared is None:
        raise HTTPException(422, detail="context_limit")

    paid = selection.mode == "openai"
    input_price = settings.founder_input_price_microusd_per_million if paid else 0
    output_price = settings.founder_output_price_microusd_per_million if paid else 0
    reservation = estimate(
        prepared.input_tokens_bound, settings.founder_output_tokens, input_price, output_price
    )
    timestamp = now()
    reserve(db, business.id, user.id, selection.mode, reservation, timestamp)
    position = db.scalar(
        select(func.coalesce(func.max(Message.position), 0)).where(
            Message.conversation_id == conversation.id
        )
    )
    if source is None:
        position += 1
        source = Message(
            conversation_id=conversation.id,
            position=position,
            role="user",
            status="completed",
            content=content,
        )
    assistant = Message(
        conversation_id=conversation.id,
        position=position + 1,
        role="assistant",
        status="running",
    )
    db.add_all([source, assistant])
    db.flush()
    generation = Generation(
        request_id=payload.request_id,
        retry_of_id=payload.retry_of,
        conversation_id=conversation.id,
        owner_id=user.id,
        business_id=business.id,
        user_message_id=source.id,
        assistant_message_id=assistant.id,
        status="running",
        mode=selection.mode,
        model=selection.model,
        context_version=PROMPT_VERSION,
        estimated_input_limit=prepared.input_tokens_bound,
        output_limit=settings.founder_output_tokens,
        reserved_microusd=reservation,
        input_price=input_price,
        output_price=output_price,
        price_date=settings.founder_price_date.isoformat() if paid else None,
        deadline=timestamp + timedelta(seconds=settings.founder_timeout_seconds + 15),
    )
    db.add(generation)
    conversation.updated_at = timestamp
    db.flush()
    result = Admission(
        generation.id, source.id, assistant.id, selection, prepared, generation.status
    )
    db.commit()
    return result


def persist_candidates(
    db: Session, run: Generation, prepared: PreparedContext, completion: Completion
) -> None:
    targets = set()
    proposals = []
    for candidate in completion.candidates:
        target = prepared.knowledge.get(candidate.target_id)
        decision = prepared.knowledge.get(candidate.decision_id)
        if candidate.target_id and (
            not target or target[1] != candidate.topic or candidate.target_id in targets
        ):
            return
        if candidate.decision_id and (
            not decision
            or decision[1:] != (Topic.DECISION, Nature.DECISION)
            or candidate.decision_id == candidate.target_id
            or candidate.topic == Topic.DECISION
        ):
            return
        if candidate.target_id:
            targets.add(candidate.target_id)
        proposals.append(
            Proposal(
                generation_id=run.id,
                topic=candidate.topic,
                nature=candidate.nature,
                title=candidate.title,
                content=candidate.content,
                target_id=candidate.target_id,
                target_version=target[0] if target else None,
                decision_id=candidate.decision_id,
                decision_version=decision[0] if decision else None,
            )
        )
    db.add_all(proposals)
