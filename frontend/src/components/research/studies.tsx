"use client";

import { useCallback, useEffect, useState } from "react";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import { loadFounder } from "@/lib/founder";
import { errorCode } from "../preferences";
import { option, researchCopy, type Copy } from "./copy";
import { ResearchAlert, ResearchForm, dateField, field, reference, selectField, urlField, type Values } from "./forms";

type Run = {
  id: string; question: string; segment: string; region: string; audience: string;
  objective: string; restrictions: string; knowledge_id: string | null; message_id: string | null;
  previous_id: string | null; mode: "manual" | "test" | "openai";
  status: "pending" | "running" | "completed" | "partial" | "interrupted" | "failed";
  summary: string; limitations: string; created_at: string;
};
type Source = {
  id: string; url: string; title: string | null; publisher: string | null;
  published_on: string | null; accessed_on: string | null; source_type: string; method: string; limitations: string;
};
type Evidence = {
  id: string; investigation_id: string; claim: string; nature: string; category: string;
  stance: string; review: string; review_notes: string; excerpt: string; context: string;
  methodology: string; region: string; observed_on: string | null; unit: string;
  limitations: string; source_ids: string[];
};
type Study = Run & { sources: Source[]; evidence: Evidence[] };
type Suggestion = { id: string; title: string; content: string; topic: string };
type Dashboard = {
  archived: boolean; test_available: boolean; investigations: Run[]; suggestions: Suggestion[];
  usage: { business_microusd: number; account_microusd: number; business_limit_microusd: number };
};
const active = (item: Run) => item.status === "pending" || item.status === "running";

function editableScope(run: Run): Values {
  const { question, segment, region, audience, objective, restrictions, knowledge_id, message_id } = run;
  return { question, segment, region, audience, objective, restrictions, knowledge_id, message_id };
}

