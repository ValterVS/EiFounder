"""Monthly planning, cash forecasts and deterministic unit economics."""

import re
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, localcontext
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from ..contracts import Input

ENGINE = "monthly-decimal-v1"
ZERO = Decimal("0")
HUNDRED = Decimal("100")
CENT = Decimal("0.01")
UNIT_PRECISION = Decimal("0.000001")
Currency = Literal["BRL", "USD", "EUR", "GBP"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Month = Annotated[int, Field(strict=True, ge=1, le=36)]
Period = Literal["monthly", "quarterly", "annual", "once"]


def decimal_string(value):
    if isinstance(value, Decimal):
        return value
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?", value):
        raise ValueError("Use a decimal string with a dot and without a grouping separator")
    return Decimal(value)


Money = Annotated[Decimal, BeforeValidator(decimal_string), Field(ge=0, le=10**9, decimal_places=2)]
Quantity = Annotated[
    Decimal, BeforeValidator(decimal_string), Field(ge=0, le=10**7, decimal_places=6)
]
Percent = Annotated[Decimal, BeforeValidator(decimal_string), Field(ge=0, le=100, decimal_places=4)]
Growth = Annotated[
    Decimal, BeforeValidator(decimal_string), Field(ge=-100, le=100, decimal_places=4)
]
MetricValue = Annotated[
    Decimal, BeforeValidator(decimal_string), Field(ge=0, le=10**12 - 1, decimal_places=6)
]


class Schedule(Input):
    period: Period = "monthly"
    start: Month = 1
    end: Month | None = None

    @model_validator(mode="after")
    def valid_order(self):
        if self.end is not None and self.end < self.start:
            raise ValueError("End precedes start")
        return self


class Revenue(Schedule):
    id: UUID
    name: Title
    kind: Literal["product", "service", "subscription", "usage"] = "product"
    price: Money | None
    quantity: Quantity | None
    growth: Growth | None
    churn: Percent | None = None
    deductions: Percent | None
    price_source_id: UUID | None = None
    price_source_version: Annotated[int, Field(strict=True, ge=1)] | None = None

    @model_validator(mode="after")
    def valid_churn(self):
        if self.kind != "subscription" and self.churn is not None:
            raise ValueError("Churn is limited to subscriptions")
        return self


class Initial(Input):
    name: Title
    kind: Literal["investment", "initial_expense", "reserve"]
    category: Literal[
        "development",
        "equipment",
        "inventory",
        "infrastructure",
        "marketing",
        "administrative",
        "working_capital",
        "other",
    ] = "other"
    amount: Money | None


class Cost(Schedule):
    name: Title
    kind: Literal["fixed", "unit", "percentage", "client", "transaction", "extraordinary"]
    category: Literal[
        "staff",
        "hosting",
        "rent",
        "licenses",
        "marketing",
        "services",
        "administrative",
        "unit_cost",
        "fees",
        "commission",
        "infrastructure",
        "tax",
        "other",
    ] = "other"
    amount: Money | None
    rate: Percent | None = None
    units_per_transaction: Quantity | None = None
    revenue_id: UUID | None = None

    @model_validator(mode="after")
    def valid_basis(self):
        if self.kind == "percentage" and self.amount is not None:
            raise ValueError("Use the percentage rate")
        if self.kind != "percentage" and self.rate is not None:
            raise ValueError("Use a monetary charge")
        if (self.kind in {"unit", "client", "transaction"}) != (self.revenue_id is not None):
            if self.kind != "percentage":
                raise ValueError("Unit, client and transaction costs need a selected revenue line")
        if self.units_per_transaction is not None and (
            self.kind != "transaction" or self.units_per_transaction == ZERO
        ):
            raise ValueError("Use a positive number of units per transaction")
        if self.kind == "extraordinary" and self.period != "once":
            raise ValueError("Use once for a one-time expense")
        return self


class FinancialScenario(Input):
    title: Title
    kind: Literal["base", "pessimistic", "optimistic", "custom"]
    horizon: Month
    initial_cash: Money | None = None
    complete: bool = Field(default=False, strict=True)
    revenues: list[Revenue] = Field(default_factory=list, max_length=16)
    initial: list[Initial] = Field(default_factory=list, max_length=16)
    costs: list[Cost] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def scope(self):
        lines = {item.id: item for item in self.revenues}
        if len(lines) != len(self.revenues):
            raise ValueError("Revenue line identifiers must be unique")
        if len(self.revenues) + len(self.initial) + len(self.costs) > 32:
            raise ValueError("Scenario line limit exceeded")
        for item in [*self.revenues, *self.costs]:
            if item.start > self.horizon or (item.end and item.end > self.horizon):
                raise ValueError("Month outside horizon")
        for cost in self.costs:
            if cost.revenue_id and cost.revenue_id not in lines:
                raise ValueError("Unknown revenue line")
            if cost.kind == "client" and lines[cost.revenue_id].kind != "subscription":
                raise ValueError("Per-client charges require an active-customer revenue line")
        return self


class ScenarioInput(FinancialScenario):
    version: Annotated[int, Field(strict=True, ge=1)] | None = None


class CurrencyInput(Input):
    currency: Currency


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def subtotal(values: list[Decimal | None], empty_is_zero: bool) -> Decimal | None:
    if not values:
        return cents(ZERO) if empty_is_zero else None
    if any(x is None for x in values):
        return None
    return sum(values, ZERO)


def difference(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    return None if a is None or b is None else a - b


def product(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    if a == ZERO or b == ZERO:
        return cents(ZERO)
    return None if a is None or b is None else cents(a * b)


def billed(line: Schedule, month: int) -> bool:
    if month < line.start or (line.end is not None and month > line.end):
        return False
    if line.period == "once":
        return month == line.start
    length = {"monthly": 1, "quarterly": 3, "annual": 12}[line.period]
    return (month - line.start) % length == 0


def active_units(line: Revenue, month: int) -> Decimal | None:
    elapsed = month - line.start
    if elapsed < 0 or (line.end is not None and month > line.end):
        return ZERO
    if line.quantity is None or not elapsed or line.quantity == ZERO:
        return line.quantity
    if line.growth is None or (line.kind == "subscription" and line.churn is None):
        return None
    churn = line.churn if line.churn is not None else ZERO
    multiplier = (1 + line.growth / HUNDRED) * (1 - churn / HUNDRED)
    return (line.quantity * multiplier**elapsed).quantize(UNIT_PRECISION, rounding=ROUND_HALF_UP)


def revenue_month(item: Revenue, month: int) -> tuple:
    active = active_units(item, month)
    units = active if billed(item, month) else ZERO
    gross = product(item.price, units)
    deductions = item.deductions / HUNDRED if item.deductions is not None else None
    return gross, difference(gross, product(gross, deductions)), units, active


def variable_month(cost: Cost, gross, revenues: dict) -> Decimal | None:
    line = revenues.get(cost.revenue_id)
    if cost.kind == "percentage":
        rate = cost.rate / HUNDRED if cost.rate is not None else None
        return product(line[0] if line else gross, rate)
    units = line[3] if cost.kind == "client" else line[2]
    if cost.kind == "transaction" and units != ZERO:
        units = (
            units / cost.units_per_transaction
            if units is not None and cost.units_per_transaction
            else None
        )
    return product(units, cost.amount)


def month_totals(plan: FinancialScenario, month: int) -> dict:
    revenues = {item.id: revenue_month(item, month) for item in plan.revenues}
    gross = subtotal([item[0] for item in revenues.values()], plan.complete)
    net = subtotal([item[1] for item in revenues.values()], plan.complete)
    fixed, variable, extraordinary = [], [], []
    for cost in plan.costs:
        if cost.kind == "fixed":
            fixed.append(cost.amount if billed(cost, month) else ZERO)
        elif cost.kind == "extraordinary":
            extraordinary.append(cost.amount if billed(cost, month) else ZERO)
        else:
            variable.append(variable_month(cost, gross, revenues) if billed(cost, month) else ZERO)
    fixed = subtotal(fixed, plan.complete)
    variable = subtotal(variable, plan.complete)
    extraordinary = subtotal(extraordinary, plan.complete)
    contribution = difference(net, variable)
    operating = difference(contribution, fixed)
    break_revenue, break_units = None, None
    if contribution is not None and contribution > ZERO and gross and fixed is not None:
        break_revenue = (fixed * gross / contribution).quantize(CENT, rounding=ROUND_CEILING)
        if len(revenues) == 1:
            units = next(iter(revenues.values()))[2]
            if units:
                break_units = (fixed * units / contribution).to_integral_value(
                    rounding=ROUND_CEILING
                )
    return {
        "month": month,
        "gross": gross,
        "net": net,
        "fixed": fixed,
        "variable": variable,
        "extraordinary": extraordinary,
        "contribution": contribution,
        "operating": operating,
        "margin_pct": cents(operating * HUNDRED / net) if operating is not None and net else None,
        "break_even_revenue": break_revenue,
        "break_even_units": break_units,
        "flow": difference(operating, extraordinary),
    }


def project(plan: FinancialScenario) -> dict:
    with localcontext() as context:
        context.prec = 48
        outlay = subtotal(
            [item.amount for item in plan.initial if item.kind != "reserve"], plan.complete
        )
        reserve = subtotal(
            [item.amount for item in plan.initial if item.kind == "reserve"], plan.complete
        )
        cumulative = -outlay if outlay is not None else None
        minimum = cumulative
        payback = None
        months = []
        for month in range(1, plan.horizon + 1):
            row = month_totals(plan, month)
            flow = row["flow"]
            cumulative = cumulative + flow if cumulative is not None and flow is not None else None
            if cumulative is None or minimum is None:
                minimum = None
            else:
                minimum = min(cumulative, minimum)
            row["cumulative"] = cumulative
            row["balance"] = (
                plan.initial_cash + cumulative
                if plan.initial_cash is not None and cumulative is not None
                else None
            )
            if outlay and cumulative is not None and cumulative >= ZERO and payback is None:
                payback = month
            months.append(row)
        required = (
            max(ZERO, reserve - minimum) if reserve is not None and minimum is not None else None
        )
        shortfall = (
            max(ZERO, required - plan.initial_cash)
            if required is not None and plan.initial_cash is not None
            else None
        )
        if payback is not None:
            payback_state = "returned"
        elif outlay == ZERO:
            payback_state = "not_applicable"
        elif cumulative is None:
            payback_state = "unknown"
        else:
            payback_state = "outside_horizon"
        return {
            "engine": ENGINE,
            "outlay": outlay,
            "reserve": reserve,
            "required_capital": required,
            "additional_capital": shortfall,
            "payback_month": payback,
            "payback_state": payback_state,
            "multiple_revenues": len(plan.revenues) > 1,
            "months": months,
        }


def decimal_json(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dict):
        return {key: decimal_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decimal_json(item) for item in value]
    return value


class UnsupportedFinancialEngine(ValueError):
    pass


FINANCIAL_ENGINES = {ENGINE: (FinancialScenario, project)}


def reproduce(engine: str, assumptions: dict) -> tuple[FinancialScenario, dict]:
    evaluator = FINANCIAL_ENGINES.get(engine)
    if evaluator is None:
        raise UnsupportedFinancialEngine(engine)
    contract, compute = evaluator
    plan = contract.model_validate(assumptions)
    return plan, decimal_json(compute(plan))
