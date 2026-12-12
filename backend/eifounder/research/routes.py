from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException
from sqlalchemy import func, select

from ..businesses import owned_business
from ..config import settings
from ..db import DB
from ..founder.models import Conversation, Generation, Knowledge, KnowledgeVersion, Message, Topic
from ..founder.runs import recover_expired
from ..security import CurrentUser, now
from ..usage import daily_totals, lock_usage, recover_research, reserve
from .access import knowledge_for, scoped, serialize, verify_ids, writable
from .contracts import (
    CloseInvestigation,
    EvidenceInput,
    EvidenceReview,
    InvestigationInput,
    SourceInput,
)
from .engine import run_simulation
from .models import Evidence, EvidenceSource, Hypothesis, HypothesisEvidence, Investigation, Source
from .validation import add_change

router = APIRouter(prefix="/businesses/{business_id}/research")
SCOPE = (
    "question segment region audience objective restrictions "
    "knowledge_id message_id previous_id mode"
)
RUN = (
    "id " + SCOPE + " simulated status summary limitations created_at finished_at input_tokens "
    "output_tokens queries tool_calls reserved_microusd estimated_microusd"
)
SOURCE = (
    "id investigation_id url title publisher published_on accessed_on "
    "source_type method limitations"
)
EVIDENCE = (
    "id investigation_id claim category nature stance context limitations excerpt methodology "
    "region unit observed_on review review_notes reviewed_at decision_id"
)


def test_enabled() -> bool:
    return settings.research_allow_test_provider and not settings.research_allow_external


def source_ids_for(db: DB, evidence_id: UUID) -> list[UUID]:
    return list(
        db.scalars(
            select(EvidenceSource.source_id).where(EvidenceSource.evidence_id == evidence_id)
        )
    )


def evidence_info(db: DB, record: Evidence) -> dict:
    return {**serialize(record, EVIDENCE), "source_ids": source_ids_for(db, record.id)}


