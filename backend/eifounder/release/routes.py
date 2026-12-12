import csv
from contextlib import contextmanager
from datetime import timedelta
from io import StringIO
from threading import BoundedSemaphore
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..builder.documents import KINDS, TITLES, Kind, read_document
from ..builder.finance import UnsupportedFinancialEngine, reproduce
from ..builder.models import Scenario, ScenarioRevision, SectionRevision
from ..businesses import owned_business
from ..contracts import Input
from ..db import SessionLocal
from ..founder.models import Knowledge
from ..models import AuthAttempt
from ..research.models import Evidence, EvidenceSource, Investigation, Source
from ..security import CurrentUser, digest, now
from .documents import Block, Span, blocks, docx, pdf
from .package import DOMAINS, make_zip
from .snapshot import export_url, snapshot

router = APIRouter(prefix="/businesses/{business_id}/release")
SLOTS = BoundedSemaphore(2)
LIMIT = 12
TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "csv": "text/csv; charset=utf-8",
    "zip": "application/zip",
}


class DocumentExport(Input):
    version: int
    acknowledge_stale: bool = False


class PackageSelection(Input):
    domains: list[Literal["planning", "finance", "research", "knowledge"]]


@contextmanager
def delivery(user, business_id):
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, detail="export_busy")
    try:
        with SessionLocal.begin() as db:
            owned_business(db, user.id, business_id)
            timestamp = now()
            bucket = digest("deliverables:" + str(user.id))
            row = insert(AuthAttempt).values(
                bucket=bucket, count=1, expires_at=timestamp + timedelta(minutes=1)
            )
            expired = AuthAttempt.expires_at <= timestamp
            if db.scalar(row.on_conflict_do_nothing().returning(AuthAttempt.count)) is None:
                from sqlalchemy import case, update

                count = db.scalar(
                    update(AuthAttempt)
                    .where(AuthAttempt.bucket == bucket, expired | (AuthAttempt.count < LIMIT))
                    .values(
                        count=case((expired, 1), else_=AuthAttempt.count + 1),
                        expires_at=case(
                            (expired, timestamp + timedelta(minutes=1)),
                            else_=AuthAttempt.expires_at,
                        ),
                    )
                    .returning(AuthAttempt.count)
                )
                if count is None:
                    raise HTTPException(429, detail="try_later")
        yield
    finally:
        SLOTS.release()


@contextmanager
def consistent_read(user, business_id):
    with SessionLocal() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        yield db, owned_business(db, user.id, business_id)


