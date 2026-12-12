from copy import deepcopy
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from ..builder.finance import UnsupportedFinancialEngine, reproduce
from ..builder.models import (
    Dependency,
    Metric,
    Persona,
    ProductItem,
    Scenario,
    ScenarioRevision,
    Segment,
    Task,
)
from ..builder.routes import current_sections, price_sources_changed
from ..founder.models import Knowledge
from ..research.models import (
    Competitor,
    CompetitorSource,
    Evidence,
    EvidenceSource,
    Experiment,
    Hypothesis,
    HypothesisEvidence,
    Investigation,
    Risk,
    RiskEvidence,
    Source,
)
from ..security import now
from .documents import safe_link
from .package import DOMAINS, FIELDS, RECORD_DOMAINS, DomainFile, Manifest, Record, Reference

PLANNING = {
    "segment": (Segment, "evidence hypothesis experiment"),
    "persona": (Persona, "segment evidence hypothesis"),
    "item": (ProductItem, "parent hypothesis risk segment"),
    "task": (Task, "item risk"),
    "metric": (Metric, "evidence scenario"),
}
RESEARCH = {
    "study": (Investigation, "previous knowledge"),
    "source": (Source, "investigation"),
    "evidence": (Evidence, "investigation decision"),
    "competitor": (Competitor, "investigation"),
    "hypothesis": (Hypothesis, "knowledge"),
    "experiment": (Experiment, "hypothesis"),
    "risk": (Risk, "knowledge hypothesis decision"),
}
ALIASES = {"investigation": "study", "previous": "study", "decision": "knowledge", "parent": "item"}
RELATIONS = [
    (Dependency.task_id, Dependency.prerequisite_id, "task", "prerequisite", "task"),
    (CompetitorSource.competitor_id, CompetitorSource.source_id, "competitor", "source", "source"),
    (EvidenceSource.evidence_id, EvidenceSource.source_id, "evidence", "source", "source"),
    (
        HypothesisEvidence.hypothesis_id,
        HypothesisEvidence.evidence_id,
        "hypothesis",
        "evidence",
        "evidence",
    ),
    (RiskEvidence.risk_id, RiskEvidence.evidence_id, "risk", "evidence", "evidence"),
]


