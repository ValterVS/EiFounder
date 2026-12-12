from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError
from sqlalchemy import delete, func, select

from ..businesses import owned_business
from ..db import DB
from ..founder.models import Knowledge, KnowledgeVersion
from ..models import Business
from ..research.access import scoped, serialize, verify_ids, writable
from ..research.models import Competitor, Evidence, Experiment, Hypothesis, Investigation, Risk
from ..security import CurrentUser
from .contracts import (
    SECTION_KEYS,
    SECTIONS,
    MetricInput,
    PersonaInput,
    ProductInput,
    SectionInput,
    SegmentInput,
    TaskInput,
    validate_palette,
)
from .finance import (
    ENGINE,
    CurrencyInput,
    FinancialScenario,
    ScenarioInput,
    UnsupportedFinancialEngine,
    decimal_json,
    reproduce,
)
from .models import (
    Dependency,
    Metric,
    Persona,
    ProductItem,
    Scenario,
    ScenarioRevision,
    Section,
    SectionRevision,
    Segment,
    Task,
)

router = APIRouter(prefix="/businesses/{business_id}/builder")
Asset = Literal["segments", "personas", "items", "tasks", "metrics"]
RECORDS = {
    "segments": (Segment, SegmentInput),
    "personas": (Persona, PersonaInput),
    "items": (ProductItem, ProductInput),
    "tasks": (Task, TaskInput),
    "metrics": (Metric, MetricInput),
}
REFERENCES = {
    "knowledge_id": Knowledge,
    "evidence_id": Evidence,
    "segment_id": Segment,
    "scenario_id": Scenario,
    "competitor_id": Competitor,
    "experiment_id": Experiment,
    "hypothesis_id": Hypothesis,
    "risk_id": Risk,
    "item_id": ProductItem,
    "parent_id": ProductItem,
}
SECTION_FIELDS = (
    "body state knowledge_id evidence_id segment_id scenario_id competitor_id experiment_id"
)


def limited(db: DB, model, business_id: UUID, max_rows: int = 100):
    return db.scalars(
        select(model)
        .where(model.business_id == business_id)
        .order_by(model.created_at, model.id)
        .limit(max_rows)
    ).all()


def enforce_capacity(db: DB, model, business_id: UUID, maximum: int):
    count = db.scalar(
        select(func.count()).select_from(model).where(model.business_id == business_id)
    )
    if count >= maximum:
        raise HTTPException(409, detail="builder_capacity")


def check_references(db: DB, business_id: UUID, values: dict):
    linked = {}
    for field, model in REFERENCES.items():
        if values.get(field):
            linked[field] = scoped(db, model, business_id, values[field])
    if (source := linked.get("knowledge_id")) and source.simulated:
        raise HTTPException(422, detail="research_test_source")
    if evidence := linked.get("evidence_id"):
        study = db.get(Investigation, evidence.investigation_id)
        if evidence.review != "accepted" or study.mode == "test" or study.simulated:
            raise HTTPException(422, detail="builder_requires_evidence")
    return linked


def section_info(db: DB, record: Section, revision: SectionRevision) -> dict:
    knowledge = db.get(Knowledge, revision.knowledge_id) if revision.knowledge_id else None
    source = knowledge
    if knowledge and knowledge.version != revision.knowledge_version:
        source = db.get(KnowledgeVersion, (knowledge.id, revision.knowledge_version))
    evidence = db.get(Evidence, revision.evidence_id) if revision.evidence_id else None
    study = db.get(Investigation, evidence.investigation_id) if evidence else None
    versions = revision.related_versions
    changed = any(
        (referenced := db.get(REFERENCES[key], getattr(revision, key))) is None
        or referenced.version != version
        for key, version in versions.items()
    )
    simulated = bool((knowledge and knowledge.simulated) or (study and study.simulated))
    return {
        **serialize(revision, SECTION_FIELDS + " knowledge_version created_at"),
        "id": record.id,
        "key": record.key,
        "version": revision.version,
        "source_text": source.content if source else None,
        "reference_versions": versions,
        "simulated": simulated,
        "source_review": changed
        or bool(evidence and (evidence.stance == "challenges" or evidence.review != "accepted"))
        or bool(
            knowledge
            and (knowledge.version != revision.knowledge_version or knowledge.needs_review)
        ),
    }


