"use client";

import { type FormEvent, useEffect, useState } from "react";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import { loadFounder } from "@/lib/founder";
import { errorCode } from "../preferences";
import { label } from "./copy";
import { DownloadButton } from "./downloads";
import { BuilderAlert, BuilderForm, collect, Controls, field, ref, select, type Field, type Values } from "./forms";

type Money = string | null;
type MonthRow = {
  month: number; gross: Money; net: Money; fixed: Money; variable: Money; extraordinary: Money;
  contribution: Money; operating: Money; margin_pct: Money; break_even_revenue: Money;
  break_even_units: Money; flow: Money; cumulative: Money; balance: Money;
};
type Projection = {
  engine: string; required_capital: Money; additional_capital: Money; outlay: Money; reserve: Money;
  payback_month: number | null; payback_state: "returned" | "not_applicable" | "outside_horizon" | "unknown";
  multiple_revenues: boolean; months: MonthRow[];
};
type Assumptions = {
  title: string; kind: string; horizon: number; initial_cash: Money; complete: boolean;
  revenues: Values[]; initial: Values[]; costs: Values[];
};
type Scenario = {
  id: string; version: number; current_version: number; currency: string; price_source_review: boolean;
  assumptions: Assumptions; projection: Projection | null; engine: string;
};
type PriceSource = { id: string; key: string; version: number };
type FinanceData = { currency: string; archived: boolean; scenarios: Scenario[]; price_sources: PriceSource[] };
type Line = { key: string; values: Values };
type Lines = Record<"revenues" | "initial" | "costs", Line[]>;
const kinds = ["revenues", "initial", "costs"] as const;
const newLabels = { revenues: "new_revenue", initial: "new_initial", costs: "new_cost" } as const;
const dateFields = (name: string, nullable = false): Field => ({
  name, kind: "number", min: 1, max: 36, nullable, required: !nullable,
});
const decimal = (name: string): Field => ({ name, kind: "decimal", limit: 19, nullable: true });
const cadence = (): Field[] => [
  select("period", ["monthly", "quarterly", "annual", "once"], "frequency"),
  dateFields("start"), dateFields("end", true),
];
const baseFields: Field[] = [
  field("title", 120, true), select("kind", ["base", "pessimistic", "optimistic", "custom"]),
  dateFields("horizon"), decimal("initial_cash"),
];

export function money(locale: Locale, currency: string, value: Money) {
  if (value === null) return label(locale, "unknown");
  const [whole, decimals = ""] = value.split(".");
  const unsigned = BigInt(whole);
  const signed = whole.startsWith("-") && unsigned === 0n ? -0 : unsigned;
  return new Intl.NumberFormat(locale, {
    style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2,
  }).formatToParts(signed).map((part) =>
    part.type === "fraction" ? decimals.padEnd(2, "0").slice(0, 2) : part.value,
  ).join("");
}

function lineFields(kind: keyof Lines, locale: Locale, lines: Lines, prices: PriceSource[]): Field[] {
  const t = (key: string) => label(locale, key);
  if (kind === "initial") return [
    field("name", 120, true), select("kind", ["investment", "initial_expense", "reserve"]),
    select("category", ["other", "development", "equipment", "inventory", "infrastructure",
      "marketing", "administrative", "working_capital"]), decimal("amount"),
  ];
  if (kind === "revenues") return [
    field("name", 120, true), {
      name: "kind", kind: "select", choices: [
        { value: "product", text: t("product_revenue") }, ...["service", "subscription", "usage"].map((value) => ({ value })),
      ],
    },
    decimal("price"),
    ref("price_source_id", prices.map((source) => ({ value: source.id,
      text: `${t(source.key.split(".")[1])} · ${t("version")} ${source.version}` }))),
    decimal("quantity"), decimal("growth"), decimal("churn"), decimal("deductions"), ...cadence(),
  ];
  return [
    field("name", 120, true), {
      name: "kind", kind: "select", choices: [
        { value: "fixed" }, { value: "unit", text: t("unit_basis") },
        ...["percentage", "client", "transaction", "extraordinary"].map((value) => ({ value })),
      ],
    }, select("category", ["other", "staff", "hosting", "rent", "licenses", "marketing", "services",
      "administrative", "unit_cost", "fees", "commission", "infrastructure", "tax"]),
    decimal("amount"), decimal("rate"),
    ref("revenue_id", lines.revenues.map((row, index) => ({
      value: row.key, text: String(row.values.name || `${t("revenue")} ${index + 1}`),
    }))), decimal("units_per_transaction"), ...cadence(),
  ];
}

