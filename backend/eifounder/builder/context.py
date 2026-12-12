from sqlalchemy import select

from .finance import UnsupportedFinancialEngine, decimal_json, reproduce
from .models import Metric, Persona, ProductItem, Scenario, ScenarioRevision, Segment, Task
from .routes import current_sections, limited, price_sources_changed


def planning_context(db, business_id):
    selected = []
    for row in current_sections(db, business_id):
        if row["state"] == "confirmed" and not row["source_review"] and not row["simulated"]:
            text = row["body"] or row["source_text"]
            if text:
                selected.append(
                    {"type": row["key"], "version": row["version"], "content": text[:240]}
                )
    for model, label, attribute in (
        (Segment, "segment", "name"),
        (Persona, "persona", "name"),
        (ProductItem, "product_item", "title"),
        (Task, "task", "title"),
        (Metric, "commercial_metric", "name"),
    ):
        for row in limited(db, model, business_id, 3):
            data = {"type": label, "name": getattr(row, attribute), "state": row.state}
            if model is ProductItem:
                data |= {"mvp": row.mvp, "criterion": row.acceptance[:160]}
            if model is Metric:
                data |= {
                    "value": decimal_json(row.value),
                    "unit": row.unit,
                    "basis": row.basis[:160],
                }
            if model is Task:
                data |= {"phase": row.phase, "completion": row.completion[:160]}
            selected.append(data)
    scenario = db.scalar(
        select(Scenario)
        .where(Scenario.business_id == business_id)
        .order_by((Scenario.kind == "base").desc(), Scenario.created_at)
        .limit(1)
    )
    if scenario:
        revision = db.get(ScenarioRevision, (scenario.id, scenario.version))
        try:
            plan, frame = reproduce(revision.engine, revision.assumptions)
        except UnsupportedFinancialEngine:
            return [{"type": "scenario_unavailable", "engine": revision.engine}, *selected[:39]]
        selected.insert(
            0,
            {
                "type": "calculated_scenario",
                "label": scenario.title,
                "horizon": plan.horizon,
                "currency": revision.currency,
                "premises_require_review": price_sources_changed(db, plan),
                "capital": decimal_json(frame["required_capital"]),
                "payback_month": frame["payback_month"],
                "payback_state": frame["payback_state"],
                "revenues": [
                    {
                        "price": str(item.price) if item.price is not None else None,
                        "kind": item.kind,
                    }
                    for item in plan.revenues[:3]
                ],
            },
        )
    return selected[:40]
