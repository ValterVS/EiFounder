from collections.abc import Iterable
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..businesses import owned_business
from ..founder.models import Knowledge, KnowledgeVersion, Topic
from ..security import now


def writable(db: Session, user, business_id: UUID):
    business = owned_business(db, user.id, business_id, write=True)
    if business.archived_at:
        raise HTTPException(409, detail="business_archived")
    return business


def scoped(db: Session, model, business_id: UUID, identifier: UUID):
    result = db.scalar(
        select(model).where(model.business_id == business_id, model.id == identifier)
    )
    if result is None:
        raise HTTPException(404, detail="research_record_not_found")
    return result


def verify_ids(db: Session, model, business_id: UUID, identifiers: Iterable[UUID]):
    expected = set(identifiers)
    if not expected:
        return []
    results = db.scalars(
        select(model).where(model.business_id == business_id, model.id.in_(expected))
    ).all()
    if len(results) != len(expected):
        raise HTTPException(404, detail="research_record_not_found")
    return results


def serialize(record, fields: str) -> dict:
    return {key: getattr(record, key) for key in fields.split()}


def knowledge_for(db: Session, business_id: UUID, identifier: UUID, topic: Topic):
    record = scoped(db, Knowledge, business_id, identifier)
    if record.simulated:
        raise HTTPException(422, detail="research_test_source")
    if record.topic != topic:
        raise HTTPException(422, detail="invalid_input")
    return record


def write_knowledge(
    db: Session, business_id: UUID, topic: Topic, nature: str, claim: str, record: Knowledge | None
) -> Knowledge:
    if record is not None and record.content == claim:
        return record
    if record is None:
        record = Knowledge(
            business_id=business_id,
            topic=topic,
            nature=nature,
            version=0,
            origin="user_declared",
            title=claim[:120],
            content=claim,
        )
        db.add(record)
    else:
        record.origin = "user_edited"
    record.version += 1
    record.title, record.content = claim[:120], claim
    record.updated_at = now()
    db.flush()
    db.add(
        KnowledgeVersion(
            knowledge_id=record.id,
            version=record.version,
            topic=record.topic,
            nature=record.nature,
            title=record.title,
            content=record.content,
            origin=record.origin,
        )
    )
    return record
