from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class Topic(StrEnum):
    PROBLEM = "problem"
    AUDIENCE = "audience"
    VALUE = "value"
    OBJECTIVE = "objective"
    RESOURCE = "resource"
    CONSTRAINT = "constraint"
    HYPOTHESIS = "hypothesis"
    DECISION = "decision"
    RISK = "risk"
    QUESTION = "question"
    OPPORTUNITY = "opportunity"


class Nature(StrEnum):
    EXTERNAL = "external"
    CALCULATION = "calculation"
    ESTIMATE = "estimate"
    DECLARED = "declared"
    INFERENCE = "inference"
    SUGGESTION = "suggestion"
    UNVALIDATED = "unvalidated"
    DECISION = "decision"
    UNKNOWN = "unknown"


def enum_column(enum: type[StrEnum], name: str) -> Enum:
    return Enum(
        *(member.value for member in enum), name=name, native_enum=False, create_constraint=True
    )


class Conversation(Base):
    __tablename__ = "founder_conversations"
    __table_args__ = (
        Index("ix_founder_conversation_business_updated", "business_id", "updated_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "founder_messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "position", name="uq_founder_message_position"),
        CheckConstraint("role in ('user', 'assistant')", name="founder_message_role"),
        CheckConstraint("origin in ('text', 'voice')", name="founder_message_origin"),
        CheckConstraint(
            "status in ('running', 'completed', 'failed', 'interrupted')",
            name="founder_message_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("founder_conversations.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(9))
    origin: Mapped[str] = mapped_column(String(5), default="text")
    status: Mapped[str] = mapped_column(String(11))
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Generation(Base):
    __tablename__ = "founder_generations"
    __table_args__ = (
        UniqueConstraint("conversation_id", "request_id", name="uq_founder_generation_request"),
        Index(
            "uq_founder_generation_active",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
        Index("ix_founder_generation_owner_time", "owner_id", "created_at"),
        Index("ix_founder_generation_business_time", "business_id", "created_at"),
        Index(
            "ix_founder_generation_deadline",
            "deadline",
            postgresql_where=text("status = 'running'"),
        ),
        CheckConstraint(
            "status in ('running', 'completed', 'failed', 'interrupted')",
            name="founder_generation_status",
        ),
        CheckConstraint("mode in ('openai', 'test')", name="founder_generation_mode"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    request_id: Mapped[UUID] = mapped_column(Uuid)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("founder_conversations.id", ondelete="CASCADE")
    )
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    user_message_id: Mapped[UUID] = mapped_column(ForeignKey("founder_messages.id"))
    assistant_message_id: Mapped[UUID] = mapped_column(
        ForeignKey("founder_messages.id"), unique=True
    )
    retry_of_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_generations.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(11))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    error_code: Mapped[str | None] = mapped_column(String(32))
    mode: Mapped[str] = mapped_column(String(6))
    model: Mapped[str] = mapped_column(String(80))
    context_version: Mapped[str] = mapped_column(String(40))
    provider_id: Mapped[str | None] = mapped_column(String(160))
    estimated_input_limit: Mapped[int] = mapped_column(Integer)
    output_limit: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_tokens: Mapped[int | None] = mapped_column(Integer)
    audio_tokens: Mapped[int | None] = mapped_column(Integer)
    reserved_microusd: Mapped[int] = mapped_column(BigInteger)
    estimated_microusd: Mapped[int | None] = mapped_column(BigInteger)
    input_price: Mapped[int] = mapped_column(BigInteger)
    output_price: Mapped[int] = mapped_column(BigInteger)
    price_date: Mapped[str | None] = mapped_column(String(10))


class Knowledge(Base):
    simulated: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    __tablename__ = "founder_knowledge"
    __table_args__ = (
        Index("ix_founder_knowledge_business_updated", "business_id", "updated_at", "id"),
        CheckConstraint("version >= 1", name="founder_knowledge_version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    business_id: Mapped[UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    topic: Mapped[str] = mapped_column(enum_column(Topic, "founder_knowledge_topic"))
    nature: Mapped[str] = mapped_column(enum_column(Nature, "founder_knowledge_nature"))
    title: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(String(1600))
    origin: Mapped[str] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(Integer, default=1)
    decision_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"), index=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Proposal(Base):
    __tablename__ = "founder_proposals"
    __table_args__ = (
        CheckConstraint(
            "status in ('pending', 'accepted', 'rejected')", name="founder_proposal_state"
        ),
        CheckConstraint(
            "(target_id IS NULL) = (target_version IS NULL)", name="founder_proposal_target"
        ),
        CheckConstraint(
            "(decision_id IS NULL) = (decision_version IS NULL)", name="founder_proposal_decision"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    generation_id: Mapped[UUID] = mapped_column(
        ForeignKey("founder_generations.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(enum_column(Topic, "founder_proposal_topic"))
    nature: Mapped[str] = mapped_column(enum_column(Nature, "founder_proposal_nature"))
    title: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(String(1600))
    target_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))
    target_version: Mapped[int | None] = mapped_column(Integer)
    decision_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))
    decision_version: Mapped[int | None] = mapped_column(Integer)
    result_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_knowledge.id"))
    status: Mapped[str] = mapped_column(String(8), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeVersion(Base):
    simulated: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    __tablename__ = "founder_knowledge_versions"

    knowledge_id: Mapped[UUID] = mapped_column(
        ForeignKey("founder_knowledge.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposal_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_proposals.id"), index=True)
    source_message_id: Mapped[UUID | None] = mapped_column(ForeignKey("founder_messages.id"))
    topic: Mapped[str] = mapped_column(enum_column(Topic, "founder_version_topic"))
    nature: Mapped[str] = mapped_column(enum_column(Nature, "founder_version_nature"))
    title: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(String(1600))
    origin: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
