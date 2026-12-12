"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import { loadFounder } from "@/lib/founder";
import { errorCode } from "../preferences";
import { option, researchCopy, type Copy } from "./copy";
import { ResearchAlert, ResearchForm, dateField, field, reference, selectField, urlField, type Field, type Values } from "./forms";

type RecordItem = Values & { id: string };
type Kind = "competitors" | "hypotheses" | "experiments" | "risks";
type Catalog = Record<Kind, RecordItem[]> & {
  archived: boolean; evidence: RecordItem[]; sources: RecordItem[];
  suggestions: RecordItem[]; investigations: RecordItem[];
};

const kinds = ["hypotheses", "experiments", "risks"] as const;
const heading = { competitors: "newCompetitor", hypotheses: "newHypothesis",
  experiments: "newExperiment", risks: "newRisk" } as const;
const text = (item: RecordItem, name: string) => String(item[name] ?? "");

function choices(items: RecordItem[], title: string) {
  return items.map((item) => [item.id, text(item, title) || text(item, "url")] as const);
}

function fields(t: Copy, kind: Kind, data: Catalog, current?: RecordItem): { main: Field[]; more?: Field[] } {
  const evidence = choices(data.evidence.filter((item) => item.mode !== "test"), "claim");
  const decisions = choices(data.suggestions.filter((item) => item.topic === "decision"), "title");
  if (kind === "competitors") return {
    main: [field("name", 140, true), selectField(t, "kind", ["direct", "indirect", "substitute"]),
      urlField("website"), field("region", 160), field("offer", 500, false, "long")],
    more: [field("segment", 160), field("audience", 200), field("value", 500), field("model", 300),
      selectField(t, "price_status", ["unknown", "unpublished", "observed"]), field("prices", 300),
      field("differentiators", 500), field("limitations", 500), dateField("reviewed_on"),
      reference("investigation_id", choices(data.investigations.filter((item) => item.mode !== "test"), "question")),
      reference("source_ids", choices(data.sources.filter((item) => item.method !== "test"), "title"), true)],
  };
  if (kind === "hypotheses") return {
    main: [field("claim", 900, true, "long"), selectField(t, "category", [
      "problem", "demand", "audience", "willingness_to_pay", "channel", "value", "differentiation",
      "operations", "technology",
    ]), selectField(t, "state", ["unknown", "testing", "partial", "contradicted", "inconclusive", "validated"]),
      field("criteria", 600, false, "long"), field("observed", 800, false, "long")],
    more: [reference("evidence_ids", evidence, true)],
  };
  if (kind === "experiments") return {
    main: [reference("hypothesis_id", choices(data.hypotheses.filter(
      (item) => !current || item.id === current.hypothesis_id,
    ), "claim"), false, true), field("objective", 400, true),
      selectField(t, "kind", ["interviews", "survey", "interest", "pricing", "presale", "prototype", "landing", "channel"]),
      field("methodology", 700, false, "long"), field("success", 400), dateField("due_on")],
    more: [selectField(t, "state", ["planned", "running", "completed", "inconclusive"]),
      field("audience", 300), field("resources", 400), field("metrics", 400),
      field("results", 900, false, "long"), field("limitations", 500), field("conclusion", 600)],
  };
  return {
    main: [field("claim", 900, true, "long"), selectField(t, "category", [
      "market", "competition", "demand", "financial", "operational", "technical", "regulatory", "acquisition", "dependencies",
    ]), selectField(t, "impact", ["unknown", "low", "medium", "high"]),
      selectField(t, "state", ["open", "monitoring", "mitigated", "closed"]), field("mitigation", 600, false, "long")],
    more: [selectField(t, "likelihood", ["unknown", "low", "medium", "high"]), field("rationale", 400),
      reference("hypothesis_id", choices(data.hypotheses, "claim")), reference("decision_id", decisions),
      reference("evidence_ids", evidence, true)],
  };
}

