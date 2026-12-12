"""Limits and provenance for an upstream source adapter. This module performs no I/O."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ..inputs import Input
from .contracts import Short, WebAddress, canonical_url

Permission = Literal["granted", "prohibited", "unknown"]


class RetrievalLimits(Input):
    queries: int = Field(ge=1, le=8, strict=True)
    results: int = Field(ge=1, le=40, strict=True)
    received_bytes: int = Field(ge=1, le=256_000, strict=True)
    timeout_ms: int = Field(ge=100, le=30_000, strict=True)
    ceiling_microusd: int = Field(ge=0, le=1_000_000, strict=True)


class Rights(Input):
    basis: WebAddress | None = None
    checked_on: date | None = None
    retain_metadata: Permission = "unknown"
    retain_excerpt: Permission = "unknown"
    export_evidence: Permission = "unknown"
    retention: Literal["session", "through_date", "indefinite", "unknown"] = "unknown"
    retain_until: date | None = None

    @model_validator(mode="after")
    def validate_basis(self):
        if self.basis:
            self.basis = canonical_url(self.basis)
        if "granted" in (self.retain_metadata, self.retain_excerpt, self.export_evidence) and (
            not self.basis or not self.checked_on
        ):
            raise ValueError("Record the basis and date of any rights grant")
        if (self.retention == "through_date") != (self.retain_until is not None):
            raise ValueError("Record a deadline for dated retention")
        return self

    def permits_handoff(self, checked: date, keep_through: date | None) -> bool:
        if (
            self.checked_on is None
            or self.checked_on > checked
            or (keep_through is not None and keep_through < checked)
        ):
            return False
        if (self.retain_metadata, self.retain_excerpt, self.export_evidence) != ("granted",) * 3:
            return False
        return self.retention == "indefinite" or bool(
            self.retain_until and keep_through and self.retain_until >= keep_through
        )


class RetrievedSource(Input):
    url: WebAddress
    discovery_provider: Short | None = None
    consulted_on: date
    method: Literal["discovery_only", "authorized_source"]
    source_rights: Rights | None = None
    # Content here comes from the source, never from the discovery provider's snippet.
    excerpt: Annotated[str, Field(max_length=4000)] = ""

    @model_validator(mode="after")
    def normalize_source(self):
        self.url = canonical_url(self.url)
        if self.method == "discovery_only" and (
            not self.discovery_provider or self.excerpt or self.source_rights
        ):
            raise ValueError("A discovery hit carries no source content or source rights")
        return self

    def permits_evidence(self, checked: date, keep_through: date | None = None) -> bool:
        return bool(
            self.method == "authorized_source"
            and self.excerpt
            and self.consulted_on <= checked
            and self.source_rights
            and self.source_rights.permits_handoff(checked, keep_through)
        )


class RetrievalBatch(Input):
    queries: int = Field(ge=0, strict=True)
    received_bytes: int = Field(ge=0, strict=True)
    elapsed_ms: int = Field(ge=0, strict=True)
    reserved_microusd: int = Field(ge=0, strict=True)
    billed_microusd: int | None = Field(default=None, ge=0, strict=True)
    results: list[RetrievedSource] = Field(max_length=40)

    def verify_limits(self, limits: RetrievalLimits) -> None:
        if (
            (self.results and not self.queries)
            or self.queries > limits.queries
            or len(self.results) > limits.results
            or self.received_bytes > limits.received_bytes
            or sum(len(source.excerpt.encode()) for source in self.results) > self.received_bytes
            or self.elapsed_ms > limits.timeout_ms
            or self.reserved_microusd != limits.ceiling_microusd
            or (self.billed_microusd is not None and self.billed_microusd > self.reserved_microusd)
        ):
            raise ValueError("retrieval_limit")

    @property
    def accounted_microusd(self) -> int:
        return self.reserved_microusd if self.billed_microusd is None else self.billed_microusd
