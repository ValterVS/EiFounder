import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from ..businesses import owned_business
from ..db import DB
from ..research.access import writable
from ..research.models import Evidence, Investigation
from ..security import CurrentUser
from .contracts import DOCUMENT_BYTE_LIMIT, DocumentEdit, DocumentRequest, document_body_size
from .finance import UnsupportedFinancialEngine, reproduce
from .models import Document, DocumentRevision, ProductItem, Scenario, ScenarioRevision, Task
from .routes import current_sections, limited, price_sources_changed

router = APIRouter(prefix="/businesses/{business_id}/builder/documents")
Kind = Literal[
    "executive", "business", "research", "financial", "brand", "product", "mvp", "launch"
]

TITLES = {
    "pt-BR": (
        "Resumo executivo",
        "Plano de negócio",
        "Relatório de pesquisa",
        "Planejamento financeiro",
        "Diretrizes de marca",
        "Especificação de produto",
        "Escopo do MVP",
        "Plano de lançamento",
    ),
    "en": (
        "Executive summary",
        "Business plan",
        "Research report",
        "Financial plan",
        "Brand guidelines",
        "Product specification",
        "MVP scope",
        "Launch plan",
    ),
}
KINDS = tuple(Kind.__args__)
MODULES = {
    "executive": {"model"},
    "business": {"model", "sales"},
    "brand": {"brand"},
    "product": {"product"},
    "mvp": {"mvp"},
    "launch": {"launch", "sales"},
}
FIELD_TITLES = {
    "problem": ("Problema", "Problem"),
    "solution": ("Solução", "Solution"),
    "value": ("Proposta de valor", "Value proposition"),
    "customers": ("Clientes", "Customers"),
    "channels": ("Canais", "Channels"),
    "relationships": ("Relacionamento", "Relationships"),
    "revenue": ("Receitas", "Revenue"),
    "resources": ("Recursos", "Resources"),
    "activities": ("Atividades", "Activities"),
    "partners": ("Parcerias", "Partnerships"),
    "costs": ("Custos", "Costs"),
    "differentiation": ("Diferenciação", "Differentiation"),
    "trade_name": ("Nome comercial", "Trade name"),
    "alternatives": ("Alternativas", "Alternatives"),
    "slogan": ("Slogan", "Tagline"),
    "positioning": ("Posicionamento", "Positioning"),
    "personality": ("Personalidade", "Personality"),
    "tone": ("Tom", "Tone"),
    "visual": ("Direção visual", "Visual direction"),
    "palette": ("Paleta", "Palette"),
    "typography": ("Tipografia", "Typography"),
    "messages": ("Mensagens", "Messaging"),
    "vision": ("Visão", "Vision"),
    "goals": ("Objetivos", "Goals"),
    "audience": ("Público", "Audience"),
    "scope": ("Escopo", "Scope"),
    "constraints": ("Restrições", "Constraints"),
    "dependencies": ("Dependências", "Dependencies"),
    "risks": ("Riscos", "Risks"),
    "objective": ("Objetivo", "Objective"),
    "success": ("Critério de sucesso", "Success criterion"),
    "offer": ("Oferta", "Offer"),
    "priority_segment": ("Segmento prioritário", "Priority segment"),
    "acquisition": ("Aquisição", "Acquisition"),
    "pricing": ("Precificação", "Pricing"),
    "process": ("Processo", "Process"),
    "retention": ("Retenção", "Retention"),
    "metrics": ("Métricas", "Metrics"),
    "experiments": ("Experimentos", "Experiments"),
    "prelaunch": ("Pré-lançamento", "Pre-launch"),
    "validation": ("Validação", "Validation"),
    "promotion": ("Divulgação", "Promotion"),
    "launch": ("Lançamento", "Launch"),
    "tracking": ("Acompanhamento", "Tracking"),
    "followup": ("Pós-lançamento", "Follow-up"),
}
STATE_LABELS = {
    "unknown": ("Desconhecido", "Unknown"),
    "suggested": ("Sugestão", "Suggestion"),
    "hypothesis": ("Hipótese", "Hypothesis"),
    "confirmed": ("Confirmado no workspace", "Confirmed in workspace"),
    "included": ("Incluído", "Included"),
    "deferred": ("Adiado", "Deferred"),
    "excluded": ("Excluído", "Excluded"),
    "planned": ("Planejado", "Planned"),
    "doing": ("Em andamento", "In progress"),
    "done": ("Concluído", "Done"),
}


