"""Versioned Founder Project Package contract and standalone verification."""

import argparse
import hashlib
import json
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from pydantic import BaseModel, ConfigDict, Field, ValidationError

VERSION = "1.0.0"
FORMAT = 1
ROOT = "founder-project-package/"
MAX_BYTES = 8 * 1024 * 1024
DOMAINS = ("planning", "research", "knowledge", "finance")
Domain = Literal["profile", "planning", "research", "knowledge", "finance"]

# Fields are an explicit allowlist and part of the 1.x contract. References are separate.
FIELDS = {
    "business": "name objective description journey currency archived",
    "section": "key body source_text state source_review",
    "segment": "name profile needs channels value state",
    "persona": (
        "name profile context needs problems goals behavior barriers decisions "
        "willingness channels state"
    ),
    "item": "title description kind state priority release mvp acceptance",
    "task": (
        "title description kind phase state priority position due_on responsible channel completion"
    ),
    "metric": "name state unit value period basis",
    "study": (
        "question segment region audience objective restrictions mode status summary limitations"
    ),
    "source": "url title publisher published_on accessed_on source_type method limitations",
    "evidence": (
        "claim category nature stance context limitations excerpt methodology region "
        "unit observed_on review review_notes"
    ),
    "competitor": (
        "name website kind region segment audience offer value model price_status "
        "prices differentiators limitations archived reviewed_on"
    ),
    "hypothesis": "category state criteria observed",
    "experiment": (
        "kind state objective methodology audience resources success due_on metrics "
        "results limitations conclusion hypothesis_claim hypothesis_criteria"
    ),
    "risk": "category impact likelihood rationale mitigation state",
    "knowledge": "topic title content nature origin needs_review",
    "scenario": "title kind engine currency price_source_review",
}
RECORD_DOMAINS = {
    "business": "profile",
    "section": "planning",
    "segment": "planning",
    "persona": "planning",
    "item": "planning",
    "task": "planning",
    "metric": "planning",
    "study": "research",
    "source": "research",
    "evidence": "research",
    "competitor": "research",
    "hypothesis": "research",
    "experiment": "research",
    "risk": "research",
    "knowledge": "knowledge",
    "scenario": "finance",
}
Value = str | int | bool | None
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Reference(Contract):
    relation: Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]
    kind: str
    status: Literal["included", "omitted_by_selection", "unavailable", "historical"]
    id: UUID | None = None
    version: int | None = Field(None, ge=1)


class Record(Contract):
    id: UUID
    kind: str
    version: int | None = Field(None, ge=1)
    fields: dict[str, Value]
    references: list[Reference] = Field(max_length=250)
    assumptions: dict | None = None
    projection: dict | None = None


class DomainFile(Contract):
    domain: Domain
    records: list[Record] = Field(max_length=3000)


class Manifest(Contract):
    contract_version: Literal["1.0.0"] = VERSION
    format_version: Literal[1] = FORMAT
    package_id: UUID
    business_id: UUID
    generated_at: datetime
    locale: Literal["pt-BR", "en"]
    currency: Literal["BRL", "USD", "EUR", "GBP"]
    demonstration: bool
    domains: list[Domain]
    omitted_domains: list[Domain]
    files: dict[str, Digest]
    limitations: list[str]
    warnings: list[str]
    unknowns: list[str]


def payload_bytes(value: Contract | dict) -> bytes:
    if isinstance(value, Contract):
        value = value.model_dump(mode="json")
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def schema() -> dict:
    return {
        "manifest": Manifest.model_json_schema(),
        "domain_file": DomainFile.model_json_schema(),
        "fields_by_kind": {kind: fields.split() for kind, fields in FIELDS.items()},
        "domain_by_kind": RECORD_DOMAINS,
        "financial_assumptions": {
            "monthly-decimal-v1": financial_schema(),
        },
    }


def financial_schema():
    from ..builder.finance import FinancialScenario

    return FinancialScenario.model_json_schema()


def make_zip(manifest: Manifest, domains: dict[str, DomainFile]) -> bytes:
    files = {f"{name}.json": payload_bytes(domain) for name, domain in domains.items()}
    manifest.files = {name: hashlib.sha256(value).hexdigest() for name, value in files.items()}
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for name, content in {"manifest.json": payload_bytes(manifest), **files}.items():
            archive.writestr(ROOT + name, content)
    data = stream.getvalue()
    validate(data)
    return data


