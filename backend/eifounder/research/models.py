from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ..founder.models import Nature, enum_column


class BusinessRecord:
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Investigation(BusinessRecord, Base):
    simulated: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    __tablename__ = "research_investigations"
    __table_args__ = (
        UniqueConstraint("business_id", "request_id", name="uq_research_request"),
        Index(
            "uq_research_running",
            "business_id",
            unique=True,
            postgresql_where=text("mode <> 'manual' AND status IN ('pending','running')"),
        ),
        Index("ix_research_cost_owner_created", "owner_id", "created_at"),
        CheckConstraint("mode in ('manual','test','openai')", name="research_mode"),
        CheckConstraint(
            "status in ('pending','running','completed','partial','interrupted','failed')",
            name="research_status",
        ),
    )

    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    request_id: Mapped[UUID] = mapped_column(Uuid)
    previous_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_investigations.id"))
    knowledge_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))
    message_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_messages.id"))
    question: Mapped[str] = mapped_column(String(700))
    segment: Mapped[str] = mapped_column(String(160))
    region: Mapped[str] = mapped_column(String(160))
    audience: Mapped[str] = mapped_column(String(200))
    objective: Mapped[str] = mapped_column(String(400))
    restrictions: Mapped[str] = mapped_column(String(400))
    mode: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(12))
    summary: Mapped[str] = mapped_column(String(2400), default="")
    limitations: Mapped[str] = mapped_column(String(1200), default="")
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    tool_calls: Mapped[int | None] = mapped_column(Integer)
    queries: Mapped[int | None] = mapped_column(Integer)
    reserved_microusd: Mapped[int] = mapped_column(BigInteger, default=0)
    estimated_microusd: Mapped[int | None] = mapped_column(BigInteger)


class Source(BusinessRecord, Base):
    __tablename__ = "research_sources"
    __table_args__ = (
        UniqueConstraint("investigation_id", "url", name="uq_research_source_url"),
        CheckConstraint(
            "method in ('manual','provider_listed','provider_opened','test')",
            name="research_source_method",
        ),
    )

    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_investigations.id", ondelete="CASCADE"), index=True
    )
    url: Mapped[str] = mapped_column(String(1200))
    title: Mapped[str | None] = mapped_column(String(200))
    publisher: Mapped[str | None] = mapped_column(String(160))
    published_on: Mapped[date | None] = mapped_column(Date)
    accessed_on: Mapped[date | None] = mapped_column(Date)
    source_type: Mapped[str] = mapped_column(String(20))
    method: Mapped[str] = mapped_column(String(20))
    limitations: Mapped[str] = mapped_column(String(600))


class Evidence(BusinessRecord, Base):
    __tablename__ = "research_evidence"
    __table_args__ = (
        CheckConstraint(
            "review in ('pending','accepted','rejected')", name="research_review_state"
        ),
    )

    investigation_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_investigations.id", ondelete="CASCADE"), index=True
    )
    claim: Mapped[str] = mapped_column(String(900))
    category: Mapped[str] = mapped_column(String(24))
    nature: Mapped[str] = mapped_column(enum_column(Nature, "research_evidence_nature"))
    stance: Mapped[str] = mapped_column(String(16))
    context: Mapped[str] = mapped_column(String(500))
    limitations: Mapped[str] = mapped_column(String(600))
    excerpt: Mapped[str] = mapped_column(String(400))
    methodology: Mapped[str] = mapped_column(String(500))
    region: Mapped[str] = mapped_column(String(160))
    unit: Mapped[str] = mapped_column(String(70))
    observed_on: Mapped[date | None] = mapped_column(Date)
    review: Mapped[str] = mapped_column(String(8), default="pending")
    review_notes: Mapped[str] = mapped_column(String(800), default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))


class EvidenceSource(Base):
    __tablename__ = "research_evidence_sources"
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_evidence.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_sources.id", ondelete="CASCADE"), primary_key=True
    )


class ProposalEvidence(Base):
    __tablename__ = "research_proposal_evidence"
    proposal_id: Mapped[UUID] = mapped_column(
        ForeignKey("founder_proposals.id", ondelete="CASCADE"), primary_key=True
    )
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_evidence.id", ondelete="CASCADE"), primary_key=True
    )


