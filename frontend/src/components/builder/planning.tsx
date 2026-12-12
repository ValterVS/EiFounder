"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import { loadFounder } from "@/lib/founder";
import { errorCode } from "../preferences";
import { label } from "./copy";
import { BuilderAlert, BuilderForm, field, ref, select, type Choice, type Field, type Values } from "./forms";

type Kind = "segments" | "personas" | "items" | "tasks" | "metrics";
type Section = Values & { key: string; version: number; source_review: boolean; source_text: string | null };
type Entry = Values & { id: string; version: number };
type Catalog = {
  archived: boolean; definitions: Record<string, string[]>;
  sections: Section[]; records: Record<Kind, Entry[]>;
  references: Record<string, Values[]>;
};
type Mode = "model" | "audience" | "brand" | "product" | "launch";
type SectionOrKind = Mode | Kind | "mvp" | "sales" | "roadmap" | "activity_list";
const tabs: Record<Mode, SectionOrKind[]> = {
  model: ["model"], audience: ["segments", "personas"], brand: ["brand"],
  product: ["product", "items", "mvp", "roadmap"], launch: ["sales", "metrics", "launch", "activity_list"],
};
const sectionTabs = new Set(["model", "brand", "product", "mvp", "sales", "launch"]);
const priority = ["essential", "important", "optional"];
const status = ["suggested", "unknown", "hypothesis", "confirmed"];
const defaultFields = ["profile", "context", "needs", "problems", "goals", "behavior",
  "barriers", "decisions", "willingness", "channels"];
const toChoices = (entries: Values[] = [], keys = ["title", "name", "claim", "objective"]): Choice[] =>
  entries.map((entry) => ({
    value: String(entry.id),
    text: keys.map((key) => entry[key]).find((value) => typeof value === "string") as string | undefined,
  }));

function referenceChoices(data: Catalog, fieldName: string) {
  if (fieldName === "segment_id") return toChoices(data.records.segments);
  if (fieldName === "item_id") return toChoices(data.records.items);
  if (fieldName === "parent_id") return toChoices(data.records.items.filter((row) => row.kind === "feature"));
  return toChoices(data.references[fieldName]);
}

function recordFields(kind: Kind, data: Catalog, locale: Locale, row?: Entry, launch = false): { main: Field[]; more: Field[] } {
  function references(...names: string[]) {
    return names.map((name) => {
      const opts = referenceChoices(data, name);
      if (row?.[name] && !opts.some((choice) => choice.value === row[name])) {
        opts.push({ value: String(row[name]), text: label(locale, "references") });
      }
      return ref(name, opts);
    });
  }
  if (kind === "segments") return {
    main: [field("name", 120, true), field("profile", 1000, false, "long"),
      select("state", ["hypothetical", "supported"])],
    more: [field("needs", 1000), field("channels", 600), field("value", 1000),
      ...references("evidence_id", "hypothesis_id", "experiment_id")],
  };
  if (kind === "personas") return {
    main: [field("name", 120, true), ref("segment_id", referenceChoices(data, "segment_id"), true),
      select("state", ["hypothetical", "supported"]), field("profile", 600, false, "long")],
    more: [...defaultFields.filter((item) => item !== "profile").map((item) => field(item, 600)),
      ...references("evidence_id", "hypothesis_id")],
  };
  if (kind === "items") return {
    main: [field("title", 120, true), select("kind", ["feature", "functional", "nonfunctional"]),
      select("state", status), select("priority", priority), select("mvp", ["deferred", "included", "excluded"]),
      field("acceptance", 1000, false, "long")],
    more: [field("description", 1000, false, "long"), field("release", 80),
      ...references("parent_id", "segment_id", "hypothesis_id", "risk_id")],
  };
  if (kind === "tasks") return {
    main: [field("title", 120, true), select("kind", ["activity", "phase", "milestone"]),
      select("phase", [...(launch ? [] : ["general"]), "prelaunch", "validation", "promotion", "launch", "tracking", "followup"]),
      select("state", ["planned", "doing", "done"]), field("completion", 1000, false, "long")],
    more: [field("description", 1000), select("priority", priority),
      { name: "position", kind: "number", required: true, min: 0, max: 10000 },
      { name: "due_on", kind: "date", nullable: true }, field("responsible", 120), field("channel", 160),
      ...references("item_id", "risk_id"),
      { name: "dependencies", kind: "multi" as const,
        choices: toChoices(data.records.tasks.filter((task) => task.id !== row?.id)) }],
  };
  return {
    main: [select("name", ["cac", "ltv", "conversion", "churn", "recurring_revenue", "other"]),
      field("value", 20, true, "decimal"), field("unit", 60, true),
      select("state", ["observed", "target", "estimate"]), field("period", 80, true), field("basis", 600, true, "long")],
    more: references("evidence_id", "scenario_id"),
  };
}

