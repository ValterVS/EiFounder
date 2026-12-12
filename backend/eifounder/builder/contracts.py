import json
import re
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from ..contracts import Input
from .finance import MetricValue, Title

Version = Annotated[int, Field(strict=True, ge=1)]
Small = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
Details = Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
SectionText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]

# Stable identifiers consumed by the workspace, documents and contextual selection.
SECTIONS = {
    "model": (
        "problem",
        "solution",
        "value",
        "customers",
        "channels",
        "relationships",
        "revenue",
        "resources",
        "activities",
        "partners",
        "costs",
        "differentiation",
    ),
    "brand": (
        "trade_name",
        "alternatives",
        "slogan",
        "value",
        "positioning",
        "personality",
        "tone",
        "visual",
        "palette",
        "typography",
        "differentiation",
        "messages",
    ),
    "product": (
        "vision",
        "problem",
        "goals",
        "audience",
        "value",
        "scope",
        "constraints",
        "dependencies",
        "risks",
    ),
    "mvp": ("objective", "problem", "audience", "success", "dependencies"),
    "sales": (
        "offer",
        "priority_segment",
        "acquisition",
        "channels",
        "pricing",
        "process",
        "retention",
        "relationships",
        "metrics",
        "experiments",
    ),
    "launch": (
        "prelaunch",
        "validation",
        "audience",
        "promotion",
        "launch",
        "tracking",
        "success",
        "followup",
    ),
}
SECTION_KEYS = frozenset(
    f"{domain}.{code}" for domain, entries in SECTIONS.items() for code in entries
)
DOC_KINDS = ("executive", "business", "research", "financial", "brand", "product", "mvp", "launch")

State = Literal["unknown", "suggested", "hypothesis", "confirmed"]
Priority = Literal["essential", "important", "optional"]


class SectionInput(Input):
    body: SectionText
    state: State
    version: Annotated[int, Field(strict=True, ge=0)]
    knowledge_id: UUID | None = None
    evidence_id: UUID | None = None
    segment_id: UUID | None = None
    scenario_id: UUID | None = None
    competitor_id: UUID | None = None
    experiment_id: UUID | None = None

    @model_validator(mode="after")
    def has_content(self):
        if self.state != "unknown" and not (self.body or self.knowledge_id):
            raise ValueError("Record an interpretation or link to knowledge")
        return self


class Versioned(Input):
    version: Version | None = None


class SegmentInput(Versioned):
    name: Title
    profile: Long = ""
    needs: Long = ""
    channels: Details = ""
    value: Long = ""
    state: Literal["hypothetical", "supported"] = "hypothetical"
    evidence_id: UUID | None = None
    hypothesis_id: UUID | None = None
    experiment_id: UUID | None = None


class PersonaInput(Versioned):
    segment_id: UUID
    name: Title
    profile: Details = ""
    context: Details = ""
    needs: Details = ""
    problems: Details = ""
    goals: Details = ""
    behavior: Details = ""
    barriers: Details = ""
    decisions: Details = ""
    willingness: Details = ""
    channels: Details = ""
    state: Literal["hypothetical", "supported"] = "hypothetical"
    evidence_id: UUID | None = None
    hypothesis_id: UUID | None = None


class ProductInput(Versioned):
    title: Title
    description: Long = ""
    kind: Literal["feature", "functional", "nonfunctional"]
    priority: Priority = "optional"
    state: State = "suggested"
    release: Small = ""
    mvp: Literal["included", "deferred", "excluded"] = "deferred"
    acceptance: Long = ""
    parent_id: UUID | None = None
    hypothesis_id: UUID | None = None
    risk_id: UUID | None = None
    segment_id: UUID | None = None

    @model_validator(mode="after")
    def scope(self):
        if self.mvp == "included" and not self.acceptance:
            raise ValueError("An included item needs a criterion")
        if self.kind != "feature" and self.state == "confirmed" and not self.acceptance:
            raise ValueError("A confirmed requirement needs a criterion")
        if self.kind == "feature" and self.parent_id is not None:
            raise ValueError("A feature cannot have a parent feature")
        return self


class TaskInput(Versioned):
    title: Title
    description: Long = ""
    kind: Literal["phase", "milestone", "activity"] = "activity"
    phase: Literal[
        "general",
        "prelaunch",
        "validation",
        "promotion",
        "launch",
        "tracking",
        "followup",
    ] = "general"
    priority: Priority = "important"
    state: Literal["planned", "doing", "done"] = "planned"
    position: Annotated[int, Field(strict=True, ge=0, le=10000)] = 0
    due_on: date | None = None
    responsible: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    channel: Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)] = ""
    completion: Long = ""
    dependencies: list[UUID] = Field(default_factory=list, max_length=12)
    item_id: UUID | None = None
    risk_id: UUID | None = None

    @model_validator(mode="after")
    def completion_required(self):
        if self.state == "done" and not self.completion:
            raise ValueError("A finished task needs conclusion criteria")
        return self


class MetricInput(Versioned):
    name: Literal["cac", "ltv", "conversion", "churn", "recurring_revenue", "other"]
    value: MetricValue
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    state: Literal["observed", "target", "estimate"]
    period: Small
    basis: Details
    evidence_id: UUID | None = None
    scenario_id: UUID | None = None

    @model_validator(mode="after")
    def basis_required(self):
        if not self.period or not self.basis:
            raise ValueError("Record the period and source or method")
        if self.name in {"churn", "conversion"} and (self.unit != "%" or self.value > 100):
            raise ValueError("Use a percentage between 0 and 100")
        if self.name in {"cac", "ltv", "recurring_revenue"} and self.unit not in {
            "BRL",
            "USD",
            "EUR",
            "GBP",
        }:
            raise ValueError("Use a supported currency")
        return self


class DocumentRequest(Input):
    version: Annotated[int, Field(strict=True, ge=0)]
    locale: Literal["pt-BR", "en"] = "pt-BR"


def document_body_size(value: str) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


DOCUMENT_BYTE_LIMIT = 14000


class DocumentEdit(Input):
    version: Version
    body: Annotated[str, StringConstraints(max_length=11000)]

    @model_validator(mode="after")
    def fits_request(self):
        if document_body_size(self.body) > DOCUMENT_BYTE_LIMIT:
            raise ValueError("Document exceeds the edit size limit")
        return self


def validate_palette(value: str) -> bool:
    return (
        not value
        or all(re.fullmatch(r"#[0-9a-fA-F]{6}", item) for item in value.split())
        and len(value.split()) <= 8
    )