@router.get("")
def dashboard(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    business = owned_business(db, user.id, business_id)
    recover_research(db, business_id)
    db.commit()
    rows = db.scalars(
        select(Investigation)
        .where(Investigation.business_id == business_id)
        .order_by(Investigation.created_at.desc(), Investigation.id)
        .limit(150)
    )
    candidates = db.scalars(
        select(Knowledge)
        .where(
            Knowledge.business_id == business_id,
            Knowledge.simulated.is_(False),
            Knowledge.topic.in_(
                [Topic.QUESTION, Topic.HYPOTHESIS, Topic.OPPORTUNITY, Topic.DECISION]
            ),
        )
        .order_by(Knowledge.updated_at.desc())
        .limit(50)
    )
    return {
        "investigations": [serialize(row, RUN) for row in rows],
        "archived": business.archived_at is not None,
        "test_available": test_enabled(),
        "external": "safety_blocked",
        "suggestions": [serialize(row, "id title content topic") for row in candidates],
        "usage": daily_totals(db, user.id, business_id),
    }


def check_scope(db: DB, business_id: UUID, payload: InvestigationInput):
    for model, identifier in (
        (Knowledge, payload.knowledge_id),
        (Investigation, payload.previous_id),
    ):
        if identifier:
            record = scoped(db, model, business_id, identifier)
            if payload.mode != "test" and (
                getattr(record, "simulated", False) or getattr(record, "mode", None) == "test"
            ):
                raise HTTPException(422, detail="research_test_source")
    if payload.message_id:
        message = db.scalar(
            select(Message.id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Message.id == payload.message_id, Conversation.business_id == business_id)
        )
        if message is None:
            raise HTTPException(404, detail="research_record_not_found")
        if payload.mode != "test" and simulated_answer(db, message):
            raise HTTPException(422, detail="research_test_source")


@router.post("/investigations", status_code=201)
def start(
    business_id: UUID,
    payload: InvestigationInput,
    background: BackgroundTasks,
    db: DB,
    user: CurrentUser,
) -> dict:
    writable(db, user, business_id)
    if payload.mode == "openai":
        # Search fan-out and provider-added context do not have a verified billable ceiling.
        raise HTTPException(503, detail="research_safety_blocked")
    if payload.mode == "test" and not test_enabled():
        raise HTTPException(503, detail="research_test_disabled")
    existing = db.scalar(
        select(Investigation).where(
            Investigation.business_id == business_id, Investigation.request_id == payload.request_id
        )
    )
    if existing:
        if serialize(existing, SCOPE) != payload.model_dump(exclude={"request_id"}):
            raise HTTPException(409, detail="request_conflict")
        return serialize(existing, RUN)

    check_scope(db, business_id, payload)
    count = db.scalar(
        select(func.count())
        .select_from(Investigation)
        .where(Investigation.business_id == business_id)
    )
    if count >= 150:
        raise HTTPException(409, detail="research_capacity")
    deadline = None
    if payload.mode == "test":
        lock_usage(db)
        recover_expired(db)
        recover_research(db, business_id)
        if db.scalar(
            select(Investigation.id).where(
                Investigation.business_id == business_id,
                Investigation.mode != "manual",
                Investigation.status.in_(["pending", "running"]),
            )
        ):
            raise HTTPException(409, detail="generation_busy")
        timestamp = now()
        reserve(db, business_id, user.id, "test", 0, timestamp)
        deadline = timestamp + timedelta(seconds=settings.research_timeout_seconds)
    row = Investigation(
        **payload.model_dump(),
        business_id=business_id,
        owner_id=user.id,
        simulated=payload.mode == "test",
        status="pending",
        deadline=deadline,
    )
    db.add(row)
    db.commit()
    if payload.mode == "test":
        background.add_task(run_simulation, row.id, user.locale)
    return serialize(row, RUN)


@router.get("/investigations/{investigation_id}")
def detail(business_id: UUID, investigation_id: UUID, db: DB, user: CurrentUser) -> dict:
    owned_business(db, user.id, business_id)
    recover_research(db, business_id)
    db.commit()
    row = scoped(db, Investigation, business_id, investigation_id)
    sources = db.scalars(
        select(Source)
        .where(Source.investigation_id == row.id, Source.business_id == business_id)
        .order_by(Source.created_at, Source.id)
    )
    findings = db.scalars(
        select(Evidence)
        .where(Evidence.investigation_id == row.id, Evidence.business_id == business_id)
        .order_by(Evidence.created_at, Evidence.id)
    ).all()
    return {
        **serialize(row, RUN),
        "sources": [serialize(source, SOURCE) for source in sources],
        "evidence": [evidence_info(db, item) for item in findings],
    }


@router.post("/investigations/{investigation_id}/cancel")
def cancel(business_id: UUID, investigation_id: UUID, db: DB, user: CurrentUser) -> dict:
    writable(db, user, business_id)
    scoped(db, Investigation, business_id, investigation_id)
    row = db.get(Investigation, investigation_id, with_for_update=True)
    if row.status in {"pending", "running"}:
        row.status, row.finished_at = "interrupted", now()
        db.commit()
    return serialize(row, RUN)


@router.post("/investigations/{investigation_id}/finish")
def finish(
    business_id: UUID,
    investigation_id: UUID,
    payload: CloseInvestigation,
    db: DB,
    user: CurrentUser,
) -> dict:
    writable(db, user, business_id)
    row = editable_investigation(db, business_id, investigation_id)
    has_review = db.scalar(
        select(Evidence.id)
        .where(Evidence.investigation_id == row.id, Evidence.review == "accepted")
        .limit(1)
    )
    row.status = "completed" if has_review else "partial"
    row.summary, row.limitations, row.finished_at = payload.summary, payload.limitations, now()
    db.commit()
    return serialize(row, RUN)


def editable_investigation(db: DB, business_id: UUID, identifier: UUID) -> Investigation:
    row = scoped(db, Investigation, business_id, identifier)
    if row.mode != "manual" or row.status != "pending":
        raise HTTPException(409, detail="research_closed")
    return row


@router.post("/investigations/{investigation_id}/sources", status_code=201)
def add_source(
    business_id: UUID, investigation_id: UUID, payload: SourceInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    editable_investigation(db, business_id, investigation_id)
    existing = db.scalar(
        select(Source).where(Source.investigation_id == investigation_id, Source.url == payload.url)
    )
    if existing:
        if serialize(existing, " ".join(payload.model_dump())) != payload.model_dump():
            raise HTTPException(409, detail="duplicate_source")
        return serialize(existing, SOURCE)
    count = db.scalar(
        select(func.count()).select_from(Source).where(Source.investigation_id == investigation_id)
    )
    if count >= 80:
        raise HTTPException(409, detail="research_capacity")
    row = Source(
        business_id=business_id,
        investigation_id=investigation_id,
        method="manual",
        **payload.model_dump(),
    )
    db.add(row)
    db.commit()
    return serialize(row, SOURCE)


@router.post("/investigations/{investigation_id}/evidence", status_code=201)
def add_evidence(
    business_id: UUID, investigation_id: UUID, payload: EvidenceInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    editable_investigation(db, business_id, investigation_id)
    sources = verify_ids(db, Source, business_id, payload.source_ids)
    if any(item.investigation_id != investigation_id for item in sources):
        raise HTTPException(404, detail="research_record_not_found")
    if payload.decision_id:
        knowledge_for(db, business_id, payload.decision_id, Topic.DECISION)
    count = db.scalar(
        select(func.count())
        .select_from(Evidence)
        .where(Evidence.investigation_id == investigation_id)
    )
    if count >= 80:
        raise HTTPException(409, detail="research_capacity")
    row = Evidence(
        business_id=business_id,
        investigation_id=investigation_id,
        **payload.model_dump(exclude={"source_ids"}),
    )
    db.add(row)
    db.flush()
    db.add_all([EvidenceSource(evidence_id=row.id, source_id=source.id) for source in sources])
    db.commit()
    return evidence_info(db, row)


@router.post("/evidence/{evidence_id}/review")
def review_evidence(
    business_id: UUID, evidence_id: UUID, payload: EvidenceReview, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    row = scoped(db, Evidence, business_id, evidence_id)
    if row.review != "pending":
        if (row.review, row.review_notes) == (payload.review, payload.review_notes):
            return evidence_info(db, row)
        raise HTTPException(409, detail="research_review_conflict")
    row.review, row.review_notes, row.reviewed_at = payload.review, payload.review_notes, now()
    investigation = db.get(Investigation, row.investigation_id)
    if (
        row.decision_id
        and row.stance == "challenges"
        and row.review == "accepted"
        and investigation.mode != "test"
        and not investigation.simulated
    ):
        decision = knowledge_for(db, business_id, row.decision_id, Topic.DECISION)
        previous = db.get(KnowledgeVersion, (decision.id, decision.version))
        decision.needs_review = True
        decision.version += 1
        decision.updated_at = now()
        db.add(
            KnowledgeVersion(
                knowledge_id=decision.id,
                version=decision.version,
                topic=decision.topic,
                nature=decision.nature,
                title=decision.title,
                content=decision.content,
                origin=decision.origin,
                source_message_id=previous.source_message_id if previous else None,
            )
        )
    if (
        row.stance == "challenges"
        and row.review == "accepted"
        and not investigation.simulated
        and investigation.mode != "test"
    ):
        for hypothesis in db.scalars(
            select(Hypothesis)
            .join(HypothesisEvidence)
            .where(
                HypothesisEvidence.evidence_id == row.id,
                Hypothesis.business_id == business_id,
                Hypothesis.state == "validated",
            )
        ):
            hypothesis.state = "inconclusive"
            hypothesis.version += 1
            knowledge = db.get(Knowledge, hypothesis.knowledge_id)
            add_change(db, hypothesis, knowledge.content, user.id)
    db.commit()
    return evidence_info(db, row)


@router.get("/evidence/{evidence_id}")
def get_evidence(business_id: UUID, evidence_id: UUID, db: DB, user: CurrentUser) -> dict:
    owned_business(db, user.id, business_id)
    return evidence_info(db, scoped(db, Evidence, business_id, evidence_id))


def simulated_answer(db: DB, message_id: UUID) -> bool:
    return (
        db.scalar(
            select(Generation.id).where(
                Generation.assistant_message_id == message_id, Generation.mode == "test"
            )
        )
        is not None
    )


@router.get("/messages/{message_id}/scope")
def seed_from_conversation(business_id: UUID, message_id: UUID, db: DB, user: CurrentUser) -> dict:
    owned_business(db, user.id, business_id)
    row = db.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.id == message_id,
            Conversation.business_id == business_id,
            Message.status == "completed",
        )
    )
    if row is None:
        raise HTTPException(404, detail="research_record_not_found")
    if simulated_answer(db, row.id):
        raise HTTPException(422, detail="research_test_source")
    return {"question": row.content.strip()[:700]}
