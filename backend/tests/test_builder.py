import json
from decimal import Decimal as D
from uuid import UUID, uuid4

import pytest
from conftest import HEADERS
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_founder import business, conversation, events, send

from eifounder.builder.finance import FinancialScenario, decimal_json, project
from eifounder.config import settings
from eifounder.founder.engine import Completion, Delta, TestProvider
from eifounder.main import app

LINE = str(UUID(int=7))


def sample():
    return {
        "title": "Vendas locais",
        "kind": "base",
        "horizon": 3,
        "initial_cash": "200.00",
        "complete": True,
        "revenues": [
            {
                "id": LINE,
                "name": "Venda",
                "price": "100.00",
                "quantity": "10",
                "growth": "10",
                "deductions": "10",
            }
        ],
        "initial": [
            {"name": "Equipamento", "kind": "investment", "amount": "750.00"},
            {"name": "Reserva", "kind": "reserve", "amount": "100.00"},
        ],
        "costs": [
            {"name": "Materiais", "kind": "unit", "amount": "20", "revenue_id": LINE},
            {"name": "Aluguel", "kind": "fixed", "amount": "300"},
            {
                "name": "Reparo",
                "kind": "extraordinary",
                "amount": "50",
                "period": "once",
                "start": 2,
            },
        ],
    }


def test_independent_cash_forecast_break_even_and_payback():
    result = project(FinancialScenario.model_validate(sample()))
    assert result["outlay"] == D("750.00")
    assert result["reserve"] == D("100.00")
    assert result["required_capital"] == D("850.00")
    assert result["additional_capital"] == D("650.00")
    assert result["payback_month"] == 2
    a, b, c = result["months"]
    assert (a["gross"], a["net"], a["variable"], a["contribution"]) == (
        D("1000"),
        D("900"),
        D("200"),
        D("700"),
    )
    assert a["operating"] == D("400") and a["margin_pct"] == D("44.44")
    assert a["break_even_revenue"] == D("428.58")
    assert a["break_even_units"] == D("5")
    assert (a["cumulative"], b["cumulative"], c["cumulative"]) == (D("-350"), D("70"), D("617"))
    assert b["flow"] == D("420") and b["balance"] == D("270")
    assert c["gross"] == D("1210") and c["net"] == D("1089")


def test_decimal_rounding_multiple_revenues_and_extreme_limits():
    payload = sample()
    payload["revenues"][0].update(price="19.99", quantity="3", growth="0", deductions="3.3333")
    payload["revenues"].append(
        {
            "id": str(uuid4()),
            "name": "Serviço",
            "kind": "service",
            "price": "10.05",
            "quantity": "1",
            "growth": "0",
            "deductions": "50",
            "period": "once",
        }
    )
    payload["costs"] = [
        {"name": "Taxa", "kind": "percentage", "amount": None, "rate": "1.5", "revenue_id": LINE},
        {"name": "Base", "kind": "fixed", "amount": "10"},
    ]
    a, b, _ = project(FinancialScenario.model_validate(payload))["months"]
    assert (a["gross"], a["net"], a["variable"], a["operating"]) == (
        D("70.02"),
        D("62.99"),
        D("0.90"),
        D("52.09"),
    )
    assert a["break_even_units"] is None and a["break_even_revenue"] is not None
    assert b["gross"] == D("59.97")

    extreme = sample()
    extreme["horizon"] = 36
    extreme["revenues"][0].update(
        price="1000000000", quantity="10000000", growth="100", deductions="0"
    )
    result = project(FinancialScenario.model_validate(extreme))
    assert result["months"][-1]["gross"] == D("343597383680000000000000000")
    assert decimal_json(result["months"][-1]["gross"]) == "343597383680000000000000000.00"


