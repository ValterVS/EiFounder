import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from time import sleep
from uuid import UUID, uuid4

import pytest
from conftest import HEADERS
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from eifounder.businesses import owned_business
from eifounder.config import settings
from eifounder.db import SessionLocal
from eifounder.founder.contracts import Candidate, TurnInput
from eifounder.founder.engine import Completion, Delta, TestProvider, input_bound
from eifounder.founder.models import Conversation, Generation, KnowledgeVersion
from eifounder.founder.runs import admit
from eifounder.founder.stream import finalize
from eifounder.main import app
from eifounder.models import User
from eifounder.security import now


@pytest.fixture
def test_provider(monkeypatch):
    monkeypatch.setattr(settings, "founder_text_provider", "test")
    monkeypatch.setattr(settings, "founder_allow_test_provider", True)
    monkeypatch.setattr(settings, "founder_allow_external_text", False)
    monkeypatch.setattr(settings, "founder_allow_external_voice", False)
    monkeypatch.setattr(settings, "founder_account_minute_requests", 25)


def business(client, name="Founder test"):
    response = client.post(
        "/api/v1/businesses",
        json={
            "name": name,
            "objective": "Entender o problema",
            "journey": "discovery",
        },
    )
    assert response.status_code == 201, response.json()
    return "/api/v1/businesses/" + response.json()["id"]


def conversation(client, base, title="Primeira conversa"):
    response = client.post(base + "/conversations", json={"title": title})
    assert response.status_code == 201, response.json()
    return base + "/conversations/" + response.json()["id"]


def send(client, path, content=None, **options):
    payload = {"request_id": str(uuid4()), **options}
    if content is not None:
        payload["content"] = content
    return client.post(path + "/turns", json=payload)


def events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/x-ndjson"
    return [json.loads(line) for line in response.text.splitlines()]


def test_history_stream_replay_and_proposal_review(client, register, test_provider):
    register(client)
    base = business(client) + "/founder"
    path = conversation(client, base)
    assert client.get(base + "/status").json()["text"] == "test"
    assert client.patch(path, json={"title": "Uma conversa"}).json()["title"] == "Uma conversa"
    request_id = str(uuid4())
    frames = events(send(client, path, "Há filas para retirar encomendas", request_id=request_id))
    assert [event["event"] for event in frames] == ["start", "delta", "delta", "done"]
    assert frames[-1]["status"] == "completed"
    replay = events(send(client, path, "Há filas para retirar encomendas", request_id=request_id))
    assert replay[0]["replayed"]
    assert replay[0]["generation_id"] == frames[0]["generation_id"]
    assert send(client, path, "outra", request_id=request_id).status_code == 409
    history = client.get(path).json()
    assert [row["role"] for row in history["messages"]] == ["user", "assistant"]
    assert history["messages"][-1]["status"] == "completed"
    proposal = history["proposals"][0]
    assert proposal["source_message_id"] == history["messages"][0]["id"]
    assert client.get(base + "/knowledge").json() == []
    review = base + "/proposals/" + proposal["id"] + "/review"
    accepted = client.post(
        review,
        json={
            "action": "accept",
            "edited": {
                "topic": "problem",
                "nature": "declared",
                "title": "Filas na retirada",
                "content": "A retirada leva 20 minutos.",
            },
        },
    )
    assert accepted.status_code == 200
    assert client.post(review, json={"action": "accept"}).status_code == 200
    assert client.post(review, json={"action": "reject"}).status_code == 409
    knowledge = client.get(base + "/knowledge").json()
    assert knowledge[0]["title"] == "Filas na retirada"
    assert knowledge[0]["version"] == 1
    assert knowledge[0]["origin"] == "user_edited"
    assert knowledge[0]["source_conversation_id"] == path.split("/")[-1]
    other = conversation(client, base, "Outra conversa")
    events(send(client, other, "Qual é o próximo passo?"))
    rejected = client.get(other).json()["proposals"][0]
    rejected_path = base + "/proposals/" + rejected["id"] + "/review"
    assert client.post(rejected_path, json={"action": "reject"}).json()["status"] == "rejected"
    assert len(client.get(base + "/knowledge").json()) == 1
    usage = client.get(base + "/usage").json()
    assert len(usage["runs"]) == 2
    assert usage["runs"][0]["input_tokens"] is None
    assert usage["runs"][0]["estimated_microusd"] is None