export function FinanceWorkspace({ businessId, locale }: { businessId: string; locale: Locale }) {
  const t = (key: string) => label(locale, key);
  const path = `/businesses/${businessId}/builder/finance`;
  const [data, setData] = useState<FinanceData>();
  const [selected, setSelected] = useState<Scenario>();
  const [editing, setEditing] = useState<Scenario | "new">();
  const [failure, setFailure] = useState("");
  const [notice, setNotice] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    void loadFounder<FinanceData>(path, request.signal).then((payload) => {
      if (!request.signal.aborted) { setData(payload); setSelected(payload.scenarios[0]); }
    }).catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [path, retry]);

  async function save(payload: object, record?: Scenario) {
    setFailure(""); setNotice(false);
    try {
      const result = await mutate<Scenario>(
        `${path}/scenarios${record ? `/${record.id}` : ""}`, record ? "PATCH" : "POST",
        record ? { ...payload, version: record.version } : payload,
      );
      setData(await loadFounder<FinanceData>(path));
      setSelected(result); setEditing(undefined); setNotice(true);
      return true;
    } catch (error) {
      setFailure(errorCode(error));
      return false;
    }
  }

  async function updateCurrency(values: Values) {
    setFailure("");
    try {
      const currency = await mutate<{ currency: string }>(`${path}/currency`, "PATCH", values);
      setData((current) => current && { ...current, currency: currency.currency });
      return true;
    } catch (error) { setFailure(errorCode(error)); return false; }
  }

  async function oldVersion(plan: Scenario, version: number) {
    setFailure("");
    try {
      setSelected(await loadFounder<Scenario>(`${path}/scenarios/${plan.id}?version=${version}`));
    } catch (error) { setFailure(errorCode(error)); }
  }

  if (!data) return failure ? <>
    <BuilderAlert code={failure} locale={locale} />
    <button type="button" className="text-button" onClick={() => { setFailure(""); setRetry((value) => value + 1); }}>{t("retry")}</button>
  </> : <p className="field-hint" role="status">{t("loading")}</p>;

  return <div className="builder-stack">
    <p className="field-hint">{t("finance_note")}</p>
    {failure && <BuilderAlert code={failure} locale={locale} />}
    {notice && <p className="notice success" role="status">{t("saved")}</p>}
    {data.archived && <p className="notice">{t("archived")}</p>}
    {!data.archived && !data.scenarios.length ? <details className="builder-entry">
      <summary>{t("currency")} · {data.currency}</summary>
      <BuilderForm locale={locale} fields={[select("currency", ["BRL", "USD", "EUR", "GBP"])]}
        values={{ currency: data.currency }} submit={updateCurrency} />
    </details> : <p className="field-hint">{t("currency")} · {data.currency}</p>}
    {!data.archived && <button type="button" className="button button-primary button-small"
      onClick={() => { setFailure(""); setEditing("new"); }}>{t("new_scenario")}</button>}
    {editing && <ScenarioEditor key={editing === "new" ? "new" : editing.id} locale={locale}
      prices={data.price_sources} record={editing === "new" ? undefined : editing} close={() => setEditing(undefined)} save={save} />}
    {selected && <>
      <label className="field">{t("scenarios")}
        <select value={selected.id} onChange={(event) => {
          setSelected(data.scenarios.find((scenario) => scenario.id === event.target.value)); setEditing(undefined);
        }}>
          {data.scenarios.map((scenario) => <option key={scenario.id} value={scenario.id}>
            {scenario.assumptions.title} · {t(scenario.assumptions.kind)}
          </option>)}
        </select>
      </label>
      <div className="founder-buttons">
        <strong>{t("version")} {selected.version}</strong>
        {!data.archived && selected.version === selected.current_version && <button type="button"
          className="text-button" onClick={() => setEditing(selected)}>{t("edit")}</button>}
        {selected.version > 1 && <button type="button" className="text-button"
          onClick={() => void oldVersion(selected, selected.version - 1)}>{t("history")}</button>}
        {selected.version < selected.current_version && <button type="button" className="text-button"
          onClick={() => void oldVersion(selected, selected.current_version)}>{t("current")}</button>}
      </div>
      {selected.price_source_review && <p className="notice">{t("stale")}</p>}
      {selected.projection ? <>
        <DownloadButton key={`${selected.id}:${selected.version}`} locale={locale}
          path={`/businesses/${businessId}/release/scenarios/${selected.id}/csv`}
          data={{ version: selected.version }} filename="eifounder-finance.csv">
          {locale === "pt-BR" ? "Baixar CSV" : "Download CSV"}
        </DownloadButton>
        <ProjectionView scenario={selected} project={selected.projection} locale={locale} />
      </> : <p className="notice">{t("engine_unavailable")} · {selected.engine}</p>}
    </>}
    {data.scenarios.length > 1 && <Comparison scenarios={data.scenarios} locale={locale} />}
  </div>;
}

