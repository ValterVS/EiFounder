from datetime import date
from typing import Annotated, Literal
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

from pydantic import Field, HttpUrl, StringConstraints, TypeAdapter, model_validator

from ..contracts import Input
from ..founder.models import Nature

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]
Detail = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=900)]
Claim = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)]
References = Annotated[list[UUID], Field(max_length=16)]
Category = Literal[
    "market",
    "need",
    "problem",
    "trend",
    "offer",
    "price",
    "barrier",
    "opportunity",
    "risk",
    "gap",
    "market_size",
    "competition",
]
Stance = Literal["supports", "challenges", "context"]
WebAddress = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
http_url = TypeAdapter(HttpUrl)


def canonical_url(value: str) -> str:
    address = http_url.validate_python(value)
    if address.username is not None or address.password is not None:
        raise ValueError("Credentials in URLs are forbidden")
    parts = urlsplit(str(address))
    canonical = urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))
    if len(canonical) > 1200:
        raise ValueError("URL is too long")
    return canonical


class InvestigationInput(Input):
    request_id: UUID
    mode: Literal["manual", "test", "openai"] = "manual"
    question: Question
    segment: Short = ""
    region: Short = ""
    audience: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    objective: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    restrictions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    knowledge_id: UUID | None = None
    message_id: UUID | None = None
    previous_id: UUID | None = None


class SourceInput(Input):
    url: WebAddress
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    publisher: Short | None = None
    published_on: date | None = None
    accessed_on: date | None = None
    source_type: Literal[
        "report", "official", "academic", "company", "interview", "web", "unknown"
    ] = "unknown"
    limitations: Note = ""

    @model_validator(mode="after")
    def safe_address(self):
        self.url = canonical_url(self.url)
        return self


class EvidenceInput(Input):
    claim: Claim
    category: Category
    nature: Nature
    stance: Stance = "context"
    context: Detail = ""
    limitations: Note = ""
    excerpt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    methodology: Detail = ""
    region: Short = ""
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=70)] = ""
    observed_on: date | None = None
    source_ids: References
    decision_id: UUID | None = None

    @model_validator(mode="after")
    def substantiation(self):
        if self.nature == Nature.EXTERNAL and not self.source_ids:
            raise ValueError("External evidence requires sources")
        if self.nature in {Nature.CALCULATION, Nature.ESTIMATE} and not self.methodology:
            raise ValueError("Record the calculation method or assumptions")
        if self.category == "market_size" and (
            not self.methodology
            or not self.region
            or not self.unit
            or not self.observed_on
            or not self.source_ids
        ):
            raise ValueError("Market size needs a method, region, unit, date and source")
        if self.nature == Nature.DECISION:
            raise ValueError("Confirm decisions through the existing workspace review")
        return self


class EvidenceReview(Input):
    review: Literal["accepted", "rejected"]
    review_notes: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)
    ]


class CloseInvestigation(Input):
    summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2400)] = ""
    limitations: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)
    ]


class CompetitorInput(Input):
    name: Name
    website: WebAddress | None = None
    kind: Literal["direct", "indirect", "substitute"]
    region: Short = ""
    segment: Short = ""
    audience: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    offer: Detail = ""
    value: Detail = ""
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    price_status: Literal["unknown", "unpublished", "observed"] = "unknown"
    prices: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    differentiators: Detail = ""
    limitations: Detail = ""
    archived: bool = False
    reviewed_on: date | None = None
    investigation_id: UUID | None = None
    source_ids: References = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_price(self):
        if (self.price_status == "observed") != bool(self.prices):
            raise ValueError("Observed prices must be supplied explicitly")
        if self.price_status == "observed" and (not self.reviewed_on or not self.source_ids):
            raise ValueError("Observed prices require a dated review and sources")
        if self.website:
            self.website = canonical_url(self.website)
        return self


HypothesisState = Literal[
    "unknown", "testing", "partial", "contradicted", "inconclusive", "validated"
]


class HypothesisInput(Input):
    claim: Claim
    category: Literal[
        "problem",
        "demand",
        "audience",
        "willingness_to_pay",
        "channel",
        "value",
        "differentiation",
        "operations",
        "technology",
    ]
    criteria: Note = ""
    state: HypothesisState = "unknown"
    observed: Annotated[str, StringConstraints(strip_whitespace=True, max_length=800)] = ""
    human_review: bool = False
    knowledge_id: UUID | None = None
    evidence_ids: References = Field(default_factory=list)
    version: int | None = Field(default=None, ge=1)


class ExperimentInput(Input):
    hypothesis_id: UUID
    kind: Literal[
        "interviews", "survey", "interest", "pricing", "presale", "prototype", "landing", "channel"
    ]
    state: Literal["planned", "running", "completed", "inconclusive"] = "planned"
    objective: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]
    methodology: Annotated[str, StringConstraints(strip_whitespace=True, max_length=700)] = ""
    audience: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    resources: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    success: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    due_on: date | None = None
    metrics: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    results: Text = ""
    limitations: Detail = ""
    conclusion: Note = ""
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def completed_with_results(self):
        if self.state == "completed" and not (
            self.methodology and self.success and self.results and self.conclusion
        ):
            raise ValueError(
                "Completed experiments require method, criteria, result and conclusion"
            )
        return self


class RiskInput(Input):
    claim: Claim
    category: Literal[
        "market",
        "competition",
        "demand",
        "financial",
        "operational",
        "technical",
        "regulatory",
        "acquisition",
        "dependencies",
    ]
    impact: Literal["unknown", "low", "medium", "high"] = "unknown"
    likelihood: Literal["unknown", "low", "medium", "high"] = "unknown"
    rationale: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    mitigation: Note = ""
    state: Literal["open", "monitoring", "mitigated", "closed"] = "open"
    knowledge_id: UUID | None = None
    hypothesis_id: UUID | None = None
    decision_id: UUID | None = None
    evidence_ids: References = Field(default_factory=list)
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def justify(self):
        if self.likelihood != "unknown" and not self.rationale:
            raise ValueError("Qualitative likelihood requires a rationale")
        return self
