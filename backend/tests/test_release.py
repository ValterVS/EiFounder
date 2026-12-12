import csv
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from conftest import HEADERS, PASSWORD
from docx import Document
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfReader
from sqlalchemy import select
from test_builder import sample
from test_founder import business, conversation, events, send

from eifounder.builder.models import ScenarioRevision
from eifounder.config import Settings, settings
from eifounder.db import SessionLocal
from eifounder.founder.context import prepare
from eifounder.founder.models import Conversation, Generation
from eifounder.main import app
from eifounder.models import Business, User
from eifounder.release.demo import seed
from eifounder.release.package import ROOT, validate
from eifounder.release.pilot import diagnostic
from eifounder.usage import reserve


def write_evidence(name, data):
    if name and (directory := os.getenv("EIFOUNDER_RELEASE_ARTIFACT_DIR")):
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        (target / name).write_bytes(data)


def records(data, name):
    with ZipFile(BytesIO(data)) as archive:
        return json.loads(archive.read(ROOT + name + ".json"))["records"]


def rewrite(data, transform):
    output = BytesIO()
    with ZipFile(BytesIO(data)) as original, ZipFile(output, "w") as archive:
        files = {name: original.read(name) for name in original.namelist()}
        transform(files)
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def test_pdf_and_docx_use_saved_revision_and_disable_remote_loading(client, register):
    register(client)
    root = business(client, "Oficina São João")
    editor = root + "/builder/documents/executive"
    assert client.post(editor + "/compose", json={"version": 0}).status_code == 200
    row = "Uma operação de revisão com período curto e informação fictícia. " * 7
    markdown = (
        "## Revisão de preparação\n\n- Primeiro item\n- Segundo item\n\n"
        "| Item | Estado |\n| --- | --- |\n| Investigação | Hipótese |\n\n"
        "[Referência](https://example.com/) [não seguro](javascript:alert%281%29)\n\n"
        "![Imagem](https://example.com/never-load.png)\n\n" + "\n\n".join([row] * 14)
    )
    assert client.patch(editor, json={"version": 1, "body": markdown}).status_code == 200
    assert client.patch(editor, json={"version": 2, "body": "Conteúdo atual."}).status_code == 200
    export = root + "/release/documents/executive"
    assert client.post(export + "/pdf", json={"version": 2}).status_code == 409
    payload = {"version": 2, "acknowledge_stale": True}
    pdf = client.post(export + "/pdf", json=payload)
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["cache-control"] == "no-store"
    pages = PdfReader(BytesIO(pdf.content)).pages
    text = " ".join(page.extract_text() for page in pages)
    assert len(pages) >= 2 and float(pages[0].mediabox.width) == pytest.approx(595.276)
    assert "Oficina São João" in text and "Investigação" in text and "Página 1" in text
    assert "Versão histórica ou desatualizada" in text and "Conteúdo atual." not in text
    assert b"/JavaScript" not in pdf.content and b"never-load.png" not in pdf.content
    docx = client.post(export + "/docx", json=payload)
    assert docx.status_code == 200
    file = Document(BytesIO(docx.content))
    assert file.tables[0].rows[1].cells[0].text == "Investigação"
    assert any(p.text == "Revisão de preparação" for p in file.paragraphs)
    urls = [link.target_ref for link in file.part.rels.values() if link.is_external]
    assert urls == ["https://example.com/"]
    with TestClient(app, base_url="https://testserver", headers=HEADERS) as outsider:
        assert outsider.post(export + "/pdf", json=payload).status_code == 401
        register(outsider)
        assert outsider.post(export + "/pdf", json=payload).status_code == 404


def test_finance_export_keeps_exact_csv_and_unsupported_engine_is_explicit(client, register):
    register(client)
    root = business(client, "Oficina")
    payload = sample()
    payload["title"] = " =HYPERLINK(1)"
    payload["costs"][0]["name"] = "@Material"
    payload["initial_cash"] = None
    scenario = client.post(root + "/builder/finance/scenarios", json=payload).json()
    identifier = scenario["id"]
    endpoint = root + f"/release/scenarios/{identifier}/csv"
    response = client.post(endpoint, json={"version": 1})
    assert response.status_code == 200
    rows = list(csv.DictReader(StringIO(response.content.decode("utf-8-sig"))))
    numbers = [row for row in rows if row["record_type"] == "month"]
    assert (numbers[0]["operating"], numbers[0]["cumulative"], numbers[1]["balance"]) == (
        "400.00",
        "-350.00",
        "",
    )
    meta = {row["key"]: row["value"] for row in rows if row["record_type"] != "month"}
    assert meta["scenario"].startswith("'=") and meta["costs.1.name"] == "'@Material"
    assert meta["payback_month"] == "2"
    with SessionLocal.begin() as db:
        db.get(ScenarioRevision, (UUID(identifier), 1)).engine = "unavailable-fiction"
    view = client.get(root + "/builder/finance").json()["scenarios"][0]
    assert view["projection"] is None and view["assumptions"] == scenario["assumptions"]
    assert (
        client.post(endpoint, json={"version": 1}).json()["detail"] == "builder_engine_unavailable"
    )
    financial = client.post(root + "/builder/documents/financial/compose", json={"version": 0})
    assert "engine_unavailable" in financial.json()["missing"]
    pack = client.post(root + "/release/package", json={"domains": ["finance"]})
    assert records(pack.content, "finance")[0]["projection"] is None