function ScenarioEditor({ record, locale, prices, save, close }: {
  record?: Scenario; locale: Locale; prices: PriceSource[]; close: () => void;
  save: (payload: object, record?: Scenario) => Promise<boolean>;
}) {
  const t = (key: string) => label(locale, key);
  const seed = record?.assumptions;
  const [lines, setLines] = useState<Lines>(() => ({
    revenues: (seed?.revenues ?? []).map((values) => ({ key: String(values.id), values })),
    initial: (seed?.initial ?? []).map((values) => ({ key: crypto.randomUUID(), values })),
    costs: (seed?.costs ?? []).map((values) => ({ key: crypto.randomUUID(), values })),
  }));
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const payload = {
      ...collect(data, baseFields), complete: data.get("complete") === "on",
      ...Object.fromEntries(kinds.map((kind) => [kind, lines[kind].map((row) => {
        const scoped = new FormData();
        const fields = lineFields(kind, locale, lines, prices);
        for (const item of fields) {
          for (const value of data.getAll(`${row.key}:${item.name}`)) scoped.append(item.name, value);
        }
        const values = collect(scoped, fields);
        return kind === "revenues" ? { ...values, id: row.key } : values;
      })])),
    };
    setBusy(true);
    try { await save(payload, record); } finally { setBusy(false); }
  }

  function add(kind: keyof Lines) {
    setLines((rows) => ({ ...rows, [kind]: [
      ...rows[kind], { key: crypto.randomUUID(), values: { start: 1 } },
    ] }));
  }

  return <section className="builder-editor">
    <h3>{record ? record.assumptions.title : t("new_scenario")}</h3>
    <p className="field-hint">{t("money_hint")}</p>
    <form className="fields builder-form" method="post" onSubmit={(event) => void submit(event)} aria-busy={busy}>
      <Controls locale={locale} fields={baseFields} values={seed ? {
        title: seed.title, kind: seed.kind, horizon: seed.horizon, initial_cash: seed.initial_cash,
      } : { horizon: 12 }} />
      <label className="research-consent"><input type="checkbox" name="complete" defaultChecked={seed?.complete} />{t("complete")}</label>
      {kinds.map((kind) => <fieldset key={kind} className="builder-lines">
        <legend>{t(kind === "revenues" ? "revenue" : kind)}</legend>
        {lines[kind].map((row, index) => <details key={row.key} className="builder-entry" open={!row.values.name}>
          <summary>{String(row.values.name || `${t(kind === "revenues" ? "revenue" : kind)} ${index + 1}`)}</summary>
          <div className="fields builder-entry-body">
            <Controls locale={locale} fields={lineFields(kind, locale, lines, prices)} values={row.values} prefix={`${row.key}:`} />
            <button type="button" className="text-button" onClick={() => {
              setLines((rows) => ({ ...rows, [kind]: rows[kind].filter((item) => item.key !== row.key) }));
            }}>{t("remove")}</button>
          </div>
        </details>)}
        <button type="button" className="button button-outline button-small" onClick={() => add(kind)} disabled={busy}>
          {t(newLabels[kind])}
        </button>
      </fieldset>)}
      <div className="founder-buttons">
        <button className="button button-primary button-small" disabled={busy}>{t("save")}</button>
        <button type="button" className="text-button" onClick={close} disabled={busy}>{t("cancel")}</button>
      </div>
    </form>
  </section>;
}

