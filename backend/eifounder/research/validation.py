import unicodedata
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import delete, func, select

from ..businesses import owned_business
from ..db import DB
from ..founder.models import Knowledge, Topic
from ..security import CurrentUser
from .access import knowledge_for, scoped, serialize, verify_ids, writable, write_knowledge
from .contracts import CompetitorInput, ExperimentInput, HypothesisInput, RiskInput
from .models import (
    Competitor,
    CompetitorSource,
    Evidence,
    Experiment,
    Hypothesis,
    HypothesisChange,
    HypothesisEvidence,
    Investigation,
    Risk,
    RiskEvidence,
    Source,
)

router = APIRouter(prefix="/businesses/{business_id}/research")
COMPETITOR = (
    "id name website kind region segment audience offer value model price_status prices "
    "differentiators limitations archived reviewed_on investigation_id"
)
HYPOTHESIS = "id knowledge_id category state criteria observed version"
EXPERIMENT = (
    "id hypothesis_id kind state objective methodology audience resources success due_on "
    "metrics results limitations conclusion version"
)
RISK = (
    "id knowledge_id hypothesis_id decision_id category impact likelihood "
    "rationale mitigation state version"
)


def rows(db: DB, table, business_id: UUID, limit: int = 150):
    return db.scalars(
        select(table)
        .where(table.business_id == business_id)
        .order_by(table.created_at.desc(), table.id)
        .limit(limit)
    ).all()


def relation_ids(db: DB, field, owner_field, identifier: UUID):
    return list(db.scalars(select(field).where(owner_field == identifier).order_by(field)))


def verify_capacity(db: DB, table, business_id: UUID, limit: int = 150) -> None:
    if (
        db.scalar(select(func.count()).select_from(table).where(table.business_id == business_id))
        >= limit
    ):
        raise HTTPException(409, detail="research_capacity")


