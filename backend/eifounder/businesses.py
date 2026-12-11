from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from .contracts import BusinessDetails, BusinessFields, BusinessList, NewBusiness
from .db import DB
from .models import Business, Locale
from .security import CurrentUser, now

router = APIRouter(prefix="/businesses")


def owned_business(db: DB, owner_id: UUID, business_id: UUID, *, write: bool = False) -> Business:
    query = select(Business).where(Business.id == business_id, Business.owner_id == owner_id)
    business = db.scalar(query.with_for_update() if write else query)
    if business is None:
        raise HTTPException(404, detail="business_not_found")
    return business


@router.get("")
def list_businesses(db: DB, user: CurrentUser) -> BusinessList:
    businesses = list(
        db.scalars(
            select(Business)
            .where(Business.owner_id == user.id)
            .order_by(Business.updated_at.desc(), Business.id)
        )
    )
    opened = [b for b in businesses if b.archived_at is None and b.last_opened_at is not None]
    latest = max(opened, key=lambda b: b.last_opened_at, default=None)
    return BusinessList(
        businesses=[BusinessDetails.model_validate(b) for b in businesses],
        resume_id=latest.id if latest else None,
    )


@router.post("", status_code=201)
def create_business(payload: NewBusiness, db: DB, user: CurrentUser) -> BusinessDetails:
    provisional = "Untitled business" if user.locale == Locale.EN else "Negócio sem nome"
    business = Business(
        **payload.model_dump(exclude={"name"}), name=payload.name or provisional, owner_id=user.id
    )
    db.add(business)
    db.commit()
    return BusinessDetails.model_validate(business)


@router.get("/{business_id}")
def get_business(business_id: UUID, db: DB, user: CurrentUser) -> BusinessDetails:
    return BusinessDetails.model_validate(owned_business(db, user.id, business_id))


@router.patch("/{business_id}")
def update_business(
    business_id: UUID, payload: BusinessFields, db: DB, user: CurrentUser
) -> BusinessDetails:
    business = owned_business(db, user.id, business_id, write=True)
    if business.archived_at is not None:
        raise HTTPException(409, detail="business_archived")
    business.name = payload.name
    business.objective = payload.objective
    business.description = payload.description
    business.updated_at = now()
    db.commit()
    return BusinessDetails.model_validate(business)


@router.post("/{business_id}/open", status_code=204)
def open_business(business_id: UUID, db: DB, user: CurrentUser) -> None:
    business = owned_business(db, user.id, business_id, write=True)
    if business.archived_at is None:
        business.last_opened_at = now()
    db.commit()


@router.post("/{business_id}/archive")
def archive_business(business_id: UUID, db: DB, user: CurrentUser) -> BusinessDetails:
    business = owned_business(db, user.id, business_id, write=True)
    if business.archived_at is None:
        business.updated_at = business.archived_at = now()
    db.commit()
    return BusinessDetails.model_validate(business)


@router.post("/{business_id}/restore")
def restore_business(business_id: UUID, db: DB, user: CurrentUser) -> BusinessDetails:
    business = owned_business(db, user.id, business_id, write=True)
    if business.archived_at is not None:
        business.archived_at = None
        business.updated_at = now()
    db.commit()
    return BusinessDetails.model_validate(business)
