from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ..research.models import BusinessRecord


class Section(BusinessRecord, Base):
    __tablename__ = "builder_sections"
    __table_args__ = (UniqueConstraint("business_id", "key", name="uq_builder_section_key"),)

    key: Mapped[str] = mapped_column(String(48))
    version: Mapped[int] = mapped_column(Integer)


class SectionRevision(Base):
    __tablename__ = "builder_section_revisions"

    section_id: Mapped[UUID] = mapped_column(
        ForeignKey("builder_sections.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    body: Mapped[str] = mapped_column(String(2000))
    state: Mapped[str] = mapped_column(String(12))
    knowledge_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))
    knowledge_version: Mapped[int | None] = mapped_column(Integer)
    related_versions: Mapped[dict[str, int]] = mapped_column(JSONB())
    evidence_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_evidence.id"))
    segment_id: Mapped[UUID | None] = mapped_column(ForeignKey("builder_segments.id"))
    scenario_id: Mapped[UUID | None] = mapped_column(ForeignKey("builder_scenarios.id"))
    competitor_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_competitors.id"))
    experiment_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_experiments.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Segment(BusinessRecord, Base):
    __tablename__ = "builder_segments"

    name: Mapped[str] = mapped_column(String(120))
    profile: Mapped[str] = mapped_column(String(1000))
    needs: Mapped[str] = mapped_column(String(1000))
    channels: Mapped[str] = mapped_column(String(600))
    value: Mapped[str] = mapped_column(String(1000))
    state: Mapped[str] = mapped_column(String(16))
    evidence_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_evidence.id"))
    hypothesis_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_hypotheses.id"))
    experiment_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_experiments.id"))
    version: Mapped[int] = mapped_column(Integer)


class Persona(BusinessRecord, Base):
    __tablename__ = "builder_personas"

    segment_id: Mapped[UUID] = mapped_column(ForeignKey("builder_segments.id"))
    name: Mapped[str] = mapped_column(String(120))
    profile: Mapped[str] = mapped_column(String(600))
    context: Mapped[str] = mapped_column(String(600))
    needs: Mapped[str] = mapped_column(String(600))
    problems: Mapped[str] = mapped_column(String(600))
    goals: Mapped[str] = mapped_column(String(600))
    behavior: Mapped[str] = mapped_column(String(600))
    barriers: Mapped[str] = mapped_column(String(600))
    decisions: Mapped[str] = mapped_column(String(600))
    willingness: Mapped[str] = mapped_column(String(600))
    channels: Mapped[str] = mapped_column(String(600))
    state: Mapped[str] = mapped_column(String(16))
    evidence_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_evidence.id"))
    hypothesis_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_hypotheses.id"))
    version: Mapped[int] = mapped_column(Integer)


class ProductItem(BusinessRecord, Base):
    __tablename__ = "builder_product_items"

    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(16))
    priority: Mapped[str] = mapped_column(String(12))
    state: Mapped[str] = mapped_column(String(12))
    release: Mapped[str] = mapped_column(String(80))
    mvp: Mapped[str] = mapped_column(String(12))
    acceptance: Mapped[str] = mapped_column(String(1000))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("builder_product_items.id"))
    hypothesis_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_hypotheses.id"))
    risk_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_risks.id"))
    segment_id: Mapped[UUID | None] = mapped_column(ForeignKey("builder_segments.id"))
    version: Mapped[int] = mapped_column(Integer)


class Task(BusinessRecord, Base):
    __tablename__ = "builder_tasks"

    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(12))
    phase: Mapped[str] = mapped_column(String(18))
    priority: Mapped[str] = mapped_column(String(12))
    state: Mapped[str] = mapped_column(String(12))
    position: Mapped[int] = mapped_column(Integer)
    due_on: Mapped[date | None] = mapped_column(Date)
    responsible: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str] = mapped_column(String(160))
    completion: Mapped[str] = mapped_column(String(1000))
    item_id: Mapped[UUID | None] = mapped_column(ForeignKey("builder_product_items.id"))
    risk_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_risks.id"))
    version: Mapped[int] = mapped_column(Integer)


class Dependency(Base):
    __tablename__ = "builder_task_dependencies"
    __table_args__ = (
        CheckConstraint("task_id <> prerequisite_id", name="builder_no_self_dependency"),
    )

    task_id: Mapped[UUID] = mapped_column(
        ForeignKey("builder_tasks.id", ondelete="CASCADE"), primary_key=True
    )
    prerequisite_id: Mapped[UUID] = mapped_column(ForeignKey("builder_tasks.id"), primary_key=True)


class Metric(BusinessRecord, Base):
    __tablename__ = "builder_metrics"

    name: Mapped[str] = mapped_column(String(16))
    value: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    unit: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(12))
    period: Mapped[str] = mapped_column(String(80))
    basis: Mapped[str] = mapped_column(String(600))
    evidence_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_evidence.id"))
    scenario_id: Mapped[UUID | None] = mapped_column(ForeignKey("builder_scenarios.id"))
    version: Mapped[int] = mapped_column(Integer)


class Scenario(BusinessRecord, Base):
    __tablename__ = "builder_scenarios"

    title: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)


class ScenarioRevision(Base):
    __tablename__ = "builder_scenario_revisions"

    scenario_id: Mapped[UUID] = mapped_column(
        ForeignKey("builder_scenarios.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    engine: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    # This immutable payload is emitted only by FinancialScenario.model_dump(mode="json").
    assumptions: Mapped[dict] = mapped_column(JSONB())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Document(BusinessRecord, Base):
    __tablename__ = "builder_documents"
    __table_args__ = (UniqueConstraint("business_id", "kind", name="uq_builder_document_kind"),)

    kind: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer)


class DocumentRevision(Base):
    __tablename__ = "builder_document_revisions"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("builder_documents.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(String(64))
    missing: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    locale: Mapped[str] = mapped_column(String(5))
    origin: Mapped[str] = mapped_column(String(10))
    references: Mapped[list[dict]] = mapped_column(JSONB())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