@pytest.mark.parametrize(
    ("quantity", "price", "complete", "gross", "state"),
    [
        ("0", "100", True, D("0"), "outside_horizon"),
        ("10", "5", True, D("50"), "outside_horizon"),
        ("10", None, True, None, "unknown"),
        (None, "100", False, None, "unknown"),
    ],
)
def test_zero_negative_and_unknown_do_not_produce_false_ratios(
    quantity, price, complete, gross, state
):
    payload = sample()
    payload["complete"] = complete
    payload["revenues"][0].update(quantity=quantity, price=price)
    result = project(FinancialScenario.model_validate(payload))
    current = result["months"][0]
    assert current["gross"] == gross
    assert result["payback_state"] == state
    assert current["break_even_revenue"] is None and current["break_even_units"] is None
    if gross is None or gross == 0:
        assert current["margin_pct"] is None
    elif price == "5":
        assert current["operating"] == D("-455")


def test_cadence_active_clients_and_transaction_costs():
    payload = sample()
    payload["horizon"] = 4
    payload["revenues"][0].update(
        kind="subscription",
        quantity="100",
        price="12",
        churn="10",
        growth="0",
        deductions="0",
        period="quarterly",
    )
    payload["costs"] = [
        {"name": "Clientes", "kind": "client", "amount": "2", "revenue_id": LINE},
        {
            "name": "Pacotes",
            "kind": "transaction",
            "amount": "3",
            "revenue_id": LINE,
            "units_per_transaction": "5",
        },
    ]
    a, b, c, d = project(FinancialScenario.model_validate(payload))["months"]
    assert a["gross"] == D("1200") and a["variable"] == D("260")
    assert b["gross"] == D("0") and b["variable"] == D("180")
    assert c["gross"] == D("0") and c["variable"] == D("162")
    assert d["gross"] == D("874.80") and d["variable"] == D("189.54")


def test_money_and_schedule_reject_ambiguous_or_mixed_values():
    for price in (0.12, "-1.00", "1e2", "1.001", "NaN", "1000000001", "1,20", True):
        payload = sample()
        payload["revenues"][0]["price"] = price
        with pytest.raises(ValidationError):
            FinancialScenario.model_validate(payload)
    payload = sample()
    payload["horizon"] = 37
    with pytest.raises(ValidationError):
        FinancialScenario.model_validate(payload)
    payload = sample()
    payload["revenues"][0]["currency"] = "EUR"
    with pytest.raises(ValidationError):
        FinancialScenario.model_validate(payload)


def test_versioned_scenarios_independent_reproduction_currency_and_pricing(client, register):
    register(client)
    root = business(client)
    base = root + "/builder"
    assert client.patch(base + "/finance/currency", json={"currency": "USD"}).status_code == 200
    priced = client.patch(
        base + "/sections/sales.pricing",
        json={
            "version": 0,
            "state": "confirmed",
            "body": "Preço informado de USD 100 por venda",
        },
    ).json()
    primary = sample()
    primary["revenues"][0]["price_source_id"] = priced["id"]
    response = client.post(base + "/finance/scenarios", json=primary)
    assert response.status_code == 201, response.text
    saved = response.json()
    assert saved["currency"] == "USD" and saved["projection"]["months"][2]["cumulative"] == "617.00"
    other_payload = sample() | {"title": "Pessimista", "kind": "pessimistic"}
    other_payload["revenues"][0]["price"] = "5"
    other = client.post(base + "/finance/scenarios", json=other_payload).json()
    assert other["projection"]["payback_state"] == "outside_horizon"
    assert client.patch(base + "/finance/currency", json={"currency": "BRL"}).status_code == 409

    doc = base + "/documents/financial"
    assert not client.post(doc + "/compose", json={"version": 0}).json()["stale"]
    price_update = client.patch(
        base + "/sections/sales.pricing",
        json={
            "version": 1,
            "state": "confirmed",
            "body": "Preço publicado pelo usuário USD 110",
        },
    )
    assert price_update.status_code == 200
    endpoint = base + "/finance/scenarios/" + saved["id"]
    assert client.get(endpoint).json()["price_source_review"]
    assert client.get(doc).json()["stale"]
    primary["revenues"][0]["price"] = "110"
    assert client.patch(endpoint, json=primary | {"version": 1}).json()["version"] == 2
    assert client.patch(endpoint, json=primary | {"version": 1}).status_code == 409
    historical = client.get(endpoint, params={"version": 1}).json()
    assert historical["assumptions"]["revenues"][0]["price"] == "100.00"
    assert historical["projection"] == saved["projection"]
    assert client.get(base + "/finance/scenarios/" + other["id"]).json()["version"] == 1