@dataclass(frozen=True)
class Source:
    id: str
    kind: str
    title: str
    version: int | None = None


@dataclass(frozen=True)
class Composition:
    content: str
    fingerprint: str
    missing: list[str]
    references: list[Source]


def compose(db: DB, business, kind: Kind, locale: str) -> Composition:
    lang = 1 if locale == "en" else 0
    title = TITLES[locale][KINDS.index(kind)]
    content = [f"# {title}", business.name, business.objective]
    missing = []
    refs = []
    scope = MODULES.get(kind, set())
    for section in current_sections(db, business.id):
        module, key = section["key"].split(".")
        if module not in scope or section["simulated"]:
            continue
        value = section["body"] or section["source_text"]
        if value and section["state"] != "unknown":
            label = STATE_LABELS[section["state"]][lang]
            name = FIELD_TITLES[key][lang]
            content.append(f"## {name}\n{label}\n\n{value}")
            refs.append(Source(str(section["id"]), "section", section["key"], section["version"]))
            if section["knowledge_id"]:
                refs.append(
                    Source(
                        str(section["knowledge_id"]),
                        "knowledge",
                        name,
                        section["knowledge_version"],
                    )
                )
            if section["source_review"]:
                missing.append("review_source")
    required = {
        "executive": {"model.problem", "model.value"},
        "business": {"model.problem", "model.solution", "model.revenue", "sales.offer"},
        "brand": {"brand.trade_name", "brand.positioning"},
        "product": {"product.vision", "product.scope"},
        "mvp": {"mvp.objective", "mvp.success"},
        "launch": {"launch.audience", "launch.success"},
    }
    present = {reference.title for reference in refs if reference.kind == "section"}
    if required.get(kind, set()) - present:
        missing.append("planning")
    if kind in {"product", "mvp"}:
        items = limited(db, ProductItem, business.id, 100)
        if not items:
            missing.append("items")
        elif kind == "mvp" and not any(item.mvp == "included" for item in items):
            missing.append("included")
        for item in items:
            state = STATE_LABELS[item.mvp if kind == "mvp" else item.state][lang]
            content.append(f"## {item.title}\n{state}\n\n{item.description}\n\n{item.acceptance}")
            refs.append(Source(str(item.id), "item", item.title, item.version))
    if kind == "launch":
        activities = [item for item in limited(db, Task, business.id) if item.phase != "general"]
        if not activities:
            missing.append("activities")
        for item in sorted(activities, key=lambda row: (row.position, row.id)):
            state = STATE_LABELS[item.state][lang]
            time = str(item.due_on) if item.due_on else ""
            content.append(
                f"## {item.title}\n{state} {time}\n\n{item.description}\n\n{item.completion}"
            )
            refs.append(Source(str(item.id), "task", item.title, item.version))
    if kind == "research":
        findings = db.scalars(
            select(Evidence)
            .join(Investigation, Investigation.id == Evidence.investigation_id)
            .where(
                Evidence.business_id == business.id,
                Evidence.review == "accepted",
                Investigation.mode != "test",
                Investigation.simulated.is_(False),
                Investigation.status.in_(["completed", "partial"]),
            )
            .order_by(Evidence.created_at.desc(), Evidence.id)
            .limit(36)
        ).all()
        if not findings:
            missing.append("findings")
        for item in findings:
            content.append(f"- {item.claim} ({item.nature} · {item.stance})\n  {item.limitations}")
            refs.append(Source(str(item.id), "evidence", item.claim[:120]))
    if kind == "financial":
        scenarios = limited(db, Scenario, business.id, 12)
        if not scenarios:
            missing.append("scenarios")
        for item in scenarios:
            revision = db.get(ScenarioRevision, (item.id, item.version))
            refs.append(Source(str(item.id), "scenario", item.title, item.version))
            try:
                plan, forecast = reproduce(revision.engine, revision.assumptions)
            except UnsupportedFinancialEngine:
                missing.append("engine_unavailable")
                content.extend(
                    [
                        f"## {item.title}",
                        f"{revision.engine} — "
                        + ("Motor financeiro indisponível.", "Financial engine unavailable.")[lang],
                    ]
                )
                continue
            if price_sources_changed(db, plan):
                missing.append("review_source")
            currency = revision.currency
            values = (
                (("Investimento e despesas iniciais", "Initial outlay")[lang], forecast["outlay"]),
                (("Capital necessário", "Capital needed")[lang], forecast["required_capital"]),
                (
                    ("Caixa acumulado no fim", "Final cumulative cash flow")[lang],
                    forecast["months"][-1]["cumulative"],
                ),
            )
            if any(value is None for _, value in values):
                missing.append("assumptions")
            unknown = STATE_LABELS["unknown"][lang]
            lines = [
                f"- {label}: {currency + ' ' + value if value is not None else unknown}"
                for label, value in values
            ]
            content.extend([f"## {item.title} · {currency} · {plan.horizon}m", "\n".join(lines)])
    if kind == "brand":
        content.append(
            (
                "Disponibilidade de nome e marca não verificada.",
                "Name and trademark availability unverified.",
            )[lang]
        )

    body = "\n\n".join(content)
    source_payload = json.dumps([asdict(item) for item in refs], ensure_ascii=False, sort_keys=True)
    fingerprint = hashlib.sha256((body + source_payload + repr(missing)).encode()).hexdigest()
    if len(body) > 11000 or document_body_size(body) > DOCUMENT_BYTE_LIMIT:
        missing.append("length")
        body = body[:10800]
        while document_body_size(body) > DOCUMENT_BYTE_LIMIT - 200:
            body = body[: len(body) * 9 // 10]
        body = body.rsplit("\n", 1)[0]
        body += (
            "\n\nMais registros nas áreas de origem.",
            "\n\nMore records are available in the source areas.",
        )[lang]
    return Composition(body, fingerprint, sorted(set(missing)), refs)


def info(row: Document, revision: DocumentRevision, composition: Composition) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "version": revision.version,
        "current_version": row.version,
        "body": revision.content,
        "missing": revision.missing,
        "references": revision.references,
        "origin": revision.origin,
        "stale": revision.fingerprint != composition.fingerprint,
        "created_at": revision.created_at,
        "locale": revision.locale,
    }