export function Studies({ businessId, locale, messageId, evidenceId }: {
  businessId: string; locale: Locale; messageId?: string; evidenceId?: string;
}) {
  const t = researchCopy[locale];
  const path = `/businesses/${businessId}/research`;
  const [data, setData] = useState<Dashboard>();
  const [selectedId, setSelectedId] = useState<string>();
  const [selected, setSelected] = useState<Study>();
  const [failure, setFailure] = useState("");
  const [notice, setNotice] = useState(false);
  const [editing, setEditing] = useState(true);
  const [seed, setSeed] = useState<Values>({});
  const [seedRevision, setSeedRevision] = useState(0);
  const [scope, setScope] = useState<Values>();
  const [starting, setStarting] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [initialized, setInitialized] = useState(false);

  const refresh = useCallback(async () => {
    const dashboard = await loadFounder<Dashboard>(path);
    setData(dashboard);
    if (!selectedId) setSelectedId(dashboard.investigations[0]?.id);
    if (selectedId) setSelected(await loadFounder<Study>(`${path}/investigations/${selectedId}`));
  }, [path, selectedId]);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const dashboard = await loadFounder<Dashboard>(path, controller.signal);
      if (controller.signal.aborted) return;
      setData(dashboard);
      let preferred = dashboard.investigations[0]?.id;
      if (evidenceId) {
        const finding = await loadFounder<Evidence>(`${path}/evidence/${encodeURIComponent(evidenceId)}`, controller.signal);
        preferred = finding.investigation_id;
      }
      if (messageId) {
        const starter = await loadFounder<{ question: string }>(
          `${path}/messages/${encodeURIComponent(messageId)}/scope`, controller.signal,
        );
        setSeed({ question: starter.question, message_id: messageId });
        setSeedRevision((value) => value + 1);
      }
      if (!controller.signal.aborted) {
        setSelectedId(preferred);
        setEditing(Boolean(messageId) || !preferred);
        setInitialized(true);
      }
    }
    void load().catch((error) => { if (!controller.signal.aborted) setFailure(errorCode(error)); });
    return () => controller.abort();
  }, [path, evidenceId, messageId, attempt]);

  useEffect(() => {
    if (!selectedId) return;
    const request = new AbortController();
    void loadFounder<Study>(`${path}/investigations/${selectedId}`, request.signal)
      .then((study) => { if (!request.signal.aborted) setSelected(study); })
      .catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [path, selectedId]);

  const waiting = selected?.id === selectedId && selected && selected.mode !== "manual" && active(selected);
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void refresh().catch((error) => setFailure(errorCode(error))), 1000);
    return () => window.clearInterval(timer);
  }, [waiting, refresh]);

  const createPath = `${path}/investigations`;
  async function start(mode: "manual" | "test") {
    if (!scope || starting) return;
    setStarting(true);
    setFailure("");
    setNotice(false);
    try {
      const created = await mutate<Run>(createPath, "POST", { ...scope, mode });
      setSelectedId(created.id);
      setEditing(false);
      setScope(undefined);
      setData(await loadFounder<Dashboard>(path));
      setNotice(true);
    } catch (error) {
      setFailure(errorCode(error));
    } finally {
      setStarting(false);
    }
  }

  async function action(url: string, values: Values = {}) {
    setFailure("");
    setNotice(false);
    try {
      await mutate(url, "POST", values);
      await refresh();
      setNotice(true);
      return true;
    } catch (error) {
      setFailure(errorCode(error));
      return false;
    }
  }

  function resetScope(values: Values) {
    setSeed(values); setScope(undefined); setEditing(true);
    setSeedRevision((revision) => revision + 1);
  }

  if (!data || !initialized) return failure ? <>
    <ResearchAlert locale={locale} code={failure} />
    <button className="text-button" onClick={() => { setFailure(""); setAttempt((value) => value + 1); }}>{t.retry}</button>
  </> : <p className="field-hint" role="status">{t.loading}</p>;

  const shown = selectedId === selected?.id ? selected : undefined;
  const price = new Intl.NumberFormat(locale, { style: "currency", currency: "USD", maximumFractionDigits: 6 });
  return <div className="research-stack">
    {failure && <ResearchAlert locale={locale} code={failure} />}
    {notice && <p className="notice success" role="status">{t.saved}</p>}
    <p className="notice">{t.blockedText}</p>
    {!data.archived && <>
      <button className="button button-outline button-small" onClick={() => resetScope({})}>{t.newInvestigation}</button>
      {editing && <section className="research-section">
        <h3>{t.scope}</h3>
        {data.suggestions.length > 0 && <details className="founder-details"><summary>{t.suggested}</summary>
          <ul>{data.suggestions.map((item) => <li key={item.id}>
            <button className="text-button" onClick={() => resetScope({
              question: item.content.slice(0, 700), knowledge_id: item.id,
            })}>{item.title}</button>
          </li>)}</ul>
        </details>}
        {!scope ? <ResearchForm key={seedRevision} copy={t} values={seed} label={t.reviewScope}
          fields={[field("question", 700, true, "long"), field("segment", 160), field("region", 160)]}
          extraFields={[field("audience", 200), field("objective", 400), field("restrictions", 400)]}
          submit={(values) => {
            setScope({ ...seed, ...values, request_id: crypto.randomUUID() });
            return false;
          }} /> : <>
          <dl className="research-scope">
            {(["question", "segment", "region", "audience", "objective", "restrictions"] as const).map((key) =>
              scope[key] ? <div key={key}><dt>{t.labels[key]}</dt><dd>{String(scope[key])}</dd></div> : null)}
          </dl>
          <p className="field-hint">{t.scopeDisclosure}</p>
          {data.test_available && <p className="field-hint">{t.testNotice}</p>}
          <div className="founder-buttons">
            <button className="button button-primary button-small" disabled={starting} onClick={() => void start("manual")}>{t.manual}</button>
            {data.test_available && <button className="button button-outline button-small" disabled={starting} onClick={() => void start("test")}>{t.test}</button>}
            <button className="text-button" onClick={() => resetScope(scope)} disabled={starting}>{t.edit}</button>
          </div>
        </>}
      </section>}
    </>}
    <label className="field">{t.history}
      <select value={selectedId ?? ""} onChange={(event) => setSelectedId(event.target.value || undefined)}>
        <option value="">{t.none}</option>
        {data.investigations.map((item) => <option key={item.id} value={item.id}>
          {item.question} · {option(t, item.mode)} · {option(t, item.status)}
        </option>)}
      </select>
    </label>
    {shown && <Investigation key={shown.id} t={t} study={shown} archived={data.archived}
      path={path} suggestions={data.suggestions} action={action} repeat={() => resetScope({ ...editableScope(shown), previous_id: shown.id })} />}
    <details className="founder-details"><summary>{t.researchUsage}</summary>
      <p>{data.usage.business_limit_microusd
        ? `${price.format(data.usage.business_microusd / 1e6)} / ${price.format(data.usage.business_limit_microusd / 1e6)}`
        : t.noBudget}</p>
    </details>
  </div>;
}