def test_demo_all_eight_documents_and_selectable_package(client, register):
    email, _ = register(client)
    with SessionLocal.begin() as db:
        owner = db.scalar(select(User).where(User.email == email))
        demo = seed(db, owner)
        assert seed(db, owner).id == demo.id
        identifier = demo.id
    root = f"/api/v1/businesses/{identifier}"
    kinds = ("executive", "business", "research", "financial", "brand", "product", "mvp", "launch")
    for kind in kinds:
        result = client.post(root + f"/release/documents/{kind}/pdf", json={"version": 1})
        assert result.status_code == 200, result.text
        text = " ".join(page.extract_text() for page in PdfReader(BytesIO(result.content)).pages)
        assert "DEMONSTRAÇÃO FICTÍCIA" in text
        if kind in {"executive", "financial", "research", "product"}:
            write_evidence(f"demo-{kind}.pdf", result.content)
    result = client.post(root + "/release/documents/product/docx", json={"version": 1})
    assert result.status_code == 200
    write_evidence("demo-product.docx", result.content)
    package = client.post(
        root + "/release/package",
        json={"domains": ["planning", "research", "finance", "knowledge"]},
    )
    assert package.status_code == 200, package.text
    manifest = validate(package.content)
    assert manifest.demonstration and manifest.business_id == identifier
    joined = records(package.content, "planning")
    assert any(item["kind"] == "item" and item["fields"]["acceptance"] for item in joined)
    assert any(item["kind"] == "evidence" for item in records(package.content, "research"))
    forecast = records(package.content, "finance")[0]
    assert forecast["projection"]["months"][0]["gross"] == "1600.00"
    assert forecast["projection"]["payback_month"] == 2
    write_evidence("demo-founder-project-package.zip", package.content)
    csv_file = client.post(root + f"/release/scenarios/{forecast['id']}/csv", json={"version": 1})
    assert csv_file.status_code == 200
    write_evidence("demo-finance.csv", csv_file.content)
    with ZipFile(BytesIO(package.content)) as archive:
        combined = b"".join(archive.read(name) for name in archive.namelist())
        assert email.encode() not in combined and PASSWORD.encode() not in combined
        assert b"owner_id" not in combined and b"token_hash" not in combined

    reduced = client.post(root + "/release/package", json={"domains": ["planning"]})
    assert reduced.status_code == 200
    assert validate(reduced.content).omitted_domains == ["research", "knowledge", "finance"]
    omitted = [
        ref
        for record in records(reduced.content, "planning")
        for ref in record["references"]
        if ref["status"] == "omitted_by_selection"
    ]
    assert omitted and all(ref["id"] is None for ref in omitted)

    with pytest.raises(ValueError, match="Checksum"):
        validate(
            rewrite(
                package.content,
                lambda files: files.update(
                    {ROOT + "profile.json": files[ROOT + "profile.json"] + b" "}
                ),
            )
        )

    def break_reference(files):
        manifest = json.loads(files[ROOT + "manifest.json"])
        planning = json.loads(files[ROOT + "planning.json"])
        record = next(r for r in planning["records"] if r["references"])
        record["references"][0]["id"] = str(uuid4())
        changed = json.dumps(planning).encode()
        files[ROOT + "planning.json"] = changed
        manifest["files"]["planning.json"] = hashlib.sha256(changed).hexdigest()
        files[ROOT + "manifest.json"] = json.dumps(manifest).encode()

    with pytest.raises(ValueError, match="reference"):
        validate(rewrite(package.content, break_reference))


