from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..businesses import owned_business
from ..config import settings
from ..db import DB
from ..release.pilot import pilot_active
from ..research.models import Evidence, Hypothesis, Investigation, ProposalEvidence, Risk
from ..security import CurrentUser, now
from ..usage import daily_totals
from .contracts import (
    ConversationHistory,
    ConversationInfo,
    ConversationInput,
    KnowledgeInfo,
    MessageInfo,
    ProposalInfo,
    Review,
    TurnInput,
)
from .engine import text_selection
from .models import Conversation, Generation, Knowledge, KnowledgeVersion, Message, Proposal, Topic
from .runs import admit, recover_expired
from .stream import GenerationResponse

router = APIRouter(prefix="/businesses/{business_id}/founder")


def conversation_for(db: Session, business_id: UUID, conversation_id: UUID) -> Conversation:
    record = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.business_id == business_id
        )
    )
    if record is None:
        raise HTTPException(404, detail="conversation_not_found")
    return record


def writable(business) -> None:
    if business.archived_at:
        raise HTTPException(409, detail="business_archived")


@router.get("/status")
def capability(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    business = owned_business(db, user.id, business_id)
    selection = text_selection(settings)
    if (
        selection
        and selection.mode == "openai"
        and (business.demo_only or settings.release_environment == "staging")
        and (
            not business.demo_only
            or business.id != settings.founder_pilot_business_id
            or not pilot_active()
            or db.scalar(
                select(Generation.id)
                .where(Generation.business_id == business.id, Generation.mode == "openai")
                .limit(1)
            )
        )
    ):
        selection = None
    return {
        "text": selection.mode if selection else "disabled",
        "voice": "safety_blocked" if settings.founder_allow_external_voice else "disabled",
        "message_limit": settings.founder_message_limit,
        "archived": business.archived_at is not None,
    }


@router.get("/conversations")
def conversations(business_id: UUID, db: DB, user: CurrentUser) -> list[ConversationInfo]:
    owned_business(db, user.id, business_id)
    rows = db.scalars(
        select(Conversation)
        .where(Conversation.business_id == business_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(200)
    )
    return [ConversationInfo.model_validate(row) for row in rows]


@router.post("/conversations", status_code=201)
def create(
    business_id: UUID, payload: ConversationInput, db: DB, user: CurrentUser
) -> ConversationInfo:
    writable(owned_business(db, user.id, business_id, write=True))
    count = db.scalar(
        select(func.count())
        .select_from(Conversation)
        .where(Conversation.business_id == business_id)
    )
    if count >= 200:
        raise HTTPException(409, detail="conversation_limit")
    row = Conversation(business_id=business_id, title=payload.title)
    db.add(row)
    db.commit()
    return ConversationInfo.model_validate(row)


@router.patch("/conversations/{conversation_id}")
def rename(
    business_id: UUID, conversation_id: UUID, payload: ConversationInput, db: DB, user: CurrentUser
) -> ConversationInfo:
    writable(owned_business(db, user.id, business_id, write=True))
    row = conversation_for(db, business_id, conversation_id)
    row.title, row.updated_at = payload.title, now()
    db.commit()
    return ConversationInfo.model_validate(row)


@router.get("/conversations/{conversation_id}")
def history(
    business_id: UUID,
    conversation_id: UUID,
    db: DB,
    user: CurrentUser,
    before: Annotated[int | None, Query(gt=0)] = None,
) -> ConversationHistory:
    owned_business(db, user.id, business_id)
    conversation_for(db, business_id, conversation_id)
    recover_expired(db, conversation_id)
    db.commit()
    query = select(Message).where(Message.conversation_id == conversation_id)
    if before is not None:
        query = query.where(Message.position < before)
    rows = db.scalars(query.order_by(Message.position.desc()).limit(61)).all()
    rows = list(reversed(rows[:60]))
    runs = db.scalars(
        select(Generation).where(
            Generation.conversation_id == conversation_id,
            Generation.assistant_message_id.in_([row.id for row in rows]),
        )
    ).all()
    by_message = {run.assistant_message_id: run for run in runs}
    by_run = {run.id: run for run in runs}
    proposals = db.scalars(
        select(Proposal)
        .where(Proposal.generation_id.in_(list(by_run)))
        .order_by(Proposal.created_at, Proposal.id)
    )
    return ConversationHistory(
        messages=[
            MessageInfo.model_validate(row).model_copy(
                update={"generation_id": by_message[row.id].id if row.id in by_message else None}
            )
            for row in rows
        ],
        proposals=[proposal_info(db, row, by_run[row.generation_id]) for row in proposals],
        has_previous=len(rows) == 60 and rows[0].position > 1,
    )


@router.post("/conversations/{conversation_id}/turns", response_model=None)
def turn(
    business_id: UUID, conversation_id: UUID, payload: TurnInput, db: DB, user: CurrentUser
) -> GenerationResponse:
    business = owned_business(db, user.id, business_id, write=True)
    conversation = conversation_for(db, business_id, conversation_id)
    admission = admit(db, business, conversation, user, payload)
    # Admission commits before the first byte. No DB connection is held by the streaming handler.
    return GenerationResponse(admission)


@router.post("/conversations/{conversation_id}/generations/{generation_id}/cancel", status_code=204)
def cancel(
    business_id: UUID, conversation_id: UUID, generation_id: UUID, db: DB, user: CurrentUser
) -> None:
    owned_business(db, user.id, business_id)
    conversation_for(db, business_id, conversation_id)
    run = db.scalar(
        select(Generation)
        .where(Generation.id == generation_id, Generation.conversation_id == conversation_id)
        .with_for_update()
    )
    if run is None:
        raise HTTPException(404, detail="generation_not_found")
    if run.status == "running":
        run.cancel_requested = True
    db.commit()


def proposal_info(db: DB, row: Proposal, run: Generation) -> ProposalInfo:
    return ProposalInfo(
        id=row.id,
        topic=row.topic,
        nature=row.nature,
        title=row.title,
        content=row.content,
        status=row.status,
        target_id=row.target_id,
        target_version=row.target_version,
        result_id=row.result_id,
        source_message_id=run.user_message_id,
        evidence_ids=list(
            db.scalars(
                select(ProposalEvidence.evidence_id).where(ProposalEvidence.proposal_id == row.id)
            )
        ),
    )


@router.post("/proposals/{proposal_id}/review")
def review(
    business_id: UUID, proposal_id: UUID, payload: Review, db: DB, user: CurrentUser
) -> ProposalInfo:
    writable(owned_business(db, user.id, business_id, write=True))
    pair = db.execute(
        select(Proposal, Generation)
        .join(Generation, Generation.id == Proposal.generation_id)
        .where(Proposal.id == proposal_id, Generation.business_id == business_id)
    ).one_or_none()
    if pair is None:
        raise HTTPException(404, detail="proposal_not_found")
    proposal, run = pair
    expected = "accepted" if payload.action == "accept" else "rejected"
    if proposal.status != "pending":
        if proposal.status == expected and payload.edited is None:
            return proposal_info(db, proposal, run)
        raise HTTPException(409, detail="proposal_conflict")
    if payload.action == "accept":
        apply_proposal(db, business_id, proposal, run, payload)
    proposal.status, proposal.reviewed_at = expected, now()
    db.commit()
    return proposal_info(db, proposal, run)


def apply_proposal(
    db: Session, business_id: UUID, proposal: Proposal, run: Generation, payload: Review
) -> None:
    fields = payload.edited or proposal
    simulated = run.mode == "test"
    links = db.scalars(
        select(Evidence)
        .join(ProposalEvidence, ProposalEvidence.evidence_id == Evidence.id)
        .where(ProposalEvidence.proposal_id == proposal.id)
    ).all()
    if any(
        e.business_id != business_id
        or e.review != "accepted"
        or db.get(Investigation, e.investigation_id).mode == "test"
        or db.get(Investigation, e.investigation_id).simulated
        for e in links
    ):
        raise HTTPException(409, detail="proposal_conflict")
    if fields.nature in {"external", "estimate", "calculation"} and not db.scalar(
        select(ProposalEvidence.evidence_id)
        .where(ProposalEvidence.proposal_id == proposal.id)
        .limit(1)
    ):
        raise HTTPException(422, detail="invalid_input")
    if proposal.target_id and any(
        db.scalar(select(model.id).where(model.knowledge_id == proposal.target_id))
        for model in (Hypothesis, Risk)
    ):
        raise HTTPException(409, detail="proposal_conflict")
    item = db.get(Knowledge, proposal.target_id) if proposal.target_id else None
    if proposal.target_id and (
        not item
        or item.business_id != business_id
        or item.version != proposal.target_version
        or item.topic != fields.topic
        or item.simulated != simulated
    ):
        raise HTTPException(409, detail="proposal_conflict")
    if proposal.decision_id:
        dependency = db.get(Knowledge, proposal.decision_id)
        if (
            not dependency
            or dependency.business_id != business_id
            or dependency.version != proposal.decision_version
            or dependency.simulated != simulated
        ):
            raise HTTPException(409, detail="proposal_conflict")
        if fields.topic == Topic.DECISION:
            raise HTTPException(422, detail="invalid_input")
    changed_decision = (
        item
        and item.topic == Topic.DECISION
        and (item.title != fields.title or item.content != fields.content)
    )
    if item is None:
        count = db.scalar(
            select(func.count()).select_from(Knowledge).where(Knowledge.business_id == business_id)
        )
        if count >= 200:
            raise HTTPException(409, detail="knowledge_limit")
        item = Knowledge(business_id=business_id, version=0, simulated=simulated)
        db.add(item)
    item.version += 1
    item.topic, item.nature, item.title, item.content = (
        fields.topic,
        fields.nature,
        fields.title,
        fields.content,
    )
    item.origin = (
        "user_edited"
        if payload.edited
        else ("user_declared" if fields.nature == "declared" else "model_proposed")
    )
    item.decision_id = proposal.decision_id if proposal.decision_id else item.decision_id
    item.needs_review, item.updated_at = False, now()
    db.flush()
    if changed_decision:
        db.execute(
            update(Knowledge)
            .where(Knowledge.decision_id == item.id)
            .values(needs_review=True, version=Knowledge.version + 1)
        )
        # Align content revision history with the updated review flags.
        dependents = db.scalars(select(Knowledge).where(Knowledge.decision_id == item.id))
        for dependent in dependents:
            version = db.get(KnowledgeVersion, (dependent.id, dependent.version - 1))
            if version:
                db.add(
                    KnowledgeVersion(
                        knowledge_id=dependent.id,
                        version=dependent.version,
                        proposal_id=proposal.id,
                        source_message_id=version.source_message_id,
                        topic=dependent.topic,
                        nature=dependent.nature,
                        title=dependent.title,
                        content=dependent.content,
                        origin=dependent.origin,
                        simulated=dependent.simulated,
                    )
                )
    db.add(
        KnowledgeVersion(
            knowledge_id=item.id,
            version=item.version,
            proposal_id=proposal.id,
            source_message_id=run.user_message_id,
            topic=item.topic,
            nature=item.nature,
            title=item.title,
            content=item.content,
            origin=item.origin,
            simulated=simulated,
        )
    )
    proposal.result_id = item.id


@router.get("/knowledge")
def knowledge(business_id: UUID, db: DB, user: CurrentUser) -> list[KnowledgeInfo]:
    owned_business(db, user.id, business_id)
    rows = db.execute(
        select(Knowledge, KnowledgeVersion, Message.conversation_id)
        .join(
            KnowledgeVersion,
            (KnowledgeVersion.knowledge_id == Knowledge.id)
            & (KnowledgeVersion.version == Knowledge.version),
        )
        .outerjoin(Message, Message.id == KnowledgeVersion.source_message_id)
        .where(Knowledge.business_id == business_id)
        .order_by(Knowledge.updated_at.desc(), Knowledge.id)
        .limit(200)
    )
    return [
        KnowledgeInfo(
            id=item.id,
            topic=item.topic,
            nature=item.nature,
            title=item.title,
            content=item.content,
            version=item.version,
            origin=item.origin,
            needs_review=item.needs_review,
            simulated=item.simulated,
            decision_id=item.decision_id,
            source_message_id=version.source_message_id,
            source_conversation_id=conversation_id,
            updated_at=item.updated_at,
        )
        for item, version, conversation_id in rows
    ]


@router.get("/usage")
def usage(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    owned_business(db, user.id, business_id)
    recent = db.scalars(
        select(Generation)
        .where(
            Generation.business_id == business_id,
            Generation.owner_id == user.id,
        )
        .order_by(Generation.created_at.desc(), Generation.id)
        .limit(20)
    )
    return {
        **daily_totals(db, user.id, business_id),
        "runs": [
            {
                "id": run.id,
                "model": run.model,
                "status": run.status,
                "mode": run.mode,
                "input_tokens": run.input_tokens,
                "output_tokens": run.output_tokens,
                "cached_tokens": run.cached_tokens,
                "audio_tokens": run.audio_tokens,
                "reserved_microusd": run.reserved_microusd,
                "estimated_microusd": run.estimated_microusd,
                "price_date": run.price_date,
                "created_at": run.created_at,
            }
            for run in recent
        ],
    }


@router.post("/conversations/{conversation_id}/voice")
def start_voice(business_id: UUID, conversation_id: UUID, db: DB, user: CurrentUser) -> None:
    writable(owned_business(db, user.id, business_id))
    conversation_for(db, business_id, conversation_id)
    raise HTTPException(
        503,
        detail=(
            "voice_safety_blocked" if settings.founder_allow_external_voice else "voice_disabled"
        ),
    )