function Investigation({ t, study, archived, path, suggestions, action, repeat }: {
  t: Copy; study: Study; archived: boolean; path: string; suggestions: Suggestion[];
  action: (url: string, values?: Values) => Promise<boolean>; repeat: () => void;
}) {
  const base = `${path}/investigations/${study.id}`;
  const manual = !archived && study.mode === "manual" && study.status === "pending";
  const methods = ["unknown", "report", "official", "academic", "company", "interview", "web"];
  const categories = ["market", "need", "problem", "trend", "offer", "price", "barrier",
    "opportunity", "risk", "gap", "market_size", "competition"];
  const natures = ["declared", "external", "calculation", "estimate", "inference", "unvalidated", "suggestion", "unknown"];
  const contradictory = study.evidence.some((item) => item.stance === "supports") &&
    study.evidence.some((item) => item.stance === "challenges");
  return <section className="research-section">
    <h3>{study.question}</h3>
    <p className="field-hint">{option(t, study.mode)} · {option(t, study.status)}</p>
    <dl className="research-scope">
      {(["segment", "region", "audience", "objective", "restrictions"] as const).map((key) =>
        study[key] ? <div key={key}><dt>{t.labels[key]}</dt><dd>{study[key]}</dd></div> : null)}
    </dl>
    {study.summary && <p className="founder-plain">{study.summary}</p>}
    {study.limitations && <p className="field-hint">{study.limitations}</p>}
    {study.mode === "test" && <p className="notice">{t.testNotice}</p>}
    {!archived && <div className="founder-buttons">
      {active(study) && <button className="text-button" onClick={() => void action(`${base}/cancel`)}>{t.pause}</button>}
      <button className="text-button" onClick={repeat}>{t.startOver}</button>
    </div>}
    <h4>{t.sources}</h4>
    {!study.sources.length && <p className="field-hint">{t.none}</p>}
    <ul className="research-rows">{study.sources.map((source) => <li id={`source-${source.id}`} key={source.id}>
      <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title || source.url}</a>
      <p className="field-hint">{option(t, source.method)} · {option(t, source.source_type)}</p>
      <p className="field-hint">{t.labels.publisher} {source.publisher || t.unknown}
        {" · "}{t.labels.published_on} {source.published_on || t.unknown}
        {" · "}{t.labels.accessed_on} {source.accessed_on || t.unknown}</p>
      {source.limitations && <p>{source.limitations}</p>}
    </li>)}</ul>
    {manual && <details className="founder-details"><summary>{t.addSource}</summary>
      <ResearchForm copy={t} submit={(values) => action(`${base}/sources`, values)}
        fields={[urlField("url", true), { ...field("title", 200), nullable: true }]}
        extraFields={[{ ...field("publisher", 160), nullable: true }, dateField("published_on"),
          dateField("accessed_on"), selectField(t, "source_type", methods), field("limitations", 600)]} />
    </details>}
    <h4>{t.evidence}</h4>
    {contradictory && <p className="notice">{t.contradiction}</p>}
    {!study.evidence.length && <p className="field-hint">{t.none}</p>}
    <ul className="research-rows">{study.evidence.map((item) => <li id={`research-evidence-${item.id}`} key={item.id}>
      <p className="field-hint">{option(t, item.category)} · {option(t, item.nature)} · {option(t, item.stance)} · {option(t, item.review)}</p>
      <strong>{item.claim}</strong>
      <p>{[item.context, item.methodology, item.region, item.observed_on, item.unit].filter(Boolean).join(" · ")}</p>
      {item.excerpt && <blockquote>{item.excerpt}</blockquote>}
      {item.limitations && <p className="field-hint">{item.limitations}</p>}
      {item.source_ids.map((id) => {
        const source = study.sources.find((source) => source.id === id);
        return source && <a className="research-reference" key={id} href={`#source-${id}`}>{source.title || source.url}</a>;
      })}
      {item.review_notes && <p className="field-hint">{t.reviewed} · {item.review_notes}</p>}
      {!archived && item.review === "pending" && <details className="founder-details">
        <summary>{t.reviewQuality}</summary><p className="field-hint">{t.sourceQuality}</p>
        <ResearchForm copy={t} label={t.confirmReview} fields={[field("review_notes", 800, true, "long")]}
          submit={(values) => action(`${path}/evidence/${item.id}/review`, { ...values, review: "accepted" })}
          secondary={{ label: t.rejectReview, submit: (values) => action(
            `${path}/evidence/${item.id}/review`, { ...values, review: "rejected" }) }} />
      </details>}
    </li>)}</ul>
    {manual && <>
      <details className="founder-details"><summary>{t.addEvidence}</summary>
        <ResearchForm copy={t} submit={(values) => action(`${base}/evidence`, values)}
          fields={[field("claim", 900, true, "long"), selectField(t, "category", categories),
            selectField(t, "nature", natures), selectField(t, "stance", ["context", "supports", "challenges"]),
            reference("source_ids", study.sources.map((source) => [source.id, source.title || source.url]), true)]}
          extraFields={[field("context", 500), field("limitations", 600), field("excerpt", 400),
            field("methodology", 500), field("region", 160), field("unit", 70), dateField("observed_on"),
            reference("decision_id", suggestions.filter((item) => item.topic === "decision").map((item) => [item.id, item.title]))]} />
      </details>
      <details className="founder-details"><summary>{t.finish}</summary>
        <ResearchForm copy={t} label={t.finish} fields={[field("summary", 2400, false, "long"),
          field("limitations", 1200, true, "long")]} submit={(values) => action(`${base}/finish`, values)} />
      </details>
    </>}
  </section>;
}