export function Planning({ businessId, locale, mode }: { businessId: string; locale: Locale; mode: Mode }) {
  const t = (key: string) => label(locale, key);
  const path = `/businesses/${businessId}/builder`;
  const [data, setData] = useState<Catalog>();
  const [tab, setTab] = useState<SectionOrKind>(tabs[mode][0]);
  const [failure, setFailure] = useState("");
  const [notice, setNotice] = useState(false);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    void loadFounder<Catalog>(path, request.signal)
      .then((payload) => { if (!request.signal.aborted) setData(payload); })
      .catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [path, retry]);

  async function save(url: string, method: "PATCH" | "POST", values: Values) {
    setFailure(""); setNotice(false);
    try {
      await mutate(url, method, values);
      setData(await loadFounder<Catalog>(path));
      setNotice(true);
      return true;
    } catch (error) {
      setFailure(errorCode(error));
      return false;
    }
  }

  if (!data) return failure ? <>
    <BuilderAlert code={failure} locale={locale} />
    <button type="button" className="text-button" onClick={() => { setFailure(""); setRetry((value) => value + 1); }}>{t("retry")}</button>
  </> : <p role="status" className="field-hint">{t("loading")}</p>;

  const catalogKind = tab === "mvp" ? "items" : tab === "activity_list" || tab === "roadmap" ? "tasks" : tab;
  return <div className="builder-stack">
    {tabs[mode].length > 1 && <div className="founder-buttons research-tabs">
      {tabs[mode].map((item) => <button key={item} type="button" className="button button-outline button-small"
        aria-pressed={tab === item} onClick={() => { setTab(item); setNotice(false); setFailure(""); }}>
        {t(item === "items" ? "requirements" : item)}
      </button>)}
    </div>}
    {failure && <BuilderAlert code={failure} locale={locale} />}
    {notice && <p role="status" className="notice success">{t("saved")}</p>}
    {data.archived && <p className="notice">{t("archived")}</p>}
    {tab === "brand" && <p className="field-hint">{t("name_notice")}</p>}
    {sectionTabs.has(tab) && <ul className="builder-rows">
      {data.definitions[tab]?.map((key) => <SectionEntry key={`${tab}.${key}`}
        sectionKey={`${tab}.${key}`} data={data} locale={locale} path={path}
        setFailure={setFailure} save={save} />)}
    </ul>}
    {Object.hasOwn(data.records, catalogKind) && <Assets key={tab} businessId={businessId}
      kind={catalogKind as Kind} mode={tab} data={data} locale={locale} path={path} save={save} />}
  </div>;
}

function SectionEntry({ sectionKey, data, locale, path, setFailure, save }: {
  sectionKey: string; data: Catalog; locale: Locale; path: string;
  setFailure: (code: string) => void;
  save: (url: string, method: "PATCH" | "POST", values: Values) => Promise<boolean>;
}) {
  const t = (key: string) => label(locale, key);
  const section = data.sections.find((row) => row.key === sectionKey);
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState<Section[]>();
  const key = sectionKey.split(".")[1];
  const options = ["knowledge_id", "evidence_id", "segment_id", "scenario_id", "competitor_id", "experiment_id"];
  async function showHistory() {
    try {
      setHistory(await loadFounder<Section[]>(`${path}/sections/${sectionKey}/history`));
    } catch (error) {
      setFailure(errorCode(error));
    }
  }
  return <li>
    <details className="builder-entry">
      <summary><span>{t(key)}</span>{section && <small>{t(String(section.state))}</small>}</summary>
      <div className="builder-entry-body">
        {section?.body && <p className="founder-plain">{section.body}</p>}
        {section?.source_text && <blockquote className="builder-source">
          <span className="field-hint">{t("knowledge_id")} · {t("version")} {section.knowledge_version}</span>
          <p className="founder-plain">{section.source_text}</p>
        </blockquote>}
        {section && <dl className="builder-values">
          {options.filter((key) => key !== "knowledge_id" && section[key]).map((key) => <div key={key}>
            <dt>{t(key)}</dt><dd>{referenceChoices(data, key).find((choice) =>
              choice.value === section[key])?.text ?? t("references")}</dd>
          </div>)}
        </dl>}
        {section?.source_review && <p className="notice">{t("stale")}</p>}
        {sectionKey === "brand.palette" && typeof section?.body === "string" && <ul className="builder-palette">
          {section.body.split(/\s+/).filter((color) => /^#[0-9a-f]{6}$/i.test(color)).map((color, index) =>
            <li key={index}><span style={{ backgroundColor: color }} aria-hidden="true" />{color}</li>)}
        </ul>}
        {sectionKey === "brand.palette" && <p className="field-hint">{t("colors_hint")}</p>}
        {sectionKey === "brand.typography" && section?.body && <blockquote className="builder-typography">
          <p>{section.body}</p>
        </blockquote>}
        {!data.archived && (editing || !section) && <BuilderForm key={section?.version ?? 0} locale={locale}
          fields={[field("body", 2000, false, "long"), select("state", ["unknown", ...status.filter((x) => x !== "unknown")])]}
          more={options.map((name) => {
            const opts = referenceChoices(data, name);
            if (section?.[name] && !opts.some((choice) => choice.value === section[name])) {
              opts.push({ value: String(section[name]), text: t("references") });
            }
            return ref(name, opts);
          })}
          values={section}
          submit={async (payload) => {
            const done = await save(`${path}/sections/${sectionKey}`, "PATCH", { ...payload, version: section?.version ?? 0 });
            if (done) { setEditing(false); setHistory(undefined); }
            return done;
          }} />}
        <div className="founder-buttons">
          {!data.archived && section && <button type="button" className="text-button" onClick={() => setEditing(!editing)}>
            {t(editing ? "cancel" : "edit")}
          </button>}
          {section && <button type="button" className="text-button" onClick={() => void showHistory()}>{t("history")}</button>}
        </div>
        {history && <ol className="research-rows">{history.map((entry) =>
          <li key={entry.version}><strong>{t("version")} {entry.version}</strong><p>{entry.body || entry.source_text}</p></li>)}</ol>}
      </div>
    </details>
  </li>;
}