def create_record(client, base, kind, payload):
    result = client.post(base + "/records/" + kind, json=payload)
    assert result.status_code == 201, result.text
    return result.json()


def test_entities_reference_project_records_and_cycles_are_rejected(client, register):
    register(client)
    root = business(client)
    plan = root + "/builder"
    research = root + "/research"
    hypothesis = client.post(
        research + "/hypotheses", json={"claim": "Espera afeta demanda", "category": "demand"}
    )
    assert hypothesis.status_code == 201
    hypothesis_id = hypothesis.json()["id"]
    segment = create_record(client, plan, "segments", {"name": "Comerciantes"})
    persona = create_record(
        client,
        plan,
        "personas",
        {
            "name": "Perfil em teste",
            "segment_id": segment["id"],
            "hypothesis_id": hypothesis_id,
            "willingness": "Desconhecida",
            "needs": "Entregas mais rápidas",
        },
    )
    unsupported = client.post(
        plan + "/records/personas",
        json={
            "name": "Sem evidência",
            "segment_id": segment["id"],
            "state": "supported",
        },
    )
    assert unsupported.json()["detail"] == "builder_requires_evidence"
    item = create_record(
        client,
        plan,
        "items",
        {
            "title": "Agenda de horários",
            "kind": "functional",
            "mvp": "included",
            "acceptance": "Usuário confirma horário disponível",
            "hypothesis_id": hypothesis_id,
            "segment_id": segment["id"],
        },
    )
    a = create_record(client, plan, "tasks", {"title": "Entrevistas", "phase": "prelaunch"})
    b = create_record(
        client,
        plan,
        "tasks",
        {
            "title": "Piloto",
            "position": 20,
            "item_id": item["id"],
            "dependencies": [a["id"]],
        },
    )
    invalid = client.patch(
        plan + "/records/tasks/" + a["id"],
        json={
            "title": "Entrevistas",
            "version": 1,
            "dependencies": [b["id"]],
        },
    )
    assert invalid.json()["detail"] == "builder_dependency_cycle"
    assert (
        client.patch(
            plan + "/records/tasks/" + a["id"],
            json={
                "title": "Entrevistas",
                "version": 1,
                "dependencies": [str(uuid4())],
            },
        ).status_code
        == 404
    )
    record = client.get(plan).json()["records"]
    assert record["personas"][0]["id"] == persona["id"]
    assert record["tasks"][0]["dependencies"] == []
    assert record["tasks"][1]["dependencies"] == [a["id"]]
    metric = create_record(
        client,
        plan,
        "metrics",
        {
            "name": "conversion",
            "value": "12.3401",
            "unit": "%",
            "state": "target",
            "period": "Janela do piloto",
            "basis": "Meta informada pelo usuário",
        },
    )
    assert D(metric["value"]) == D("12.3401")
    reference = client.patch(
        plan + "/sections/model.value",
        json={
            "version": 0,
            "state": "confirmed",
            "body": "Entrega no bairro",
            "segment_id": segment["id"],
        },
    )
    assert reference.json()["reference_versions"] == {"segment_id": 1}
    assert (
        client.patch(
            plan + "/records/segments/" + segment["id"],
            json={
                "name": "Comerciantes locais",
                "version": 1,
            },
        ).status_code
        == 200
    )
    assert client.get(plan).json()["sections"][0]["source_review"]


