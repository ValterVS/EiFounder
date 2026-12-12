from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, field_validator

from .models import Journey, Locale

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Objective = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
LoginPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def reject_null_bytes(cls, value: object) -> object:
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("Invalid character")
            value.encode("utf-8")
        return value


class Login(Input):
    email: EmailStr
    password: LoginPassword

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.casefold()
        if len(normalized) > 254:
            raise ValueError("Invalid email length")
        return normalized


class Registration(Login):
    password: NewPassword
    locale: Locale = Locale.PT


class Reauthenticate(Input):
    password: LoginPassword


class Preferences(Input):
    locale: Locale


class Account(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    locale: Locale


class BusinessFields(Input):
    name: Name
    objective: Objective
    description: Description = ""


class NewBusiness(Input):
    name: Name | None = None
    objective: Objective
    description: Description = ""
    journey: Journey


class BusinessDetails(BaseModel):
    demo_only: bool = False
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    objective: str
    description: str
    journey: Journey
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    last_opened_at: datetime | None


class BusinessList(BaseModel):
    businesses: list[BusinessDetails]
    resume_id: UUID | None
