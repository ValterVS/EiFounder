from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..founder.models import Knowledge
from .models import Competitor, Evidence, Hypothesis, Investigation, Risk


def context_items(db: Session, business_id: UUID) -> list[dict]:
    # Bounded samples of project-scoped, human-reviewed content. Test findings never enter context.
    evidence = db.scalars(
        select(Evidence)
        .join(Investigation, Investigation.id == Evidence.investigation_id)
        .where(
            Evidence.business_id == business_id,
            Evidence.review == "accepted",
            Investigation.business_id == business_id,
            Investigation.mode != "test",
            Investigation.simulated.is_(False),
            Investigation.status.in_(["completed", "partial"]),
        )
        .order_by(Evidence.created_at.desc(), Evidence.id)
        .limit(10)
    )
    items = [
        {
            "type": "reviewed_evidence",
            "id": str(item.id),
            "classification": item.nature,
            "claim": item.claim,
            "stance": item.stance,
            "limitations": item.limitations,
            "quality_review": item.review_notes,
        }
        for item in evidence
    ]

    for record, value in db.execute(
        select(Investigation, Investigation.summary)
        .where(
            Investigation.business_id == business_id,
            Investigation.mode != "test",
            Investigation.simulated.is_(False),
            Investigation.status.in_(["completed", "partial"]),
            Investigation.summary != "",
        )
        .order_by(Investigation.created_at.desc())
        .limit(3)
    ):
        items.append(
            {
                "type": "investigation_summary",
                "scope": record.question,
                "state": record.status,
                "content": value[:700],
                "limitations": record.limitations[:240],
            }
        )

    for item in db.scalars(
        select(Competitor)
        .where(Competitor.business_id == business_id, Competitor.archived.is_(False))
        .order_by(Competitor.created_at.desc())
        .limit(4)
    ):
        items.append(
            {
                "type": "user_recorded_competitor",
                "name": item.name,
                "kind": item.kind,
                "offer": item.offer[:250],
                "price_status": item.price_status,
                "limitations": item.limitations[:200],
            }
        )
    for model, name in ((Hypothesis, "hypothesis"), (Risk, "risk")):
        for item, knowledge in db.execute(
            select(model, Knowledge)
            .join(Knowledge, Knowledge.id == model.knowledge_id)
            .where(
                model.business_id == business_id,
                Knowledge.business_id == business_id,
                Knowledge.simulated.is_(False),
            )
            .order_by(model.created_at.desc())
            .limit(4)
        ):
            items.append(
                {
                    "type": name,
                    "id": str(knowledge.id),
                    "claim": knowledge.content[:400],
                    "state": item.state,
                    "category": item.category,
                }
            )
    return items