def clean(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def export_url(value):
    url = safe_link(value) if value else None
    return urlsplit(url)._replace(query="", fragment="").geturl() if url else None


def attributes(kind, row):
    values = {key: clean(getattr(row, key)) for key in FIELDS[kind].split()}
    for name in ("url", "website"):
        if name in values:
            values[name] = export_url(values[name])
    if "responsible" in values:
        values["responsible"] = None
    return values


def snapshot(db, business, locale, selected):
    domains = {"profile": DomainFile(domain="profile", records=[])}
    domains.update({domain: DomainFile(domain=domain, records=[]) for domain in selected})
    warnings, unknowns = set(), set()
    pending = {}
    index = {}

    def add(kind, identifier, fields, version=None, **financial):
        row = Record(
            id=identifier, kind=kind, version=version, fields=fields, references=[], **financial
        )
        domains[RECORD_DOMAINS[kind]].records.append(row)
        index[identifier] = row
        pending[identifier] = []

    def link(origin, relation, target, version=None, kind=None):
        if target:
            pending[origin].append(
                (relation, kind or ALIASES.get(relation, relation), target, version)
            )

    def rows(model, cap=1500):
        found = db.scalars(
            select(model).where(model.business_id == business.id).order_by(model.id).limit(cap + 1)
        ).all()
        if len(found) > cap:
            raise HTTPException(413, detail="export_limit")
        return found

    business_fields = {
        key: getattr(business, key) for key in FIELDS["business"].split() if key != "archived"
    }
    add("business", business.id, business_fields | {"archived": business.archived_at is not None})
    if "knowledge" in selected:
        for row in rows(Knowledge, 400):
            if not row.simulated:
                add("knowledge", row.id, attributes("knowledge", row), row.version)
                link(row.id, "decision", row.decision_id)
                if row.needs_review:
                    warnings.add("knowledge_requires_review")

    if "planning" in selected:
        for section in current_sections(db, business.id):
            if section["simulated"]:
                warnings.add("simulated_content_excluded")
                continue
            fields = {key: section[key] for key in FIELDS["section"].split()}
            if "knowledge" not in selected:
                fields["source_text"] = None
            add("section", section["id"], fields, section["version"])
            for key in ("knowledge", "evidence", "segment", "scenario", "competitor", "experiment"):
                identifier = f"{key}_id"
                version = (
                    section["knowledge_version"]
                    if key == "knowledge"
                    else (section["reference_versions"].get(identifier))
                )
                link(section["id"], key, section[identifier], version)
            if section["source_review"]:
                warnings.add("planning_requires_review")
        for kind, (model, links) in PLANNING.items():
            for row in rows(model, 100):
                add(kind, row.id, attributes(kind, row), row.version)
                for key in links.split():
                    link(row.id, key, getattr(row, key + "_id"))

    if "research" in selected:
        for kind, (model, links) in RESEARCH.items():
            for row in rows(model):
                study_id = getattr(row, "investigation_id", None)
                if study_id and (
                    (study := db.get(Investigation, study_id)).mode == "test" or study.simulated
                ):
                    warnings.add("simulated_content_excluded")
                    continue
                knowledge_id = getattr(row, "knowledge_id", None)
                if knowledge_id and db.get(Knowledge, knowledge_id).simulated:
                    warnings.add("simulated_content_excluded")
                    continue
                if (kind == "study" and (row.mode == "test" or row.simulated)) or (
                    kind == "source" and row.method == "test"
                ):
                    warnings.add("simulated_content_excluded")
                    continue
                if kind == "experiment":
                    hypothesis = db.get(Hypothesis, row.hypothesis_id)
                    if db.get(Knowledge, hypothesis.knowledge_id).simulated:
                        warnings.add("simulated_content_excluded")
                        continue
                values = attributes(kind, row)
                if kind == "experiment" and "knowledge" not in selected:
                    values["hypothesis_claim"] = ""
                add(kind, row.id, values, getattr(row, "version", None))
                for key in links.split():
                    link(row.id, key, getattr(row, key + "_id"))

    if "finance" in selected:
        for scenario in rows(Scenario, 12):
            revision = db.get(ScenarioRevision, (scenario.id, scenario.version))
            assumptions = deepcopy(revision.assumptions)
            for line in assumptions.get("revenues", []):
                ref = line.pop("price_source_id", None)
                version = line.pop("price_source_version", None)
                if ref:
                    pending.setdefault(scenario.id, []).append((ref, version))
            pricing = pending.pop(scenario.id, [])
            needs_review = False
            try:
                plan, projection = reproduce(revision.engine, revision.assumptions)
                needs_review = price_sources_changed(db, plan)
                if needs_review:
                    warnings.add("price_requires_review")
                if projection["required_capital"] is None or any(
                    v is None for v in projection["months"][-1].values()
                ):
                    unknowns.add("financial_indicators")
            except UnsupportedFinancialEngine:
                projection = None
                unknowns.add("financial_engine_unavailable")
            add(
                "scenario",
                scenario.id,
                {
                    "title": revision.assumptions.get("title"),
                    "kind": revision.assumptions.get("kind"),
                    "engine": revision.engine,
                    "currency": revision.currency,
                    "price_source_review": needs_review,
                },
                scenario.version,
                assumptions=assumptions,
                projection=projection,
            )
            from uuid import UUID

            for ref, version in pricing:
                link(scenario.id, "price_source", UUID(ref), version, "section")

    for source_id, target_id, kind, relation, target_kind in RELATIONS:
        origins = [row.id for row in index.values() if row.kind == kind]
        for first, second in db.execute(
            select(source_id, target_id)
            .where(source_id.in_(origins))
            .order_by(source_id, target_id)
        ):
            link(first, relation, second, kind=target_kind)

    for identifier, record in index.items():
        for relation, kind, target_id, version in pending[identifier]:
            target = index.get(target_id)
            if RECORD_DOMAINS[kind] not in domains:
                status, target_id, version = "omitted_by_selection", None, None
            elif (
                target is None
                or target.kind != kind
                or (version is not None and (target.version is None or target.version < version))
            ):
                status, target_id, version = "unavailable", None, None
                warnings.add("reference_unavailable")
            elif version is not None and target.version != version:
                status = "historical"
                warnings.add("reference_is_historical")
            else:
                status = "included"
            record.references.append(
                Reference(
                    relation=relation, kind=kind, status=status, id=target_id, version=version
                )
            )
        if record.kind == "hypothesis" and record.fields["state"] == "validated":
            if any(
                ref.kind == "evidence"
                and ref.status == "included"
                and index[ref.id].fields["stance"] == "challenges"
                and index[ref.id].fields["review"] == "accepted"
                for ref in record.references
            ):
                record.fields["state"] = "inconclusive"
                warnings.add("contradictory_hypothesis_requires_review")
        if any(value is None or value == "unknown" for value in record.fields.values()):
            unknowns.add(record.kind)
    for domain, content in domains.items():
        if not content.records:
            unknowns.add(f"{domain}_empty")

    manifest = Manifest(
        package_id=uuid4(),
        business_id=business.id,
        generated_at=now(),
        locale=locale,
        currency=business.currency,
        demonstration=business.demo_only,
        domains=list(domains),
        omitted_domains=[domain for domain in DOMAINS if domain not in selected],
        files={},
        unknowns=sorted(unknowns),
        warnings=sorted(warnings),
        limitations=[
            "current_snapshot_with_version_references",
            "financial_projections_are_estimates",
            "research_review_is_not_independent_verification",
            "urls_exclude_queries_and_fragments",
            "private_account_data_and_conversations_excluded",
        ],
    )
    return manifest, domains
