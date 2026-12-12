from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class Locale(StrEnum):
    PT = "pt-BR"
    EN = "en"


class Journey(StrEnum):
    IDEA = "idea"
    DISCOVERY = "discovery"
    EXISTING = "existing"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("locale in ('pt-BR', 'en')", name="user_locale"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    locale: Mapped[str] = mapped_column(String(5), default=Locale.PT, server_default=Locale.PT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SessionRecord(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"

    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Business(Base):
    demo_only: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    __tablename__ = "businesses"

    currency: Mapped[str] = mapped_column(String(3), default="BRL", server_default="BRL")
    __table_args__ = (
        CheckConstraint("journey in ('idea', 'discovery', 'existing')", name="business_journey"),
        CheckConstraint("length(btrim(name)) > 0", name="business_name"),
        CheckConstraint("length(btrim(objective)) > 0", name="business_objective"),
        Index("ix_businesses_owner_archived_updated", "owner_id", "archived_at", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str] = mapped_column(String(600))
    description: Mapped[str] = mapped_column(String(2000), default="", server_default="")
    journey: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