def current_sections(db: DB, business_id: UUID) -> list[dict]:
    rows = db.execute(
        select(Section, SectionRevision)
        .join(
            SectionRevision,
            (SectionRevision.section_id == Section.id)
            & (SectionRevision.version == Section.version),
        )
        .where(Section.business_id == business_id)
        .order_by(Section.key)
    )
    return [section_info(db, row, revision) for row, revision in rows]


def record_info(db: DB, kind: Asset, record) -> dict:
    _, contract = RECORDS[kind]
    fields = [key for key in contract.model_fields if key != "dependencies"]
    result = serialize(record, " ".join(fields) + " id")
    if kind == "tasks":
        result["dependencies"] = list(
            db.scalars(
                select(Dependency.prerequisite_id)
                .where(Dependency.task_id == record.id)
                .order_by(Dependency.prerequisite_id)
            )
        )
    return decimal_json(result)


@router.get("")
def catalog(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    business = owned_business(db, user.id, business_id)
    approved_evidence = db.scalars(
        select(Evidence)
        .join(Investigation, Investigation.id == Evidence.investigation_id)
        .where(
            Evidence.business_id == business_id,
            Evidence.review == "accepted",
            Investigation.mode != "test",
            Investigation.simulated.is_(False),
        )
        .order_by(Evidence.created_at.desc(), Evidence.id)
        .limit(200)
    )
    return {
        "archived": business.archived_at is not None,
        "sections": current_sections(db, business_id),
        "definitions": SECTIONS,
        "records": {
            kind: [record_info(db, kind, record) for record in limited(db, model, business_id)]
            for kind, (model, _) in RECORDS.items()
        },
        "references": {
            "knowledge_id": [
                serialize(row, "id title content version")
                for row in limited(db, Knowledge, business_id, 300)
                if not row.simulated
            ],
            "evidence_id": [serialize(row, "id claim") for row in approved_evidence],
            "scenario_id": [
                serialize(row, "id title") for row in limited(db, Scenario, business_id)
            ],
            "competitor_id": [
                serialize(row, "id name") for row in limited(db, Competitor, business_id, 150)
            ],
            "experiment_id": [
                serialize(row, "id objective") for row in limited(db, Experiment, business_id, 150)
            ],
            "hypothesis_id": [
                {"id": row.id, "claim": db.get(Knowledge, row.knowledge_id).content}
                for row in limited(db, Hypothesis, business_id, 150)
            ],
            "risk_id": [
                {"id": row.id, "claim": db.get(Knowledge, row.knowledge_id).content}
                for row in limited(db, Risk, business_id, 150)
            ],
        },
    }


def find_section(db: DB, business_id: UUID, key: str):
    if key not in SECTION_KEYS:
        raise HTTPException(404, detail="builder_record_not_found")
    return db.scalar(select(Section).where(Section.business_id == business_id, Section.key == key))


@router.get("/sections/{key}/history")
def section_history(business_id: UUID, key: str, db: DB, user: CurrentUser) -> list[dict]:
    owned_business(db, user.id, business_id)
    row = find_section(db, business_id, key)
    if row is None:
        return []
    revisions = db.scalars(
        select(SectionRevision)
        .where(SectionRevision.section_id == row.id)
        .order_by(SectionRevision.version.desc())
        .limit(100)
    )
    return [section_info(db, row, revision) for revision in revisions]


@router.patch("/sections/{key}")
def edit_section(
    business_id: UUID, key: str, payload: SectionInput, db: DB, user: CurrentUser
) -> dict:
    writable(db, user, business_id)
    row = find_section(db, business_id, key)
    if payload.version != (row.version if row else 0):
        raise HTTPException(409, detail="builder_version_conflict")
    if key == "brand.palette" and not validate_palette(payload.body):
        raise HTTPException(422, detail="builder_invalid_palette")
    values = payload.model_dump(exclude={"version"})
    references = check_references(db, business_id, values)
    if row is None:
        row = Section(business_id=business_id, key=key, version=0)
        db.add(row)
    row.version += 1
    db.flush()
    source = references.get("knowledge_id")
    revision = SectionRevision(
        section_id=row.id,
        version=row.version,
        **values,
        knowledge_version=source.version if source else None,
        related_versions={
            key: record.version
            for key, record in references.items()
            if key != "knowledge_id" and hasattr(record, "version")
        },
    )
    db.add(revision)
    db.commit()
    return section_info(db, row, revision)


def verify_graph(graph: dict[UUID, set[UUID]]):
    visited = set()
    working = set()

    def visit(node):
        if node in working:
            raise HTTPException(422, detail="builder_dependency_cycle")
        if node not in visited:
            working.add(node)
            for dependency in graph[node]:
                visit(dependency)
            working.remove(node)
            visited.add(node)

    for node in graph:
        visit(node)


def save_dependencies(db: DB, business_id: UUID, task: Task, identifiers: list[UUID]):
    related = verify_ids(db, Task, business_id, identifiers)
    tasks = limited(db, Task, business_id)
    graph = {item.id: set() for item in tasks}
    for source, destination in db.execute(
        select(Dependency.task_id, Dependency.prerequisite_id).where(
            Dependency.task_id.in_(list(graph))
        )
    ):
        graph[source].add(destination)
    graph[task.id] = {item.id for item in related}
    verify_graph(graph)
    db.execute(delete(Dependency).where(Dependency.task_id == task.id))
    db.add_all([Dependency(task_id=task.id, prerequisite_id=item.id) for item in related])


def save_record(
    db: DB, user: CurrentUser, business_id: UUID, kind: Asset, payload: dict, record_id: UUID | None
) -> dict:
    business = writable(db, user, business_id)
    model, contract = RECORDS[kind]
    try:
        fields = contract.model_validate(payload)
    except ValidationError:
        raise HTTPException(422, detail="invalid_input") from None
    values = fields.model_dump(exclude={"version", "dependencies"})
    references = check_references(db, business_id, values)
    if values.get("state") == "supported" and not references.get("evidence_id"):
        raise HTTPException(422, detail="builder_requires_evidence")
    if (
        kind == "metrics"
        and fields.unit in {"BRL", "USD", "EUR", "GBP"}
        and fields.unit != business.currency
    ):
        raise HTTPException(422, detail="builder_currency")
    if values.get("parent_id") and references["parent_id"].kind != "feature":
        raise HTTPException(422, detail="invalid_input")
    if values.get("parent_id") == record_id and record_id is not None and kind == "items":
        raise HTTPException(422, detail="builder_dependency_cycle")
    if record_id:
        row = scoped(db, model, business_id, record_id)
        if fields.version != row.version:
            raise HTTPException(409, detail="builder_version_conflict")
        if (
            kind == "items"
            and row.kind == "feature"
            and fields.kind != "feature"
            and db.scalar(select(ProductItem.id).where(ProductItem.parent_id == row.id).limit(1))
        ):
            raise HTTPException(409, detail="builder_reference_conflict")
    else:
        if fields.version is not None:
            raise HTTPException(409, detail="builder_version_conflict")
        enforce_capacity(db, model, business_id, 100)
        row = model(business_id=business_id, version=0)
        db.add(row)
    for key, value in values.items():
        setattr(row, key, value)
    row.version += 1
    db.flush()
    if kind == "tasks":
        save_dependencies(db, business_id, row, fields.dependencies)
    db.commit()
    return record_info(db, kind, row)


@router.post("/records/{kind}", status_code=201)
def add_record(business_id: UUID, kind: Asset, payload: dict, db: DB, user: CurrentUser) -> dict:
    return save_record(db, user, business_id, kind, payload, None)


@router.patch("/records/{kind}/{record_id}")
def edit_record(
    business_id: UUID, kind: Asset, record_id: UUID, payload: dict, db: DB, user: CurrentUser
) -> dict:
    return save_record(db, user, business_id, kind, payload, record_id)


def price_sources_changed(db: DB, plan: FinancialScenario) -> bool:
    return any(
        (source := db.get(Section, line.price_source_id)) is None
        or source.version != line.price_source_version
        for line in plan.revenues
        if line.price_source_id
    )


def scenario_info(db: DB, row: Scenario, revision: ScenarioRevision) -> dict:
    try:
        plan, projection = reproduce(revision.engine, revision.assumptions)
    except UnsupportedFinancialEngine:
        plan, projection = None, None
    return {
        "id": row.id,
        "version": revision.version,
        "currency": revision.currency,
        "assumptions": revision.assumptions,
        "engine": revision.engine,
        "projection": projection,
        "current_version": row.version,
        "price_source_review": bool(plan and price_sources_changed(db, plan)),
    }


@router.get("/finance")
def finances(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    business = owned_business(db, user.id, business_id)
    rows = db.execute(
        select(Scenario, ScenarioRevision)
        .join(
            ScenarioRevision,
            (ScenarioRevision.scenario_id == Scenario.id)
            & (ScenarioRevision.version == Scenario.version),
        )
        .where(Scenario.business_id == business_id)
        .order_by(Scenario.created_at, Scenario.id)
    )
    return {
        "currency": business.currency,
        "archived": business.archived_at is not None,
        "scenarios": [scenario_info(db, row, revision) for row, revision in rows],
        "price_sources": [
            {"id": item["id"], "key": item["key"], "version": item["version"]}
            for item in current_sections(db, business_id)
            if item["key"] in {"sales.pricing", "model.revenue"}
        ],
    }


@router.patch("/finance/currency")
def set_currency(business_id: UUID, payload: CurrencyInput, db: DB, user: CurrentUser) -> dict:
    business: Business = writable(db, user, business_id)
    if payload.currency != business.currency:
        if db.scalar(
            select(Scenario.id).where(Scenario.business_id == business_id).limit(1)
        ) or db.scalar(
            select(Metric.id)
            .where(Metric.business_id == business_id, Metric.unit.in_(["BRL", "USD", "EUR", "GBP"]))
            .limit(1)
        ):
            raise HTTPException(409, detail="builder_currency_locked")
        business.currency = payload.currency
        db.commit()
    return {"currency": business.currency}


@router.get("/finance/scenarios/{record_id}")
def financial_history(
    business_id: UUID,
    record_id: UUID,
    db: DB,
    user: CurrentUser,
    version: int | None = Query(default=None, ge=1),
) -> dict:
    owned_business(db, user.id, business_id)
    row = scoped(db, Scenario, business_id, record_id)
    revision = db.get(ScenarioRevision, (row.id, version if version is not None else row.version))
    if revision is None:
        raise HTTPException(404, detail="builder_record_not_found")
    return scenario_info(db, row, revision)


def save_scenario(
    db: DB, user: CurrentUser, business_id: UUID, record_id: UUID | None, payload: ScenarioInput
) -> dict:
    business = writable(db, user, business_id)
    if record_id:
        row = scoped(db, Scenario, business_id, record_id)
        if payload.version != row.version:
            raise HTTPException(409, detail="builder_version_conflict")
    else:
        if payload.version is not None:
            raise HTTPException(409, detail="builder_version_conflict")
        enforce_capacity(db, Scenario, business_id, 12)
        row = Scenario(business_id=business_id, version=0)
    for line in payload.revenues:
        if line.price_source_id:
            source = scoped(db, Section, business_id, line.price_source_id)
            if source.key not in {"sales.pricing", "model.revenue"}:
                raise HTTPException(422, detail="invalid_input")
            line.price_source_version = source.version
        else:
            line.price_source_version = None
    row.version += 1
    row.title, row.kind = payload.title, payload.kind
    db.add(row)
    db.flush()
    revision = ScenarioRevision(
        scenario_id=row.id,
        version=row.version,
        engine=ENGINE,
        currency=business.currency,
        assumptions=payload.model_dump(mode="json", exclude={"version"}),
    )
    db.add(revision)
    db.commit()
    return scenario_info(db, row, revision)


@router.post("/finance/scenarios", status_code=201)
def new_scenario(business_id: UUID, payload: ScenarioInput, db: DB, user: CurrentUser) -> dict:
    return save_scenario(db, user, business_id, None, payload)


@router.patch("/finance/scenarios/{record_id}")
def edit_scenario(
    business_id: UUID, record_id: UUID, payload: ScenarioInput, db: DB, user: CurrentUser
) -> dict:
    return save_scenario(db, user, business_id, record_id, payload)