def find(db: DB, business_id: UUID, kind: Kind):
    return db.scalar(
        select(Document).where(Document.business_id == business_id, Document.kind == kind)
    )


@router.get("")
def documents(business_id: UUID, db: DB, user: CurrentUser) -> dict:
    business = owned_business(db, user.id, business_id)
    return {
        "archived": business.archived_at is not None,
        "documents": [
            {"kind": row.kind, "version": row.version}
            for row in limited(db, Document, business_id, 8)
        ],
    }


@router.get("/{kind}")
def read_document(
    business_id: UUID,
    kind: Kind,
    db: DB,
    user: CurrentUser,
    version: int | None = Query(default=None, ge=1),
) -> dict:
    business = owned_business(db, user.id, business_id)
    row = find(db, business_id, kind)
    if row is None:
        raise HTTPException(404, detail="builder_record_not_found")
    revision = db.get(DocumentRevision, (row.id, version if version else row.version))
    if revision is None:
        raise HTTPException(404, detail="builder_record_not_found")
    return info(row, revision, compose(db, business, kind, revision.locale))


@router.post("/{kind}/compose")
def compose_document(
    business_id: UUID, kind: Kind, payload: DocumentRequest, db: DB, user: CurrentUser
) -> dict:
    business = writable(db, user, business_id)
    row = find(db, business_id, kind)
    if payload.version != (row.version if row else 0):
        raise HTTPException(409, detail="builder_version_conflict")
    if not row:
        row = Document(business_id=business_id, kind=kind, version=0)
        db.add(row)
    row.version += 1
    db.flush()
    composition = compose(db, business, kind, payload.locale)
    revision = DocumentRevision(
        document_id=row.id,
        version=row.version,
        content=composition.content,
        fingerprint=composition.fingerprint,
        missing=composition.missing,
        origin="composed",
        locale=payload.locale,
        references=[asdict(item) for item in composition.references],
    )
    db.add(revision)
    db.commit()
    return info(row, revision, composition)


@router.patch("/{kind}")
def edit_document(
    business_id: UUID, kind: Kind, payload: DocumentEdit, db: DB, user: CurrentUser
) -> dict:
    business = writable(db, user, business_id)
    row = find(db, business_id, kind)
    if not row or payload.version != row.version:
        raise HTTPException(409, detail="builder_version_conflict")
    previous = db.get(DocumentRevision, (row.id, row.version))
    row.version += 1
    revision = DocumentRevision(
        document_id=row.id,
        version=row.version,
        content=payload.body,
        fingerprint=previous.fingerprint,
        missing=previous.missing,
        locale=previous.locale,
        origin="edited",
        references=previous.references,
    )
    db.add(revision)
    db.commit()
    return info(row, revision, compose(db, business, kind, revision.locale))
