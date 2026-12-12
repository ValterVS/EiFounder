from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..contracts import Input
from .models import Nature, Topic

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
Turn = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ConversationInput(Input):
    title: Title


class ConversationInfo(Output):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class TurnInput(Input):
    request_id: UUID
    content: Turn | None = None
    retry_of: UUID | None = None

    @model_validator(mode="after")
    def one_action(self):
        if (self.content is None) == (self.retry_of is None):
            raise ValueError("Send content or select one interrupted generation")
        return self


class ProposalFields(Input):
    topic: Topic
    nature: Nature
    title: Title
    content: Content

    @model_validator(mode="after")
    def valid_topic(self):
        required = {
            Topic.HYPOTHESIS: Nature.UNVALIDATED,
            Topic.DECISION: Nature.DECISION,
            Topic.QUESTION: Nature.UNKNOWN,
        }
        if self.topic in required and self.nature != required[self.topic]:
            raise ValueError("Invalid classification for topic")
        if self.nature in required.values() and required.get(self.topic) != self.nature:
            raise ValueError("Invalid topic for classification")
        return self


class Candidate(ProposalFields):
    target_id: UUID | None
    decision_id: UUID | None
    evidence_ids: list[UUID] = Field(default_factory=list, max_length=8)


class Candidates(Input):
    proposals: list[Candidate] = Field(max_length=4)


class Review(Input):
    action: Literal["accept", "reject"]
    edited: ProposalFields | None = None

    @model_validator(mode="after")
    def valid_action(self):
        if self.edited and self.action != "accept":
            raise ValueError("Only accepted proposals can be edited")
        return self


class ProposalInfo(Output):
    evidence_ids: list[UUID] = Field(default_factory=list)
    id: UUID
    topic: Topic
    nature: Nature
    title: str
    content: str
    status: str
    target_id: UUID | None
    target_version: int | None
    result_id: UUID | None
    source_message_id: UUID


class KnowledgeInfo(Output):
    simulated: bool = False
    id: UUID
    version: int
    topic: Topic
    nature: Nature
    title: str
    content: str
    origin: str
    needs_review: bool
    decision_id: UUID | None
    source_message_id: UUID | None
    source_conversation_id: UUID | None
    updated_at: datetime


class MessageInfo(Output):
    id: UUID
    role: str
    origin: str
    status: str
    position: int
    content: str
    created_at: datetime
    generation_id: UUID | None = None


class ConversationHistory(BaseModel):
    messages: list[MessageInfo]
    proposals: list[ProposalInfo]
    has_previous: bool