@router.get("/catalog")
def catalog(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    business = owned_business(db, user.id, business_id)
    hypotheses = rows(db, Hypothesis, business_id)
    risks = rows(db, Risk, business_id)
    adopted = [item.knowledge_id for item in [*hypotheses, *risks]]
    candidates = db.scalars(
        select(Knowledge)
        .where(
            Knowledge.business_id == business_id,
            Knowledge.topic.in_([Topic.HYPOTHESIS, Topic.RISK, Topic.DECISION]),
            Knowledge.id.not_in(adopted),
        )
        .order_by(Knowledge.updated_at.desc())
        .limit(80)
    ).all()
    evidence = db.execute(
        select(Evidence, Investigation.mode)
        .join(Investigation, Investigation.id == Evidence.investigation_id)
        .where(Evidence.business_id == business_id)
        .order_by(Evidence.created_at.desc(), Evidence.id)
        .limit(200)
    ).all()
    return {
        "archived": business.archived_at is not None,
        "competitors": [competitor_info(db, item) for item in rows(db, Competitor, business_id)],
        "hypotheses": [hypothesis_info(db, item) for item in hypotheses],
        "risks": [risk_info(db, item) for item in risks],
        "experiments": [serialize(item, EXPERIMENT) for item in rows(db, Experiment, business_id)],
        "suggestions": [serialize(item, "id topic title content") for item in candidates],
        "sources": [
            serialize(item, "id title url method") for item in rows(db, Source, business_id, 200)
        ],
        "investigations": [
            serialize(item, "id question mode") for item in rows(db, Investigation, business_id)
        ],
        "evidence": [
            serialize(item, "id investigation_id claim stance review") | {"mode": mode}
            for item, mode in evidence
        ],
    }


def competitor_info(db: DB, row: Competitor):
    return {
        **serialize(row, COMPETITOR),
        "source_ids": relation_ids(
            db, CompetitorSource.source_id, CompetitorSource.competitor_id, row.id
        ),
    }


def folded(value: str):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@router.post("/competitors", status_code=201)
def new_competitor(business_id: UUID, payload: CompetitorInput, db: DB, user: CurrentUser) -> dict:
    return save_competitor(business_id, None, payload, db, user)


@router.patch("/competitors/{record_id}")
def edit_competitor(
    business_id: UUID, record_id: UUID, payload: CompetitorInput, db: DB, user: CurrentUser
) -> dict:
    return save_competitor(business_id, record_id, payload, db, user)


def save_competitor(
    business_id: UUID, record_id: UUID | None, payload: CompetitorInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    sources = verify_ids(db, Source, business_id, payload.source_ids)
    if any(source.method == "test" for source in sources):
        raise HTTPException(422, detail="research_test_source")
    if payload.investigation_id:
        item = scoped(db, Investigation, business_id, payload.investigation_id)
        if item.mode == "test" or item.simulated:
            raise HTTPException(422, detail="research_test_source")
    identity = folded(payload.name) + "|" + folded(payload.region)
    if len(identity) > 450:
        raise HTTPException(422, detail="invalid_input")
    duplicate = db.scalar(
        select(Competitor.id).where(
            Competitor.business_id == business_id, Competitor.identity == identity
        )
    )
    if duplicate and duplicate != record_id:
        raise HTTPException(409, detail="duplicate_competitor")
    if record_id:
        row = scoped(db, Competitor, business_id, record_id)
        db.execute(delete(CompetitorSource).where(CompetitorSource.competitor_id == row.id))
    else:
        verify_capacity(db, Competitor, business_id)
        row = Competitor(business_id=business_id)
        db.add(row)
    row.identity = identity
    for field, value in payload.model_dump(exclude={"source_ids"}).items():
        setattr(row, field, value)
    db.flush()
    db.add_all([CompetitorSource(competitor_id=row.id, source_id=source.id) for source in sources])
    db.commit()
    return competitor_info(db, row)


def hypothesis_info(db: DB, row: Hypothesis):
    item = db.get(Knowledge, row.knowledge_id)
    return {
        **serialize(row, HYPOTHESIS),
        "claim": item.content,
        "origin": item.origin,
        "evidence_ids": relation_ids(
            db, HypothesisEvidence.evidence_id, HypothesisEvidence.hypothesis_id, row.id
        ),
    }


def add_change(db: DB, row: Hypothesis, claim: str, user_id: UUID):
    db.add(
        HypothesisChange(
            hypothesis_id=row.id,
            version=row.version,
            claim=claim,
            category=row.category,
            state=row.state,
            criteria=row.criteria,
            observed=row.observed,
            confirmed_by=user_id,
        )
    )


@router.get("/hypotheses/{record_id}/history")
def hypothesis_history(business_id: UUID, record_id: UUID, db: DB, user: CurrentUser):
    owned_business(db, user.id, business_id)
    scoped(db, Hypothesis, business_id, record_id)
    versions = db.scalars(
        select(HypothesisChange)
        .where(HypothesisChange.hypothesis_id == record_id)
        .order_by(HypothesisChange.version.desc())
        .limit(100)
    )
    return [
        serialize(item, "version claim category state criteria observed created_at")
        for item in versions
    ]


@router.post("/hypotheses", status_code=201)
def new_hypothesis(business_id: UUID, payload: HypothesisInput, db: DB, user: CurrentUser) -> dict:
    return save_hypothesis(business_id, None, payload, db, user)


@router.patch("/hypotheses/{record_id}")
def edit_hypothesis(
    business_id: UUID, record_id: UUID, payload: HypothesisInput, db: DB, user: CurrentUser
) -> dict:
    return save_hypothesis(business_id, record_id, payload, db, user)


def save_hypothesis(
    business_id: UUID, record_id: UUID | None, payload: HypothesisInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    evidence = reviewable_evidence(db, business_id, payload.evidence_ids)
    row = scoped(db, Hypothesis, business_id, record_id) if record_id else None
    if row and (
        payload.version != row.version or payload.knowledge_id not in {None, row.knowledge_id}
    ):
        raise HTTPException(409, detail="research_review_conflict")
    if payload.state == "validated":
        experiment = row and db.scalar(
            select(Experiment.id)
            .where(
                Experiment.hypothesis_id == row.id,
                Experiment.state == "completed",
                Experiment.results != "",
                Experiment.hypothesis_claim == payload.claim,
                Experiment.hypothesis_criteria == payload.criteria,
            )
            .limit(1)
        )
        supporting = any(
            item.review == "accepted" and item.stance == "supports" for item in evidence
        )
        if not (
            payload.human_review
            and payload.criteria
            and payload.observed
            and (supporting or experiment)
            and not any(
                item.review == "accepted" and item.stance == "challenges" for item in evidence
            )
        ):
            raise HTTPException(422, detail="validation_requires_evidence")
    identifier = row.knowledge_id if row else payload.knowledge_id
    knowledge = knowledge_for(db, business_id, identifier, Topic.HYPOTHESIS) if identifier else None
    if row is None:
        verify_capacity(db, Hypothesis, business_id)
        if identifier and db.scalar(
            select(Hypothesis.id).where(Hypothesis.knowledge_id == identifier)
        ):
            raise HTTPException(409, detail="research_review_conflict")
    knowledge = write_knowledge(
        db, business_id, Topic.HYPOTHESIS, "unvalidated", payload.claim, knowledge
    )
    if row is None:
        row = Hypothesis(knowledge_id=knowledge.id, business_id=business_id, version=0)
        db.add(row)
    else:
        db.execute(delete(HypothesisEvidence).where(HypothesisEvidence.hypothesis_id == row.id))
    row.category, row.state, row.criteria, row.observed = (
        payload.category,
        payload.state,
        payload.criteria,
        payload.observed,
    )
    row.version += 1
    db.flush()
    db.add_all([HypothesisEvidence(hypothesis_id=row.id, evidence_id=item.id) for item in evidence])
    add_change(db, row, knowledge.content, user.id)
    db.commit()
    return hypothesis_info(db, row)


def reviewable_evidence(db: DB, business_id: UUID, identifiers: list[UUID]):
    evidence = verify_ids(db, Evidence, business_id, identifiers)
    if any(
        (study := db.get(Investigation, item.investigation_id)).mode == "test" or study.simulated
        for item in evidence
    ):
        raise HTTPException(422, detail="research_test_source")
    return evidence


@router.post("/experiments", status_code=201)
def new_experiment(business_id: UUID, payload: ExperimentInput, db: DB, user: CurrentUser) -> dict:
    return save_experiment(business_id, None, payload, db, user)


@router.patch("/experiments/{record_id}")
def edit_experiment(
    business_id: UUID, record_id: UUID, payload: ExperimentInput, db: DB, user: CurrentUser
) -> dict:
    return save_experiment(business_id, record_id, payload, db, user)


def save_experiment(
    business_id: UUID, record_id: UUID | None, payload: ExperimentInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    hypothesis = scoped(db, Hypothesis, business_id, payload.hypothesis_id)
    if record_id:
        row = scoped(db, Experiment, business_id, record_id)
        if row.version != payload.version or row.hypothesis_id != hypothesis.id:
            raise HTTPException(409, detail="research_review_conflict")
        measured = ("state", "results", "success", "methodology", "conclusion", "limitations")
        if (
            hypothesis.state == "validated"
            and row.state == "completed"
            and any(getattr(row, name) != getattr(payload, name) for name in measured)
        ):
            hypothesis.state = "inconclusive"
            hypothesis.version += 1
            add_change(db, hypothesis, db.get(Knowledge, hypothesis.knowledge_id).content, user.id)
    else:
        verify_capacity(db, Experiment, business_id)
        row = Experiment(
            business_id=business_id,
            version=0,
            hypothesis_claim=db.get(Knowledge, hypothesis.knowledge_id).content,
            hypothesis_criteria=hypothesis.criteria,
        )
        db.add(row)
    for field, value in payload.model_dump(exclude={"version"}).items():
        setattr(row, field, value)
    row.version += 1
    db.commit()
    return serialize(row, EXPERIMENT)


def risk_info(db: DB, row: Risk):
    record = db.get(Knowledge, row.knowledge_id)
    return {
        **serialize(row, RISK),
        "claim": record.content,
        "origin": record.origin,
        "evidence_ids": relation_ids(db, RiskEvidence.evidence_id, RiskEvidence.risk_id, row.id),
    }


@router.post("/risks", status_code=201)
def new_risk(business_id: UUID, payload: RiskInput, db: DB, user: CurrentUser) -> dict:
    return save_risk(business_id, None, payload, db, user)


@router.patch("/risks/{record_id}")
def edit_risk(
    business_id: UUID, record_id: UUID, payload: RiskInput, db: DB, user: CurrentUser
) -> dict:
    return save_risk(business_id, record_id, payload, db, user)


def save_risk(
    business_id: UUID, record_id: UUID | None, payload: RiskInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    evidence = reviewable_evidence(db, business_id, payload.evidence_ids)
    for model, identifier in (
        (Hypothesis, payload.hypothesis_id),
        (Knowledge, payload.decision_id),
    ):
        if identifier:
            scoped(db, model, business_id, identifier)
    if payload.decision_id:
        knowledge_for(db, business_id, payload.decision_id, Topic.DECISION)
    row = scoped(db, Risk, business_id, record_id) if record_id else None
    if row and (
        payload.version != row.version or payload.knowledge_id not in {None, row.knowledge_id}
    ):
        raise HTTPException(409, detail="research_review_conflict")
    identifier = row.knowledge_id if row else payload.knowledge_id
    knowledge = knowledge_for(db, business_id, identifier, Topic.RISK) if identifier else None
    if row is None:
        verify_capacity(db, Risk, business_id)
        if identifier and db.scalar(select(Risk.id).where(Risk.knowledge_id == identifier)):
            raise HTTPException(409, detail="research_review_conflict")
    knowledge = write_knowledge(db, business_id, Topic.RISK, "declared", payload.claim, knowledge)
    if row is None:
        row = Risk(business_id=business_id, knowledge_id=knowledge.id, version=0)
        db.add(row)
    else:
        db.execute(delete(RiskEvidence).where(RiskEvidence.risk_id == row.id))
    for field, value in payload.model_dump(
        exclude={"claim", "version", "evidence_ids", "knowledge_id"}
    ).items():
        setattr(row, field, value)
    row.version += 1
    db.flush()
    db.add_all([RiskEvidence(risk_id=row.id, evidence_id=item.id) for item in evidence])
    db.commit()
    return risk_info(db, row)