def test_document_revisions_retain_edit_and_flag_changed_source(client, register):
    register(client)
    base = business(client) + "/builder"
    endpoint = base + "/documents/executive"
    doc = client.post(endpoint + "/compose", json={"version": 0, "locale": "en"}).json()
    assert doc["missing"] == ["planning"]
    first = client.patch(
        base + "/sections/model.problem",
        json={
            "state": "confirmed",
            "body": "Esperas prolongadas na fila.",
            "version": 0,
        },
    )
    assert first.status_code == 200
    assert client.get(endpoint).json()["stale"]
    updated = client.post(endpoint + "/compose", json={"version": 1, "locale": "en"}).json()
    assert "Esperas prolongadas" in updated["body"]
    assert updated["references"][0]["version"] == 1
    assert not updated["stale"]
    edited = client.patch(endpoint, json={"version": 2, "body": "Texto interno revisado"}).json()
    assert edited["body"] == "Texto interno revisado"
    assert client.get(endpoint, params={"version": 2}).json()["body"] == updated["body"]
    assert client.patch(endpoint, json={"version": 2, "body": "Concorrente"}).status_code == 409


def test_planning_keeps_the_cited_knowledge_revision(client, register):
    register(client)
    root = business(client)
    risks = root + "/research/risks"
    plan = root + "/builder"
    original = {"claim": "Dependência de um único fornecedor.", "category": "operational"}
    risk = client.post(risks, json=original)
    assert risk.status_code == 201
    source = risk.json()
    section = plan + "/sections/model.resources"
    linked = {"body": "", "knowledge_id": source["knowledge_id"], "state": "confirmed"}
    assert client.patch(section, json=linked | {"version": 0}).status_code == 200
    changed = original | {"claim": "Dois fornecedores, com entrega irregular.", "version": 1}
    assert client.patch(risks + "/" + source["id"], json=changed).status_code == 200

    record = client.get(plan).json()["sections"][0]
    assert record["source_review"] is True
    assert (record["knowledge_version"], record["source_text"]) == (1, original["claim"])
    refreshed = client.patch(section, json=linked | {"version": 1}).json()
    assert (refreshed["knowledge_version"], refreshed["source_text"]) == (2, changed["claim"])
    assert refreshed["source_review"] is False
    history = client.get(section + "/history").json()
    assert [item["source_text"] for item in history] == [changed["claim"], original["claim"]]


def test_isolation_archiving_and_engine_context(client, register, monkeypatch):
    register(client)
    root = business(client)
    plan = root + "/builder"
    other = business(client, "Outro negócio") + "/builder"
    segment = create_record(client, plan, "segments", {"name": "Segmento privado"})
    assert (
        client.post(
            other + "/records/personas",
            json={
                "name": "Tentativa",
                "segment_id": segment["id"],
            },
        ).status_code
        == 404
    )
    assert client.post(plan + "/finance/scenarios", json=sample()).status_code == 201
    assert (
        client.patch(
            plan + "/sections/model.problem",
            json={
                "state": "confirmed",
                "body": "Fila causa atraso.",
                "version": 0,
            },
        ).status_code
        == 200
    )
    with TestClient(app, base_url="https://testserver", headers=HEADERS) as outsider:
        assert outsider.get(plan).status_code == 401
        register(outsider)
        assert outsider.get(plan).status_code == 404
        assert outsider.get(plan + "/finance").status_code == 404
        assert (
            outsider.post(plan + "/documents/financial/compose", json={"version": 0}).status_code
            == 404
        )
    monkeypatch.setattr(settings, "founder_text_provider", "test")
    monkeypatch.setattr(settings, "founder_allow_test_provider", True)
    observed = []

    async def provider(_self, request):
        observed.append(json.loads(request["input"][0]["content"]))
        yield Delta("Entendido.")
        yield Completion(None, [])

    monkeypatch.setattr(TestProvider, "events", provider)
    chat = conversation(client, root + "/founder")
    events(send(client, chat, "Qual premissa devo revisar?"))
    assert any(item.get("capital") == "850.00" for item in observed[0]["planning"])
    assert any(item.get("content") == "Fila causa atraso." for item in observed[0]["planning"])
    another_chat = conversation(client, other.removesuffix("/builder") + "/founder")
    events(send(client, another_chat, "E agora?"))
    assert observed[1]["planning"] == []
    assert client.post(root + "/archive", json={}).status_code == 200
    assert client.get(plan + "/finance").status_code == 200
    assert client.post(plan + "/finance/scenarios", json=sample()).status_code == 409
    assert client.post(plan + "/records/tasks", json={"title": "Arquivado"}).status_code == 409