def test_isolation_scoped_operations_and_voice_gate(client, register, test_provider, monkeypatch):
    register(client)
    root = business(client)
    base = root + "/founder"
    path = conversation(client, base)
    turn = events(send(client, path, "Conteúdo reservado"))[0]
    generation = turn["generation_id"]
    proposal = client.get(path).json()["proposals"][0]["id"]
    other_business = business(client, "Limite do mesmo usuário") + "/founder"
    cross_path = other_business + "/conversations/" + path.split("/")[-1]
    cross_proposal = other_business + "/proposals/" + proposal + "/review"
    assert client.get(cross_path).status_code == 404
    assert client.patch(cross_path, json={"title": "Acesso indevido"}).status_code == 404
    assert send(client, cross_path, "impossível").status_code == 404
    assert client.post(cross_proposal, json={"action": "accept"}).status_code == 404
    assert client.post(cross_path + f"/generations/{generation}/cancel", json={}).status_code == 404
    assert client.post(cross_path + "/voice", json={}).status_code == 404
    assert not client.get(other_business + "/usage").json()["runs"]

    with TestClient(app, base_url="https://testserver", headers=HEADERS) as outsider:
        assert outsider.get(base + "/status").status_code == 401
        assert send(outsider, path, "impossível").status_code == 401
        register(outsider)
        for endpoint in (base + "/conversations", base + "/usage", base + "/knowledge", path):
            assert outsider.get(endpoint).status_code == 404
        review = base + "/proposals/" + proposal + "/review"
        assert outsider.post(review, json={"action": "reject"}).status_code == 404
        assert outsider.post(path + "/voice", json={}).status_code == 404

    with TestClient(app, base_url="https://testserver", cookies=client.cookies) as other:
        assert (
            other.post(
                path + "/turns",
                json={
                    "request_id": str(uuid4()),
                    "content": "bloqueada",
                },
            ).status_code
            == 403
        )
    assert send(client, path.replace(path.split("/")[-1], "invalid"), "input").status_code == 422
    assert (
        client.post(
            path + "/turns",
            json={
                "request_id": str(uuid4()),
                "content": "Texto",
                "owner_id": str(uuid4()),
            },
        ).status_code
        == 422
    )
    assert client.post(path + "/voice", json={}).json()["detail"] == "voice_disabled"
    monkeypatch.setattr(settings, "founder_allow_external_voice", True)
    assert client.post(path + "/voice", json={}).json()["detail"] == "voice_safety_blocked"
    assert client.post(root + "/archive", json={}).status_code == 200
    assert send(client, path, "bloqueada").json()["detail"] == "business_archived"
    assert client.post(path + "/voice", json={}).status_code == 409
    assert client.get(path).status_code == 200


def test_failure_retry_cancellation_and_lease(client, register, test_provider, monkeypatch):
    register(client)
    base = business(client) + "/founder"
    path = conversation(client, base)
    failed = events(send(client, path, "[test:failure]"))
    assert failed[-1]["event"] == "error"
    assert not client.get(path).json()["proposals"]
    failed_id = failed[0]["generation_id"]
    retry = events(send(client, path, retry_of=failed_id))
    assert retry[0]["user_message_id"] == failed[0]["user_message_id"]
    assert send(client, path, retry_of=failed_id).status_code == 409
    assert [m["role"] for m in client.get(path).json()["messages"]] == [
        "user",
        "assistant",
        "assistant",
    ]

    second_path = conversation(client, base, "Concorrência")
    monkeypatch.setattr(settings, "founder_business_concurrency", 1)
    request_id = str(uuid4())
    with ThreadPoolExecutor() as executor:
        paused = executor.submit(send, client, path, "[test:pause]", request_id=request_id)
        with TestClient(
            app, base_url="https://testserver", headers=HEADERS, cookies=client.cookies
        ) as reconnect:
            running = None
            for _ in range(100):
                candidate = reconnect.get(path).json()["messages"][-1]
                if candidate["status"] == "running":
                    running = candidate
                    break
                sleep(0.03)
            assert running is not None
            assert send(reconnect, path, "concurrente").status_code == 409
            assert send(reconnect, second_path, "outro fluxo").status_code == 429
            replay = events(send(reconnect, path, "[test:pause]", request_id=request_id))
            assert replay[-1] == {"event": "replay", "status": "running"}
            assert (
                reconnect.post(
                    path + "/generations/" + running["generation_id"] + "/cancel", json={}
                ).status_code
                == 204
            )
        assert events(paused.result(timeout=5))[-1]["status"] == "interrupted"
    history = client.get(path).json()
    assert history["messages"][-1]["status"] == "interrupted"
    assert history["messages"][-1]["content"]
    with SessionLocal.begin() as db:
        run = db.get(Generation, UUID(running["generation_id"]))
        run.status = "running"
        run.deadline = now() - timedelta(seconds=1)
    assert client.get(path).json()["messages"][-1]["status"] == "interrupted"