def test_simulated_origins_stay_out_of_real_context_research_and_package(
    client, register, monkeypatch
):
    register(client)
    root = business(client)
    monkeypatch.setattr(settings, "founder_text_provider", "test")
    monkeypatch.setattr(settings, "founder_allow_test_provider", True)
    chat = conversation(client, root + "/founder")
    first = events(send(client, chat, "SIMULATION_ONLY: análise interna."))
    history = client.get(chat).json()
    proposal = history["proposals"][0]
    assert (
        client.post(
            root + f"/founder/proposals/{proposal['id']}/review", json={"action": "accept"}
        ).status_code
        == 200
    )
    knowledge = client.get(root + "/founder/knowledge").json()[0]
    assert knowledge["simulated"] is True
    assert (
        client.patch(
            root + "/builder/sections/model.problem",
            json={"body": "", "state": "confirmed", "version": 0, "knowledge_id": knowledge["id"]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            root + "/research/investigations",
            json={
                "request_id": str(uuid4()),
                "question": "Verificar hipótese",
                "knowledge_id": knowledge["id"],
            },
        ).status_code
        == 422
    )
    assistant = first[0]["assistant_message_id"]
    assert client.get(root + f"/research/messages/{assistant}/scope").status_code == 422
    package = client.post(root + "/release/package", json={"domains": ["knowledge"]})
    assert package.status_code == 200 and records(package.content, "knowledge") == []
    identifier = UUID(root.rsplit("/", 1)[1])
    with SessionLocal() as db:
        project = db.get(Business, identifier)
        chat_id = db.scalar(select(Conversation.id).where(Conversation.business_id == identifier))
        request = prepare(db, project, chat_id, "Nova pergunta", "pt-BR", "gpt-5-mini", 16000, 200)
        context = json.loads(request.request["input"][0]["content"])
        assert context["knowledge"] == [] and context["recent_history"] == []


def test_conservative_budget_across_midnight_and_release_defaults(client, register, monkeypatch):
    register(client)
    root = business(client)
    monkeypatch.setattr(settings, "founder_text_provider", "test")
    monkeypatch.setattr(settings, "founder_allow_test_provider", True)
    chat = conversation(client, root + "/founder")
    first = events(send(client, chat, "Turno"))[0]
    monday = datetime(2030, 1, 7, tzinfo=UTC)
    with SessionLocal.begin() as db:
        previous = db.get(Generation, UUID(first["generation_id"]))
        previous.mode = "openai"
        previous.created_at = monday - timedelta(minutes=1)
        previous.finished_at = monday + timedelta(minutes=1)
        previous.estimated_microusd, previous.reserved_microusd = None, 80
    monkeypatch.setattr(settings, "founder_global_daily_budget_microusd", 100)
    monkeypatch.setattr(settings, "founder_account_daily_budget_microusd", 100)
    monkeypatch.setattr(settings, "founder_business_daily_budget_microusd", 100)
    with SessionLocal() as db, pytest.raises(HTTPException, match="budget_exceeded"):
        reserve(
            db, previous.business_id, previous.owner_id, "openai", 21, monday + timedelta(minutes=2)
        )
    defaults = Settings(
        database_url="postgresql+psycopg://user:demo@localhost/db",
        _env_file=None,
        founder_text_provider="disabled",
    )
    assert not defaults.founder_allow_external_text and not defaults.founder_allow_external_voice
    with pytest.raises(ValidationError):
        Settings(
            database_url="postgresql+psycopg://user:example@localhost/db",
            _env_file=None,
            release_environment="production",
            founder_text_provider="test",
        )
    assert diagnostic()["authorization_window_ready"] is False


def test_logout_all_requires_password_and_revokes_other_session(client, register):
    email, _ = register(client)
    with TestClient(app, base_url="https://testserver", headers=HEADERS) as second:
        assert (
            second.post(
                "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
            ).status_code
            == 200
        )
        endpoint = "/api/v1/auth/logout-all"
        assert client.post(endpoint, json={"password": "incorrect"}).status_code == 401
        assert client.post(endpoint, json={"password": PASSWORD}).status_code == 204
        assert client.get("/api/v1/auth/me").status_code == 401
        assert second.get("/api/v1/auth/me").status_code == 401


def test_staging_pilot_admits_only_one_budgeted_demo_turn(client, register, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from pydantic import SecretStr

    from eifounder.founder.contracts import TurnInput
    from eifounder.founder.runs import admit
    from eifounder.founder.stream import stream
    from eifounder.release.pilot import PILOT_QUESTION, maximum_reservation, pilot_active
    from eifounder.security import now

    email, _ = register(client)
    request_id = uuid4()
    with SessionLocal.begin() as db:
        owner = db.scalar(select(User).where(User.email == email))
        project = seed(db, owner)
        chat_a = Conversation(business_id=project.id, title="Piloto")
        chat_b = Conversation(business_id=project.id, title="Outro turno")
        db.add_all([chat_a, chat_b])
        db.flush()
        owner_id, business_id, first_chat, second_chat = owner.id, project.id, chat_a.id, chat_b.id
    for key, value in {
        "release_environment": "staging",
        "release_instance_id": "ci-fictional",
        "founder_text_provider": "openai",
        "founder_allow_external_text": True,
        "openai_api_key": SecretStr("test-contract-no-network"),
        "founder_pilot_instance": "ci-fictional",
        "founder_pilot_business_id": business_id,
        "founder_pilot_request_id": request_id,
        "founder_pilot_expires_at": now() + timedelta(minutes=20),
        "founder_pilot_max_microusd": 100000,
        "founder_text_model": "gpt-6.1-terra",
        "founder_allowed_text_models": "gpt-6.1-terra",
        "founder_price_model": "gpt-6.1-terra",
        "founder_price_date": now().date(),
        "founder_input_price_microusd_per_million": 1000000,
        "founder_output_price_microusd_per_million": 5000000,
        "founder_context_limit": 16000,
        "founder_output_tokens": 2000,
        "founder_global_concurrency": 1,
        "founder_account_concurrency": 1,
        "founder_business_concurrency": 1,
        "founder_global_daily_budget_microusd": 10**9,
        "founder_account_daily_budget_microusd": 100000,
        "founder_business_daily_budget_microusd": 100000,
    }.items():
        monkeypatch.setattr(settings, key, value)
    payload = TurnInput(request_id=request_id, content=PILOT_QUESTION)

    def attempt(chat_id, turn=payload):
        with SessionLocal() as db:
            try:
                return admit(
                    db,
                    db.get(Business, business_id),
                    db.get(Conversation, chat_id),
                    db.get(User, owner_id),
                    turn,
                )
            except HTTPException as exc:
                return exc.detail

    assert pilot_active() and maximum_reservation() == 26000
    for key, value in (
        ("release_instance_id", "outro-ambiente"),
        ("founder_pilot_expires_at", now() - timedelta(seconds=1)),
        ("founder_pilot_expires_at", now() + timedelta(seconds=2)),
        ("founder_global_concurrency", 2),
        ("founder_pilot_max_microusd", 25000),
        ("founder_pilot_max_microusd", 100001),
        ("research_allow_external", True),
        ("founder_allow_external_voice", True),
    ):
        with monkeypatch.context() as scope:
            scope.setattr(settings, key, value)
            assert attempt(first_chat) == "intelligence_disabled"
    assert attempt(first_chat, TurnInput(request_id=request_id, content="Outra pergunta")) == (
        "intelligence_disabled"
    )

    with ThreadPoolExecutor(2) as workers:
        results = list(workers.map(attempt, (first_chat, second_chat)))
    assert results.count("intelligence_disabled") == 1
    first = next(result for result in results if not isinstance(result, str))
    admitted_chat = first_chat if first is results[0] else second_chat
    with SessionLocal() as db:
        run = db.get(Generation, first.run_id)
        assert run.reserved_microusd == 26000
    assert first.selection.mode == "openai" and first.pilot
    context = json.loads(first.prepared.request["input"][0]["content"])
    assert context["planning"][0]["revenues"][0]["price"] == "80"
    assert context["locale"] == "pt-BR"
    assert not context["knowledge"] and not context["research"] and not context["recent_history"]

    def blocked_client(**kwargs):
        pytest.fail("The closed authorization must prevent a provider connection")

    monkeypatch.setattr("eifounder.founder.stream.AsyncOpenAI", blocked_client)
    with monkeypatch.context() as scope:
        scope.setattr(settings, "founder_pilot_expires_at", now() - timedelta(seconds=1))

        async def frames():
            return [json.loads(frame) async for frame in stream(first)]

        assert asyncio.run(frames())[-1]["event"] == "error"
        assert attempt(admitted_chat).prepared is None
    rotated = uuid4()
    monkeypatch.setattr(settings, "founder_pilot_request_id", rotated)
    assert attempt(first_chat, TurnInput(request_id=rotated, content=PILOT_QUESTION)) == (
        "intelligence_disabled"
    )
    # The contract test stopped before opening a connection, with no provider charge.
    with SessionLocal.begin() as db:
        run = db.get(Generation, first.run_id)
        assert run.status == "interrupted" and run.reserved_microusd == 26000
        run.mode = "test"