function Assets({ businessId, kind, mode, data, locale, path, save }: {
  businessId: string; kind: Kind; mode: SectionOrKind; data: Catalog; locale: Locale; path: string;
  save: (url: string, method: "PATCH" | "POST", values: Values) => Promise<boolean>;
}) {
  const t = (key: string) => label(locale, key);
  const [edit, setEdit] = useState<Entry | "new">();
  const row = edit === "new" ? undefined : edit;
  const controls = recordFields(kind, data, locale, row, mode === "activity_list");
  const title = mode === "mvp" ? "mvp" : mode === "activity_list" ? "activity_list" : kind === "items" ? "requirements" : kind === "tasks" ? "roadmap" : kind;
  let records = data.records[kind];
  if (kind === "tasks") {
    records = [...records].filter((entry) => mode !== "activity_list" || entry.phase !== "general")
      .sort((a, b) => Number(a.position) - Number(b.position) || a.id.localeCompare(b.id));
  }
  const name = (entry: Entry) => kind === "metrics" ? t(String(entry.name)) : String(entry.title ?? entry.name);
  return <section className="builder-stack">
    <h3>{t(title)}</h3>
    {!data.archived && <button type="button" className="button button-outline button-small" onClick={() => setEdit("new")}>
      {t("add")}
    </button>}
    {edit && <section className="builder-editor">
      <h4>{row ? name(row) : t(title)}</h4>
      <BuilderForm key={row?.id ?? "new"} locale={locale} fields={controls.main} more={controls.more}
        values={row ?? (kind === "tasks" ? { position: (records.length + 1) * 10 } : {})}
        submit={async (values) => {
          const done = await save(`${path}/records/${kind}${row ? `/${row.id}` : ""}`, row ? "PATCH" : "POST",
            row ? { ...values, version: row.version } : values);
          if (done) setEdit(undefined);
          return done;
        }} />
      <button type="button" className="text-button" onClick={() => setEdit(undefined)}>{t("cancel")}</button>
    </section>}
    {!records.length && <p className="field-hint">{t("empty")}</p>}
    <ul className="builder-rows">{records.map((entry) => <li key={entry.id}>
      <details className="builder-entry">
        <summary><span>{name(entry)}</span><small>{[entry.state, entry.mvp].filter(Boolean).map((value) => t(String(value))).join(" · ")}</small></summary>
        <div className="builder-entry-body">
          <dl className="builder-values">
            {[...controls.main, ...controls.more].map(({ name: key, choices }) => {
              if (key === "title" || key === "name") return null;
              const raw = entry[key];
              if (raw === "" || raw === null || raw === undefined) return null;
              const shown = key === "dependencies" && Array.isArray(raw)
                ? raw.map((item) => name(data.records.tasks.find((task) => task.id === item) ?? entry)).join(", ")
                : choices ? choices.find((choice) => choice.value === raw)?.text ?? t(String(raw)) : String(raw);
              return <div key={key}><dt>{t(key)}</dt><dd>{shown}</dd></div>;
            })}
          </dl>
          {entry.evidence_id && <Link className="text-button" href={`/app/businesses/${businessId}/market?evidence=${entry.evidence_id}`}>
            {t("evidence_id")}
          </Link>}
          {!data.archived && <button type="button" className="text-button" onClick={() => setEdit(entry)}>{t("edit")}</button>}
        </div>
      </details>
    </li>)}</ul>
  </section>;
}
