"""Seed one explicitly fictional workspace for a dedicated existing account."""

import argparse
from dataclasses import asdict
from uuid import uuid4

from sqlalchemy import select

from ..builder.contracts import MetricInput, ProductInput, SegmentInput, TaskInput
from ..builder.documents import KINDS, compose
from ..builder.finance import ENGINE, FinancialScenario
from ..builder.models import (
    Document,
    DocumentRevision,
    Metric,
    ProductItem,
    Scenario,
    ScenarioRevision,
    Section,
    SectionRevision,
    Segment,
    Task,
)
from ..config import settings
from ..db import SessionLocal
from ..founder.models import Topic
from ..models import Business, User
from ..research.access import write_knowledge
from ..research.contracts import (
    CompetitorInput,
    EvidenceInput,
    ExperimentInput,
    RiskInput,
    SourceInput,
)
from ..research.models import (
    Competitor,
    Evidence,
    EvidenceSource,
    Experiment,
    Hypothesis,
    HypothesisEvidence,
    Investigation,
    Risk,
    Source,
)
from ..security import now

DEMO_NAME = "Oficina de Bairro — demonstração fictícia"
DEMO_LIMITATION = "Exemplo fictício para demonstrar a proveniência. Sem pesquisa ou teste de campo."


def seed(db, owner):
    existing = db.scalars(select(Business).where(Business.owner_id == owner.id)).all()
    if len(existing) == 1 and existing[0].demo_only:
        return existing[0]
    if existing:
        raise ValueError("Use a dedicated account without existing businesses")
    business = Business(
        owner_id=owner.id,
        name=DEMO_NAME,
        demo_only=True,
        journey="idea",
        objective="Planejar a validação de retiradas agendadas em uma oficina local.",
        description="Todos os dados são fictícios. Sem clientes ou vendas reais.",
    )
    db.add(business)
    db.flush()
    bid = business.id
    hypothesis_text = "Clientes do bairro aceitariam reservar um horário para retirar reparos."
    knowledge = write_knowledge(db, bid, Topic.HYPOTHESIS, "unvalidated", hypothesis_text, None)
    decision = write_knowledge(
        db,
        bid,
        Topic.DECISION,
        "decision",
        "Priorizar agendamento manual no piloto planejado.",
        None,
    )
    risk_knowledge = write_knowledge(
        db, bid, Topic.RISK, "declared", "Capacidade limitada no horário de pico.", None
    )
    study = Investigation(
        business_id=bid,
        owner_id=owner.id,
        request_id=uuid4(),
        mode="manual",
        status="completed",
        question="Que opções poderiam reduzir a espera para retirar um reparo?",
        region="Bairro fictício",
        segment="Serviços locais de reparo",
        audience="Moradores sem horários flexíveis",
        objective="Explorar o problema",
        restrictions=DEMO_LIMITATION,
        summary="Roteiro de pesquisa futura sobre horários de retirada.",
        limitations=DEMO_LIMITATION,
        finished_at=now(),
    )
    db.add(study)
    db.flush()
    source = Source(
        business_id=bid,
        investigation_id=study.id,
        method="manual",
        **SourceInput(
            url="https://example.com/",
            title="Caderno de demonstração fictício",
            source_type="unknown",
            limitations=DEMO_LIMITATION,
        ).model_dump(),
    )
    db.add(source)
    db.flush()
    payload = EvidenceInput(
        claim="Uma janela de retirada é uma hipótese a testar com moradores.",
        category="need",
        nature="unvalidated",
        stance="context",
        limitations=DEMO_LIMITATION,
        source_ids=[source.id],
    )
    evidence = Evidence(
        business_id=bid,
        investigation_id=study.id,
        review="accepted",
        review_notes=DEMO_LIMITATION,
        reviewed_at=now(),
        **payload.model_dump(exclude={"source_ids"}),
    )
    hypothesis = Hypothesis(
        business_id=bid,
        knowledge_id=knowledge.id,
        category="demand",
        version=1,
        state="testing",
        criteria="Três de cinco moradores aceitariam escolher uma janela de retirada.",
        observed="",
    )
    db.add_all([evidence, hypothesis])
    db.flush()
    db.add_all(
        [
            EvidenceSource(evidence_id=evidence.id, source_id=source.id),
            HypothesisEvidence(hypothesis_id=hypothesis.id, evidence_id=evidence.id),
        ]
    )

    def record(model, payload, **extra):
        row = model(
            business_id=bid,
            version=1,
            **payload.model_dump(exclude={"version", "dependencies"}),
            **extra,
        )
        db.add(row)
        db.flush()
        return row

    risk = Risk(
        business_id=bid,
        knowledge_id=risk_knowledge.id,
        version=1,
        **RiskInput(
            claim=risk_knowledge.content,
            category="operational",
            impact="medium",
            mitigation="Começar com duas janelas por dia.",
            hypothesis_id=hypothesis.id,
            decision_id=decision.id,
        ).model_dump(exclude={"claim", "knowledge_id", "evidence_ids", "version"}),
    )
    competitor = Competitor(
        business_id=bid,
        identity="ficticio:reparo-avenida",
        **CompetitorInput(
            name="Reparo da Avenida (fictício)",
            kind="indirect",
            limitations=DEMO_LIMITATION,
            offer="Retirada sem agendamento",
        ).model_dump(exclude={"source_ids", "version"}),
    )
    db.add_all([risk, competitor])
    db.flush()
    experiment = record(
        Experiment,
        ExperimentInput(
            hypothesis_id=hypothesis.id,
            kind="interviews",
            state="planned",
            objective="Entrevistar cinco moradores",
            methodology="Entrevistas sem perguntas indutivas.",
            success=hypothesis.criteria,
        ),
        hypothesis_claim=knowledge.content,
        hypothesis_criteria=hypothesis.criteria,
    )
    segment = record(
        Segment,
        SegmentInput(
            name="Moradores com agenda restrita",
            profile="Retiram reparos no intervalo do trabalho.",
            state="hypothetical",
            hypothesis_id=hypothesis.id,
            experiment_id=experiment.id,
        ),
    )
    product = record(
        ProductItem,
        ProductInput(
            title="Escolher uma janela de retirada",
            kind="feature",
            mvp="included",
            acceptance="Só horários livres aparecem.",
            state="suggested",
            segment_id=segment.id,
            hypothesis_id=hypothesis.id,
            risk_id=risk.id,
        ),
    )
    record(
        Task,
        TaskInput(
            title="Revisar plano do piloto",
            phase="prelaunch",
            position=10,
            completion="Confirmar o roteiro e os critérios antes de convidar participantes.",
            item_id=product.id,
        ),
    )
    record(
        Metric,
        MetricInput(
            name="conversion",
            value="60",
            unit="%",
            state="target",
            period="Piloto planejado",
            basis="Meta fictícia para validar interesse em reservar um horário.",
        ),
    )

    sections = {
        "model.problem": "Esperas imprevisíveis para retirar reparos, no caso fictício.",
        "model.solution": "Agendar retirada em janelas de horário.",
        "model.value": "Previsibilidade para moradores e para a oficina.",
        "model.revenue": "Preço unitário hipotético de R$ 80 por reparo.",
        "brand.trade_name": "Oficina de Bairro (nome fictício sem verificação)",
        "brand.positioning": "Serviço local com horários combinados.",
        "product.vision": "Reduzir incerteza de horário na retirada.",
        "product.scope": "Reserva manual de horários e revisão do piloto.",
        "mvp.objective": "Medir interesse em janelas de retirada.",
        "mvp.success": "Obter três manifestações de interesse em cinco entrevistas planejadas.",
        "sales.offer": "Reparos locais com retirada agendada.",
        "launch.prelaunch": "Preparar entrevistas e explicar o piloto em linguagem direta.",
    }
    for key, text in sections.items():
        section = Section(business_id=bid, key=key, version=1)
        db.add(section)
        db.flush()
        db.add(
            SectionRevision(
                section_id=section.id,
                version=1,
                body=text,
                state="hypothesis",
                related_versions={},
                segment_id=segment.id if key == "model.value" else None,
            )
        )

    plan = FinancialScenario.model_validate(
        {
            "title": "Cenário base fictício",
            "kind": "base",
            "horizon": 6,
            "complete": True,
            "initial_cash": "500",
            "revenues": [
                {
                    "id": str(uuid4()),
                    "name": "Reparos planejados",
                    "price": "80",
                    "quantity": "20",
                    "growth": "0",
                    "deductions": "0",
                }
            ],
            "initial": [{"name": "Bancada", "kind": "investment", "amount": "1200"}],
            "costs": [{"name": "Espaço", "kind": "fixed", "amount": "650"}],
        }
    )
    scenario = Scenario(business_id=bid, kind=plan.kind, title=plan.title, version=1)
    db.add(scenario)
    db.flush()
    db.add(
        ScenarioRevision(
            scenario_id=scenario.id,
            version=1,
            engine=ENGINE,
            currency="BRL",
            assumptions=plan.model_dump(mode="json"),
        )
    )
    db.flush()
    for kind in KINDS:
        document = Document(business_id=bid, kind=kind, version=1)
        db.add(document)
        db.flush()
        view = compose(db, business, kind, "pt-BR")
        db.add(
            DocumentRevision(
                document_id=document.id,
                version=1,
                content=view.content,
                missing=view.missing,
                locale="pt-BR",
                origin="composed",
                fingerprint=view.fingerprint,
                references=[asdict(ref) for ref in view.references],
            )
        )
    return business


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-email", required=True)
    args = parser.parse_args()
    if settings.release_environment == "production":
        parser.error("Demo seed is unavailable in production")
    with SessionLocal.begin() as db:
        owner = db.scalar(
            select(User).where(User.email == args.owner_email.casefold()).with_for_update()
        )
        if owner is None:
            parser.error("Create a dedicated account first")
        try:
            demo = seed(db, owner)
        except ValueError:
            parser.error("Use a dedicated account without an existing business")
        print(demo.id)


if __name__ == "__main__":
    main()