const monthlyColumns = [
  "gross", "net", "fixed", "variable", "contribution", "operating", "margin_pct", "flow",
  "extraordinary", "cumulative", "balance", "break_even_revenue", "break_even_units",
] as const;

function payback(locale: Locale, projection: Projection) {
  return projection.payback_month === null ? label(locale, projection.payback_state)
    : `${label(locale, "month")} ${projection.payback_month}`;
}

function ProjectionView({ scenario, project, locale }: { scenario: Scenario; project: Projection; locale: Locale }) {
  const t = (key: string) => label(locale, key);
  const format = (value: Money) => money(locale, scenario.currency, value);
  return <section className="builder-stack">
    <dl className="builder-values">
      {(["outlay", "reserve", "required_capital", "additional_capital"] as const).map((key) =>
        <div key={key}><dt>{t(key)}</dt><dd>{format(project[key])}</dd></div>)}
      <div><dt>{t("payback")}</dt><dd>{payback(locale, project)}</dd></div>
    </dl>
    {project.multiple_revenues && <p className="field-hint">{t("multiple_lines")}</p>}
    <div className="research-table builder-numeric" role="region" tabIndex={0} aria-label={t("dashboard")}>
      <table>
        <caption>{t("dashboard")}</caption>
        <thead><tr><th scope="col">{t("month")}</th>
          {monthlyColumns.map((column) => <th key={column} scope="col">{t(column)}</th>)}
        </tr></thead>
        <tbody>{project.months.map((row) => <tr key={row.month}>
          <th scope="row">{row.month}</th>
          {monthlyColumns.map((key) => <td key={key}>
            {key === "margin_pct" || key === "break_even_units"
              ? row[key] ?? t("unknown") : format(row[key])}
          </td>)}
        </tr>)}</tbody>
      </table>
    </div>
    <p className="field-hint">{project.engine}</p>
  </section>;
}

function Comparison({ scenarios, locale }: { scenarios: Scenario[]; locale: Locale }) {
  const t = (key: string) => label(locale, key);
  const rows = scenarios.map((scenario) => ({ scenario, last: scenario.projection?.months.at(-1) }));
  // Binary floating point is used only to scale the decorative bar widths.
  const scale = Math.max(...rows.map(({ last }) => Math.abs(Number(last?.cumulative ?? 0))), 1);
  return <section className="builder-stack">
    <h3>{t("compare")}</h3>
    <div className="research-table" tabIndex={0} role="region" aria-label={t("compare")}>
      <table>
        <caption>{t("compare")}</caption>
        <thead><tr><th scope="col">{t("scenarios")}</th><th scope="col">{t("horizon")}</th>
          <th scope="col">{t("cumulative")}</th><th scope="col">{t("required_capital")}</th>
          <th scope="col">{t("payback")}</th></tr></thead>
        <tbody>{rows.map(({ scenario, last }) => <tr key={scenario.id}>
          <th scope="row">{scenario.assumptions.title}</th><td>{scenario.assumptions.horizon}</td>
          <td>{money(locale, scenario.currency, last?.cumulative ?? null)}</td>
          <td>{money(locale, scenario.currency, scenario.projection?.required_capital ?? null)}</td>
          <td>{scenario.projection ? payback(locale, scenario.projection) : t("engine_unavailable")}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {rows.some(({ last }) => last?.cumulative != null) && <figure className="builder-comparison">
      <figcaption>{t("cumulative")}</figcaption>
      <ul>{rows.map(({ scenario, last }) => <li key={scenario.id}>
        <div><strong>{scenario.assumptions.title}</strong><span>{money(locale, scenario.currency, last?.cumulative ?? null)}</span></div>
        {last?.cumulative != null && <span aria-hidden="true" className="builder-bar"
          data-negative={last.cumulative.startsWith("-")}
          style={{ width: `${100 * Math.abs(Number(last?.cumulative ?? 0)) / scale}%` }} />}
      </li>)}</ul>
    </figure>}
  </section>;
}