def validate(data: bytes) -> Manifest:
    if len(data) > MAX_BYTES:
        raise ValueError("Package exceeds size limit")
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if (
            len(names) != len(set(names))
            or len(names) > len(DOMAINS) + 2
            or sum(entry.file_size for entry in entries) > MAX_BYTES
            or ROOT + "manifest.json" not in names
        ):
            raise ValueError("Invalid package file list or size")
        info = Manifest.model_validate_json(archive.read(ROOT + "manifest.json"))
        included, omitted = set(info.domains), set(info.omitted_domains)
        if (
            len(included) != len(info.domains)
            or len(omitted) != len(info.omitted_domains)
            or included & omitted
            or included | omitted != {"profile", *DOMAINS}
            or "profile" not in included
            or info.generated_at.utcoffset() is None
        ):
            raise ValueError("Invalid domain selection or timestamp")
        if set(info.files) != {f"{domain}.json" for domain in included} or set(names) != {
            ROOT + "manifest.json",
            *(ROOT + name for name in info.files),
        }:
            raise ValueError("Manifest does not enumerate the package")
        index = {}
        for name, checksum in info.files.items():
            value = archive.read(ROOT + name)
            if hashlib.sha256(value).hexdigest() != checksum:
                raise ValueError(f"Checksum mismatch for {name}")
            domain = DomainFile.model_validate_json(value)
            if f"{domain.domain}.json" != name:
                raise ValueError("Domain file and name disagree")
            for record in domain.records:
                if (
                    record.id in index
                    or RECORD_DOMAINS.get(record.kind) != domain.domain
                    or set(record.fields) != set(FIELDS[record.kind].split())
                ):
                    raise ValueError("Invalid record fields, type, or duplicated identifier")
                index[record.id] = record
                verify_financial(record)
        profile = index.get(info.business_id)
        if not profile or profile.kind != "business" or profile.fields["currency"] != info.currency:
            raise ValueError("Manifest and business profile disagree")
        if sum(record.kind == "business" for record in index.values()) != 1:
            raise ValueError("Expected one profile")
        for record in index.values():
            for ref in record.references:
                domain = RECORD_DOMAINS.get(ref.kind)
                if not domain:
                    raise ValueError("Unknown reference kind")
                if ref.status in {"omitted_by_selection", "unavailable"}:
                    if ref.id is not None or ref.version is not None:
                        raise ValueError("A withheld reference cannot carry an identifier")
                    if (ref.status == "omitted_by_selection") != (domain in omitted):
                        raise ValueError("Reference contradicts selected domains")
                    continue
                target = index.get(ref.id)
                if not target or target.kind != ref.kind:
                    raise ValueError("Broken internal reference")
                if ref.status == "historical":
                    if (
                        ref.version is None
                        or target.version is None
                        or ref.version >= target.version
                    ):
                        raise ValueError("Invalid historical reference")
                elif ref.version is not None and target.version != ref.version:
                    raise ValueError("Reference revision mismatch")
    return info


def verify_financial(record: Record):
    from ..builder.finance import UnsupportedFinancialEngine, reproduce

    if record.kind != "scenario":
        if record.assumptions is not None or record.projection is not None:
            raise ValueError("Only scenarios may contain projections")
        return
    engine = record.fields["engine"]
    if not isinstance(engine, str) or record.assumptions is None:
        raise ValueError("Expected versioned financial assumptions")
    try:
        _, projection = reproduce(engine, record.assumptions)
    except UnsupportedFinancialEngine:
        projection = None
    if (
        projection != record.projection
        or record.assumptions.get("title") != record.fields["title"]
        or record.assumptions.get("kind") != record.fields["kind"]
    ):
        raise ValueError("Invalid financial forecast")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--schema", action="store_true")
    args = parser.parse_args()
    if args.schema:
        print(payload_bytes(schema()).decode(), end="")
        return
    if not args.file:
        parser.error("Provide a ZIP or --schema")
    try:
        with args.file.open("rb") as source:
            info = validate(source.read(MAX_BYTES + 1))
    except (OSError, ValueError, BadZipFile, ValidationError, NotImplementedError):
        parser.exit(1, "Invalid or unsupported Founder Project Package\n")
    print(f"Valid Founder Project Package {info.contract_version} · {info.package_id}")


if __name__ == "__main__":
    main()