def attachment(content: bytes, name: str, kind: str) -> Response:
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(413, detail="export_limit")
    return Response(
        content,
        media_type=TYPES[kind],
        headers={
            "Content-Disposition": f'attachment; filename="{name}.{kind}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def refuse_simulated_references(db, references):
    for ref in references:
        kind = ref["kind"]
        identifier = UUID(ref["id"])
        source = None
        if kind == "knowledge":
            source = db.get(Knowledge, identifier)
        if kind == "section":
            revision = db.get(SectionRevision, (identifier, ref["version"]))
            if revision and revision.knowledge_id:
                source = db.get(Knowledge, revision.knowledge_id)
        evidence = db.get(Evidence, identifier) if kind == "evidence" else None
        if kind == "section" and revision and revision.evidence_id:
            evidence = db.get(Evidence, revision.evidence_id)
        study = db.get(Investigation, evidence.investigation_id) if evidence else None
        if (source and source.simulated) or (study and (study.simulated or study.mode == "test")):
            raise HTTPException(409, detail="export_simulated_content")


def notices(db, business, view):
    pt = view["locale"] == "pt-BR"
    output = [
        Block("body", [Span(business.name)]),
        Block(
            "body",
            [
                Span(
                    ("Versão" if pt else "Version")
                    + f" {view['version']} · "
                    + view["created_at"].isoformat(timespec="seconds")
                    + f" · {view['locale']}"
                )
            ],
        ),
    ]
    if business.demo_only:
        output.insert(
            0,
            Block(
                "body",
                [Span("DEMONSTRAÇÃO FICTÍCIA" if pt else "FICTIONAL DEMONSTRATION", bold=True)],
            ),
        )
    if view["stale"] or view["version"] != view["current_version"]:
        output.append(
            Block(
                "body",
                [
                    Span(
                        "Versão histórica ou desatualizada. Consulte o workspace."
                        if pt
                        else "Historical or outdated version. Review the workspace.",
                        bold=True,
                    )
                ],
            )
        )
    missing = {
        "planning": ("planejamento", "planning"),
        "items": ("itens de produto", "product items"),
        "included": ("itens incluídos no MVP", "items included in MVP"),
        "activities": ("atividades", "activities"),
        "findings": ("evidências revisadas", "reviewed evidence"),
        "scenarios": ("cenários", "scenarios"),
        "assumptions": ("premissas", "assumptions"),
        "review_source": ("fontes a revisar", "sources to review"),
        "length": ("lista de registros abreviada", "record list shortened"),
        "engine_unavailable": ("motor financeiro indisponível", "unavailable financial engine"),
    }
    if view["missing"]:
        values = [missing.get(key, (key, key))[0 if pt else 1] for key in view["missing"]]
        output.append(
            Block(
                "body",
                [
                    Span(
                        ("Informações pendentes" if pt else "Missing information")
                        + " · "
                        + ", ".join(values)
                    )
                ],
            )
        )

    references = []
    if view["references"]:
        references.append(
            Block("h2", [Span("Referências de origem" if pt else "Source references")])
        )
    for ref in view["references"]:
        spans = [
            Span(
                f"{ref['title']} · {ref['id']}"
                + (f" · v{ref['version']}" if ref["version"] else "")
            )
        ]
        references.append(Block("body", spans))
        if ref["kind"] == "scenario":
            revision = db.get(ScenarioRevision, (UUID(ref["id"]), ref["version"]))
            if revision:
                references.append(
                    Block("body", [Span(revision.engine + " · " + revision.currency)])
                )
                if view["kind"] == "financial":
                    for line in revision.assumptions.get("revenues", []):
                        values = [f"{line.get('name', '')} · {line.get('period', '')}"]
                        for key, label in (
                            ("price", ("preço", "price")),
                            ("quantity", ("quantidade", "quantity")),
                            ("growth", ("crescimento %", "growth %")),
                        ):
                            value = line.get(key)
                            unknown = "desconhecido" if pt else "unknown"
                            values.append(
                                f"{label[0 if pt else 1]} {value if value is not None else unknown}"
                            )
                        references.append(Block("body", [Span(" · ".join(values))]))
        if ref["kind"] == "evidence":
            sources = db.scalars(
                select(Source)
                .join(EvidenceSource, Source.id == EvidenceSource.source_id)
                .join(Evidence, Evidence.id == EvidenceSource.evidence_id)
                .where(
                    Evidence.id == UUID(ref["id"]),
                    Evidence.business_id == business.id,
                    Source.business_id == business.id,
                    Source.method != "test",
                )
                .order_by(Source.id)
            )
            for source in sources:
                url = export_url(source.url)
                references.append(
                    Block("body", [Span(source.title or url or source.method, link=url)])
                )
    if view["kind"] == "financial":
        output.append(
            Block(
                "body",
                [
                    Span(
                        "Projeções representam estimativas com base nas premissas registradas."
                        if pt
                        else "Projections are estimates based on the recorded assumptions."
                    )
                ],
            )
        )
    return output, references


@router.post("/documents/{document_kind}/{file_type}")
def document_export(
    business_id: UUID,
    document_kind: Kind,
    file_type: Literal["pdf", "docx"],
    request: DocumentExport,
    user: CurrentUser,
) -> Response:
    if request.version < 1:
        raise HTTPException(422, detail="invalid_input")
    with delivery(user, business_id):
        with consistent_read(user, business_id) as (db, business):
            view = read_document(business_id, document_kind, db, user, request.version)
            if (
                view["stale"] or view["version"] != view["current_version"]
            ) and not request.acknowledge_stale:
                raise HTTPException(409, detail="export_acknowledge_stale")
            refuse_simulated_references(db, view["references"])
            prefix, references = notices(db, business, view)
        title = TITLES[view["locale"]][KINDS.index(document_kind)]
        content = blocks(view["body"])
        if len(content) > 500 or sum(len(row) for block in content for row in block.rows) > 2000:
            raise HTTPException(413, detail="export_limit")
        if (
            content
            and content[0].kind == "h1"
            and "".join(part.text for part in content[0].spans) == title
        ):
            content.pop(0)
        if (
            content
            and content[0].kind == "body"
            and "".join(part.text for part in content[0].spans) == business.name
        ):
            content.pop(0)
        items = [*prefix, *content, *references]
        rendered = (
            pdf(title, items, "Página" if view["locale"] == "pt-BR" else "Page")
            if file_type == "pdf"
            else docx(title, items, view["locale"])
        )
        return attachment(rendered, f"eifounder-{document_kind}-v{request.version}", file_type)


def csv_text(value) -> str:
    if value is None:
        return ""
    value = str(value)
    if value[:1] in {"\t", "\r", "\n"} or value.lstrip("\ufeff \t\r\n").startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def forecast_csv(business, identifier, revision, plan, forecast):
    target = StringIO(newline="")
    writer = csv.writer(target)
    months = forecast["months"]
    columns = list(months[0])
    width = len(columns)
    writer.writerow(["record_type", "key", "value", *columns])

    def data_row(kind, key, value, *, numeric=False):
        writer.writerow(
            [
                kind,
                key,
                "" if value is None else (value if numeric else csv_text(value)),
                *([""] * width),
            ]
        )

    for label, value in (
        ("business", business.name),
        ("business_id", business.id),
        ("scenario_id", identifier),
        ("scenario", plan.title),
        ("kind", plan.kind),
        ("version", revision.version),
        ("engine", revision.engine),
        ("currency", revision.currency),
        ("horizon", plan.horizon),
        ("generated_at", now().isoformat()),
        ("demonstration", str(business.demo_only).lower()),
    ):
        data_row("scenario", label, value)
    for label, value in forecast.items():
        if label not in {"months", "engine"}:
            data_row("summary", label, value, numeric=label != "payback_state")
    data_row("assumption", "initial_cash", plan.initial_cash, numeric=True)
    data_row("assumption", "complete", str(plan.complete).lower())
    for category in ("revenues", "initial", "costs"):
        for index, line in enumerate(getattr(plan, category), start=1):
            for field, value in line.model_dump().items():
                data_row(
                    "assumption",
                    f"{category}.{index}.{field}",
                    value,
                    numeric=field not in {"name", "kind", "category", "period"},
                )
    for month in months:
        writer.writerow(["month", "", "", *(month[key] for key in columns)])
    return target.getvalue().encode("utf-8-sig")


@router.post("/scenarios/{scenario_id}/csv")
def finance_export(
    business_id: UUID,
    scenario_id: UUID,
    request: DocumentExport,
    user: CurrentUser,
) -> Response:
    with delivery(user, business_id):
        with consistent_read(user, business_id) as (db, business):
            scenario = db.scalar(
                select(Scenario).where(
                    Scenario.id == scenario_id, Scenario.business_id == business_id
                )
            )
            revision = (
                db.get(ScenarioRevision, (scenario_id, request.version)) if scenario else None
            )
            if revision is None:
                raise HTTPException(404, detail="builder_record_not_found")
            try:
                plan, forecast = reproduce(revision.engine, revision.assumptions)
            except UnsupportedFinancialEngine:
                raise HTTPException(409, detail="builder_engine_unavailable") from None
            content = forecast_csv(business, scenario_id, revision, plan, forecast)
        return attachment(content, f"eifounder-finance-v{request.version}", "csv")


@router.post("/package")
def project_package(business_id: UUID, request: PackageSelection, user: CurrentUser) -> Response:
    selected = [domain for domain in DOMAINS if domain in request.domains]
    if len(request.domains) != len(selected):
        raise HTTPException(422, detail="invalid_input")
    with delivery(user, business_id):
        with consistent_read(user, business_id) as (db, business):
            manifest, domains = snapshot(db, business, user.locale, selected)
        try:
            archive = make_zip(manifest, domains)
        except ValueError:
            raise HTTPException(413, detail="export_limit") from None
        prefix = "demo-" if manifest.demonstration else ""
        return attachment(archive, f"{prefix}founder-project-package-{manifest.package_id}", "zip")