class Competitor(BusinessRecord, Base):
    __tablename__ = "research_competitors"
    __table_args__ = (
        UniqueConstraint("business_id", "identity", name="uq_competitor_business_identity"),
    )

    identity: Mapped[str] = mapped_column(String(450))
    name: Mapped[str] = mapped_column(String(140))
    website: Mapped[str | None] = mapped_column(String(1200))
    kind: Mapped[str] = mapped_column(String(12))
    region: Mapped[str] = mapped_column(String(160))
    segment: Mapped[str] = mapped_column(String(160))
    audience: Mapped[str] = mapped_column(String(200))
    offer: Mapped[str] = mapped_column(String(500))
    value: Mapped[str] = mapped_column(String(500))
    model: Mapped[str] = mapped_column(String(300))
    price_status: Mapped[str] = mapped_column(String(12))
    prices: Mapped[str] = mapped_column(String(300))
    differentiators: Mapped[str] = mapped_column(String(500))
    limitations: Mapped[str] = mapped_column(String(500))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_on: Mapped[date | None] = mapped_column(Date)
    investigation_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_investigations.id"))


class CompetitorSource(Base):
    __tablename__ = "research_competitor_sources"
    competitor_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_competitors.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_sources.id", ondelete="CASCADE"), primary_key=True
    )


class Hypothesis(BusinessRecord, Base):
    __tablename__ = "research_hypotheses"
    __table_args__ = (
        CheckConstraint(
            "state in ('unknown','testing','partial','contradicted','inconclusive','validated')",
            name="hypothesis_state",
        ),
    )

    knowledge_id: Mapped[UUID] = mapped_column(ForeignKey("founder_knowledge.id"), unique=True)
    category: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(14))
    criteria: Mapped[str] = mapped_column(String(600))
    observed: Mapped[str] = mapped_column(String(800))
    version: Mapped[int] = mapped_column(Integer)


class HypothesisChange(Base):
    __tablename__ = "research_hypothesis_changes"

    hypothesis_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_hypotheses.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim: Mapped[str] = mapped_column(String(900))
    category: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(14))
    criteria: Mapped[str] = mapped_column(String(600))
    observed: Mapped[str] = mapped_column(String(800))
    confirmed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HypothesisEvidence(Base):
    __tablename__ = "research_hypothesis_evidence"
    hypothesis_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_hypotheses.id", ondelete="CASCADE"), primary_key=True
    )
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_evidence.id", ondelete="CASCADE"), primary_key=True
    )


class Experiment(BusinessRecord, Base):
    __tablename__ = "research_experiments"

    hypothesis_id: Mapped[UUID] = mapped_column(ForeignKey("research_hypotheses.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(16))
    objective: Mapped[str] = mapped_column(String(400))
    methodology: Mapped[str] = mapped_column(String(700))
    audience: Mapped[str] = mapped_column(String(300))
    resources: Mapped[str] = mapped_column(String(400))
    success: Mapped[str] = mapped_column(String(400))
    hypothesis_claim: Mapped[str] = mapped_column(String(900))
    hypothesis_criteria: Mapped[str] = mapped_column(String(600))
    due_on: Mapped[date | None] = mapped_column(Date)
    metrics: Mapped[str] = mapped_column(String(400))
    results: Mapped[str] = mapped_column(String(900))
    limitations: Mapped[str] = mapped_column(String(500))
    conclusion: Mapped[str] = mapped_column(String(600))
    version: Mapped[int] = mapped_column(Integer)


class Risk(BusinessRecord, Base):
    __tablename__ = "research_risks"

    knowledge_id: Mapped[UUID] = mapped_column(ForeignKey("founder_knowledge.id"), unique=True)
    hypothesis_id: Mapped[UUID | None] = mapped_column(ForeignKey("research_hypotheses.id"))
    decision_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))
    category: Mapped[str] = mapped_column(String(20))
    impact: Mapped[str] = mapped_column(String(8))
    likelihood: Mapped[str] = mapped_column(String(8))
    rationale: Mapped[str] = mapped_column(String(400))
    mitigation: Mapped[str] = mapped_column(String(600))
    state: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer)


class RiskEvidence(Base):
    __tablename__ = "research_risk_evidence"
    risk_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_risks.id", ondelete="CASCADE"), primary_key=True
    )
    evidence_id: Mapped[UUID] = mapped_column(
        ForeignKey("research_evidence.id", ondelete="CASCADE"), primary_key=True
    )