def test_context_uses_approved_business_knowledge_with_bounded_recent_history(
    client, register, test_provider, monkeypatch
):
    register(client)
    base = business(client) + "/founder"
    path = conversation(client, base)
    events(send(client, path, "Fila na retirada"))
    proposal = client.get(path).json()["proposals"][0]["id"]
    assert (
        client.post(
            base + "/proposals/" + proposal + "/review", json={"action": "accept"}
        ).status_code
        == 200
    )
    recorded = []

    async def capture(_self, request):
        recorded.append(request)
        yield Delta("Resposta")
        yield Completion(None, [])

    monkeypatch.setattr(TestProvider, "events", capture)
    private = business(client, "Empresa isolada") + "/founder"
    other = conversation(client, private)
    events(send(client, other, "Contexto local"))
    separate = conversation(client, base, "Outro contexto")
    for index in range(4):
        events(send(client, separate, f"Mensagem {index} " + "a" * 3200))
    strict = json.loads(recorded[-1]["input"][0]["content"])
    unshared = json.loads(recorded[0]["input"][0]["content"])
    assert unshared["knowledge"] == []
    assert strict["recent_history"]
    assert len(strict["recent_history"]) < 6
    assert strict["knowledge"][0]["content"] == "Fila na retirada"
    assert strict["business"]["journey"] == "discovery"
    assert all(input_bound(request) <= settings.founder_context_limit for request in recorded)


def test_decision_changes_flag_dependents_and_conflict(
    client, register, test_provider, monkeypatch
):
    register(client)
    base = business(client) + "/founder"
    path = conversation(client, base)
    emitted = {}

    async def propose(_self, _request):
        yield Delta("Proposta para revisão")
        yield Completion(None, [Candidate.model_validate(emitted)])

    monkeypatch.setattr(TestProvider, "events", propose)
    emitted.update(
        topic="decision",
        nature="decision",
        title="Decisão",
        content="Escolher A",
        target_id=None,
        decision_id=None,
    )

    def suggest():
        events(send(client, path, "Anotar " + str(uuid4())))
        result = client.get(path).json()["proposals"][-1]
        return base + "/proposals/" + result["id"] + "/review"

    assert client.post(suggest(), json={"action": "accept"}).status_code == 200
    decision = client.get(base + "/knowledge").json()[0]["id"]
    emitted.update(
        topic="risk",
        nature="inference",
        title="Dependência",
        content="Prazo incerto",
        target_id=None,
        decision_id=decision,
    )
    assert client.post(suggest(), json={"action": "accept"}).status_code == 200
    emitted.update(
        topic="decision",
        nature="decision",
        title="Decisão",
        content="Escolher B",
        target_id=decision,
        decision_id=None,
    )
    current, stale = suggest(), suggest()
    assert client.post(current, json={"action": "accept"}).status_code == 200
    assert client.post(stale, json={"action": "accept"}).status_code == 409
    records = {item["topic"]: item for item in client.get(base + "/knowledge").json()}
    assert records["decision"]["version"] == 2
    assert records["decision"]["content"] == "Escolher B"
    assert records["risk"]["needs_review"]
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(KnowledgeVersion)
                .where(KnowledgeVersion.knowledge_id == UUID(decision))
            )
            == 2
        )
    emitted.update(target_id=str(uuid4()))
    events(send(client, path, "Alvo forjado"))
    assert len(client.get(path).json()["proposals"]) == 4


def test_openai_flags_and_atomic_budget_reservation(client, register, monkeypatch):
    register(client)
    root = business(client)
    base = root + "/founder"
    one, two = (conversation(client, base, f"Conversa {item}") for item in range(2))
    assert send(client, one, "Sem provedor").json()["detail"] == "intelligence_disabled"
    for key, value in {
        "founder_text_provider": "openai",
        "openai_api_key": SecretStr("offline-placeholder"),
        "founder_allow_external_text": False,
        "founder_price_model": settings.founder_text_model,
        "founder_price_date": date(2026, 12, 12),
        "founder_input_price_microusd_per_million": 100000,
        "founder_output_price_microusd_per_million": 100000,
        "founder_account_daily_budget_microusd": 800,
        "founder_business_daily_budget_microusd": 2000,
        "founder_global_daily_budget_microusd": 1000000,
    }.items():
        monkeypatch.setattr(settings, key, value)
    assert send(client, one, "Sem autorização").json()["detail"] == "intelligence_disabled"
    owner = UUID(client.get("/api/v1/auth/me").json()["id"])
    business_id = UUID(root.split("/")[-1])
    monkeypatch.setattr(settings, "founder_allow_external_text", True)

    def reserve_only(path):
        with SessionLocal() as db:
            row = owned_business(db, owner, business_id, write=True)
            user = db.get(User, owner)
            conv = db.get(Conversation, UUID(path.split("/")[-1]))
            try:
                return admit(db, row, conv, user, TurnInput(request_id=uuid4(), content="Teste"))
            except HTTPException as failure:
                return failure.detail

    with ThreadPoolExecutor() as executor:
        results = list(executor.map(reserve_only, (one, two)))
    assert "budget_exceeded" in results
    admitted = next(result for result in results if result != "budget_exceeded")
    finalize(admitted, "failed", "provider_failed", "")
    ledger = client.get(base + "/usage").json()
    assert ledger["account_microusd"] == ledger["runs"][0]["reserved_microusd"]
    assert ledger["runs"][0]["estimated_microusd"] is None