export function ResearchCatalog({ businessId, locale, mode }: {
  businessId: string; locale: Locale; mode: "competitors" | "validation";
}) {
  const t = researchCopy[locale];
  const base = `/businesses/${businessId}/research`;
  const [data, setData] = useState<Catalog>();
  const [failure, setFailure] = useState("");
  const [notice, setNotice] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [tab, setTab] = useState<Kind>(mode === "competitors" ? "competitors" : "hypotheses");
  const [draft, setDraft] = useState<{ current?: RecordItem; seed?: RecordItem }>();
  const [history, setHistory] = useState<{ id: string; items: RecordItem[] }>();
  useEffect(() => {
    const request = new AbortController();
    void loadFounder<Catalog>(`${base}/catalog`, request.signal).then((payload) => {
      if (!request.signal.aborted) setData(payload);
    }).catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [base, attempt]);

  async function save(payload: Values, current?: RecordItem, seed?: RecordItem) {
    setFailure(""); setNotice(false);
    const url = `${base}/${tab}${current ? `/${current.id}` : ""}`;
    const props: Values = { ...payload };
    if (current && tab !== "competitors") props.version = current.version;
    if (current && data) {
      for (const [name, entries] of [["source_ids", data.sources], ["evidence_ids", data.evidence]] as const) {
        const existing = current[name];
        const edited = props[name];
        if (Array.isArray(existing) && Array.isArray(edited)) {
          const visible = new Set(entries.map((entry) => entry.id));
          props[name] = [...edited, ...existing.filter((id) => !visible.has(id))];
        }
      }
    }
    if (seed) props.knowledge_id = seed.id;
    if (tab === "competitors") props.archived ??= current?.archived ?? false;
    try {
      await mutate(url, current ? "PATCH" : "POST", props);
      setData(await loadFounder<Catalog>(`${base}/catalog`));
      setDraft(undefined);
      setNotice(true);
      return true;
    } catch (error) {
      setFailure(errorCode(error));
      return false;
    }
  }

  async function showHistory(id: string) {
    try {
      const items = await loadFounder<RecordItem[]>(`${base}/hypotheses/${id}/history`);
      setHistory({ id, items });
    } catch (error) {
      setFailure(errorCode(error));
    }
  }

  if (!data) return failure ? <>
    <ResearchAlert code={failure} locale={locale} />
    <button className="text-button" onClick={() => { setFailure(""); setAttempt((value) => value + 1); }}>{t.retry}</button>
  </> : <p role="status" className="field-hint">{t.loading}</p>;

  const controls = fields(t, tab, data, draft?.current);
  const suggestions = data.suggestions.filter((item) =>
    (tab === "hypotheses" && item.topic === "hypothesis") || (tab === "risks" && item.topic === "risk"));
  const evidencePath = `/app/businesses/${businessId}/market`;
  const conversationPath = `/app/businesses/${businessId}/conversation`;

  return <div className="research-stack">
    {mode === "validation" && <div className="founder-buttons research-tabs">
      {kinds.map((kind) => <button key={kind} type="button" className="button button-outline button-small"
        aria-pressed={tab === kind} onClick={() => { setTab(kind); setDraft(undefined); setFailure(""); setNotice(false); }}>
        {t[kind]}
      </button>)}
    </div>}
    {failure && <ResearchAlert code={failure} locale={locale} />}
    {notice && <p className="notice success" role="status">{t.saved}</p>}
    {tab === "competitors" && <p className="field-hint">{t.noCompetition}</p>}
    {!data.archived && <>
      <button className="button button-outline button-small" onClick={() => setDraft({})}
        disabled={tab === "experiments" && !data.hypotheses.length}>{t[heading[tab]]}</button>
      {suggestions.length > 0 && <details className="founder-details"><summary>{t.suggested}</summary>
        <ul>{suggestions.map((item) => <li key={item.id}>
          <button className="text-button" onClick={() => setDraft({ seed: item })}>{item.title}</button>
        </li>)}</ul>
      </details>}
      {draft && <section className="research-section">
        <h3>{draft.current ? t.edit : t[heading[tab]]}</h3>
        <ResearchForm key={`${tab}-${draft.current?.id ?? draft.seed?.id ?? "create"}`}
          copy={t} fields={controls.main} extraFields={controls.more}
          values={draft.current ?? (draft.seed ? { claim: draft.seed.content } : {})}
          confirmation={tab === "hypotheses"} submit={(values) => save(values, draft.current, draft.seed)} />
        <button className="text-button" type="button" onClick={() => setDraft(undefined)}>{t.cancel}</button>
      </section>}
    </>}
    {tab === "competitors" && !!data.competitors.length && <CompetitorTable items={data.competitors} t={t} />}
    {!data[tab].length && <p className="field-hint">{t.none}</p>}
    <ul className="research-rows">{data[tab].map((item) => {
      const label = text(item, tab === "competitors" ? "name" : tab === "experiments" ? "objective" : "claim");
      return <li key={item.id}>
        <h3>{label}</h3>
        <p className="field-hint">{[item.category, item.kind, item.state, item.origin, item.archived ? "archived" : null]
          .filter(Boolean).map((value) => option(t, String(value))).join(" · ")}</p>
        {tab === "competitors" && <p>{[item.region, item.offer, item.differentiators, item.limitations].filter(Boolean).join(" · ")}</p>}
        {tab === "hypotheses" && <p>{[item.criteria, item.observed].filter(Boolean).join(" · ")}</p>}
        {tab === "experiments" && <p>{[item.methodology, item.success, item.results, item.conclusion].filter(Boolean).join(" · ")}</p>}
        {tab === "risks" && <p>{item.mitigation}</p>}
        <div className="research-references">
          {Array.isArray(item.evidence_ids) && item.evidence_ids.map((id) => {
            const reference = data.evidence.find((entry) => entry.id === id);
            return <Link key={id} href={`${evidencePath}?evidence=${id}#research-evidence-${id}`}>
              {reference ? reference.claim : t.evidence}
            </Link>;
          })}
          {Array.isArray(item.source_ids) && item.source_ids.map((id) => {
            const source = data.sources.find((entry) => entry.id === id);
            return source && <a key={id} href={text(source, "url")}
              target="_blank" rel="noopener noreferrer">{source.title || source.url}</a>;
          })}
        </div>
        <div className="founder-buttons">
          {!data.archived && <button className="text-button" onClick={() => setDraft({ current: item })}>{t.edit}</button>}
          {!data.archived && tab === "competitors" &&
            <button className="text-button" onClick={() => {
              const values: Values = { ...item };
              delete values.id;
              void save({ ...values, archived: !item.archived }, item);
            }}>{item.archived ? t.restore : t.archive}</button>}
          {tab === "hypotheses" && <button className="text-button" onClick={() => void showHistory(item.id)}>{t.historyChanges}</button>}
          {tab === "experiments" && ["interviews", "survey"].includes(text(item, "kind")) &&
            <Link className="text-button" href={`${conversationPath}?guide=interviews`}>{t.openConversation}</Link>}
        </div>
        {history?.id === item.id && <ol className="research-rows">
          {history.items.map((change, index) => <li key={index}>
            <p className="field-hint">{option(t, text(change, "state"))} · {text(change, "created_at").slice(0, 10)}</p>
            <p>{change.claim}</p>
          </li>)}
        </ol>}
      </li>;
    })}</ul>
  </div>;
}

function CompetitorTable({ items, t }: { items: RecordItem[]; t: Copy }) {
  const columns = ["name", "kind", "region", "offer", "value", "model", "prices", "differentiators"] as const;
  const active = items.filter((item) => !item.archived);
  if (!active.length) return null;
  return <div className="research-table" tabIndex={0} role="region" aria-label={t.compare}>
    <table>
      <caption>{t.compare}</caption>
      <thead><tr>{columns.map((key) => <th key={key} scope="col">{t.labels[key]}</th>)}</tr></thead>
      <tbody>{active.map((item) => <tr key={item.id}>{columns.map((key) => <td key={key}>
        {key === "kind" ? option(t, text(item, key)) : key === "prices" && item.price_status !== "observed"
          ? option(t, text(item, "price_status")) : item[key] || t.unknown}
      </td>)}</tr>)}</tbody>
    </table>
  </div>;
}
