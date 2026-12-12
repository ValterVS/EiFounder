from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from ..builder.context import planning_context
from ..models import Business
from ..research.context import context_items
from .engine import input_bound, responses_request
from .models import Generation, Knowledge, Message, Nature


@dataclass
class PreparedContext:
    request: dict
    input_tokens_bound: int
    # Capture only records actually provided to the model, with their observed versions.
    knowledge: dict[UUID, tuple[int, str, str]]
    evidence: set[UUID] = field(default_factory=set)


def prepare(
    db: Session,
    business: Business,
    conversation_id: UUID,
    current_text: str,
    locale: str,
    model: str,
    limit: int,
    output_limit: int,
    *,
    omit_message_id: UUID | None = None,
    simulated: bool = False,
    pilot: bool = False,
) -> PreparedContext | None:
    context = {
        "business": {
            "name": business.name,
            "objective": business.objective,
            "description": business.description,
            "journey": business.journey,
        },
        "locale": locale,
        "current_message": current_text,
        "knowledge": [],
        "research": [],
        "planning": [],
        "recent_history": [],
    }

    def size() -> int:
        return input_bound(responses_request(model, context, output_limit))

    # Long descriptions can be abbreviated. Never silently truncate the current user message.
    while size() > limit and context["business"]["description"]:
        context["business"]["description"] = context["business"]["description"][
            : len(context["business"]["description"]) // 2
        ]
    minimum = size()
    if minimum > limit:
        return None
    if pilot:
        # This first case needs an actual scenario, but no conversation history or market material.
        scenario = next(
            (
                item
                for item in planning_context(db, business.id)
                if item["type"] == "calculated_scenario"
                and not item["premises_require_review"]
                and any(line["price"] is not None for line in item["revenues"])
            ),
            None,
        )
        if scenario is None:
            return None
        context["planning"].append(scenario)
        request = responses_request(model, context, output_limit)
        bound = input_bound(request)
        return PreparedContext(request, bound, {}) if bound <= limit else None
    records = db.scalars(
        select(Knowledge)
        .where(Knowledge.business_id == business.id, or_(Knowledge.simulated.is_(False), simulated))
        .order_by(
            Knowledge.needs_review,
            case((Knowledge.nature.in_([Nature.DECLARED, Nature.DECISION]), 0), else_=1),
            Knowledge.updated_at.desc(),
            Knowledge.id,
        )
        .limit(32)
    ).all()
    included = {}
    budget_for_knowledge = minimum + (limit - minimum) * 2 // 3
    for record in records:
        context["knowledge"].append(
            {
                "id": str(record.id),
                "version": record.version,
                "topic": record.topic,
                "nature": record.nature,
                "title": record.title,
                "content": record.content,
                "needs_review": record.needs_review,
            }
        )
        if size() > budget_for_knowledge:
            context["knowledge"].pop()
            continue
        included[record.id] = (record.version, record.topic, record.nature)
    evidence = set()
    research_budget = size() + (limit - size()) // 2
    for item in context_items(db, business.id):
        context["research"].append(item)
        if size() > research_budget:
            context["research"].pop()
            continue
        if item["type"] == "reviewed_evidence":
            evidence.add(UUID(item["id"]))
    planning_budget = size() + (limit - size()) // 2
    for item in planning_context(db, business.id):
        context["planning"].append(item)
        if size() > planning_budget:
            context["planning"].pop()
    recent = select(Message).where(
        Message.conversation_id == conversation_id, Message.status == "completed"
    )
    if not simulated:
        recent = recent.where(
            ~select(Generation.id)
            .where(
                Generation.mode == "test",
                or_(
                    Generation.assistant_message_id == Message.id,
                    Generation.user_message_id == Message.id,
                ),
            )
            .exists()
        )
    if omit_message_id:
        recent = recent.where(Message.id != omit_message_id)
    for message in db.scalars(recent.order_by(Message.position.desc()).limit(16)):
        context["recent_history"].insert(0, {"role": message.role, "content": message.content})
        if size() > limit:
            context["recent_history"].pop(0)
            break
    request = responses_request(model, context, output_limit)
    return PreparedContext(request, input_bound(request), included, evidence)
