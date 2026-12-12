"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import { loadFounder } from "@/lib/founder";
import { FounderMarkdown } from "../founder/markdown";
import { errorCode } from "../preferences";
import { label } from "./copy";
import { DownloadButton, PackageDownload } from "./downloads";
import { BuilderAlert, BuilderForm, field } from "./forms";

const kinds = ["executive", "business", "research", "financial", "brand", "product", "mvp", "launch"] as const;
type Kind = typeof kinds[number];
type Listing = { archived: boolean; documents: { kind: Kind; version: number }[] };
type Source = { id: string; kind: string; title: string; version: number | null };
type Document = {
  kind: Kind; id: string; version: number; current_version: number; body: string;
  missing: string[]; references: Source[]; origin: string; stale: boolean;
};

function sourcePath(root: string, ref: Source) {
  if (ref.kind === "scenario") return `${root}/finance`;
  if (ref.kind === "task") return `${root}/launch`;
  if (ref.kind === "item") return `${root}/product`;
  if (ref.kind === "knowledge") return `${root}/conversation`;
  if (ref.kind === "evidence") return `${root}/market?evidence=${ref.id}#research-evidence-${ref.id}`;
  if (ref.kind === "section") {
    const group = ref.title.split(".")[0];
    if (["brand", "product", "model", "launch"].includes(group)) return `${root}/${group}`;
    if (group === "mvp") return `${root}/product`;
    if (group === "sales") return `${root}/launch`;
  }
  return null;
}

export function Documents({ businessId, locale }: { businessId: string; locale: Locale }) {
  const t = (key: string) => label(locale, key);
  const path = `/businesses/${businessId}/builder/documents`;
  const [listing, setListing] = useState<Listing>();
  const [kind, setKind] = useState<Kind>("executive");
  const [doc, setDoc] = useState<Document>();
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [notice, setNotice] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [acknowledged, setAcknowledged] = useState("");
  const present = listing?.documents.find((item) => item.kind === kind);

  useEffect(() => {
    const request = new AbortController();
    void loadFounder<Listing>(path, request.signal)
      .then((data) => { if (!request.signal.aborted) setListing(data); })
      .catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [path, attempt]);

  useEffect(() => {
    if (!present) return;
    const request = new AbortController();
    void loadFounder<Document>(`${path}/${kind}`, request.signal)
      .then((data) => { if (!request.signal.aborted) { setDoc(data); setLoading(false); } })
      .catch((error) => {
        if (!request.signal.aborted) { setFailure(errorCode(error)); setLoading(false); }
      });
    return () => request.abort();
  }, [path, kind, present]);

  async function mutateDraft(action: "compose" | "edit", body?: string) {
    if (busy) return false;
    setBusy(true); setNotice(false); setFailure("");
    try {
      const result = action === "compose"
        ? await mutate<Document>(`${path}/${kind}/compose`, "POST", { locale, version: present?.version ?? 0 })
        : await mutate<Document>(`${path}/${kind}`, "PATCH", { body, version: doc?.version });
      setDoc(result);
      setListing((items) => items && { ...items, documents: [
        ...items.documents.filter((item) => item.kind !== result.kind), { kind: result.kind, version: result.version },
      ] });
      setNotice(true); setEditing(false);
      return true;
    } catch (error) {
      setFailure(errorCode(error));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function viewVersion(version: number) {
    setFailure(""); setEditing(false);
    try {
      setDoc(await loadFounder<Document>(`${path}/${kind}?version=${version}`));
    } catch (error) { setFailure(errorCode(error)); }
  }

  if (!listing) return failure ? <>
    <BuilderAlert code={failure} locale={locale} />
    <button type="button" className="text-button" onClick={() => { setFailure(""); setAttempt((value) => value + 1); }}>{t("retry")}</button>
  </> : <p className="field-hint" role="status">{t("loading")}</p>;

  const shown = doc?.kind === kind ? doc : undefined;
  const needsReview = shown && (shown.stale || shown.version !== shown.current_version);
  const versionKey = shown ? `${shown.id}:${shown.version}` : "";
  return <div className="builder-stack">
    <label className="field">{t("documents")}
      <select value={kind} onChange={(event) => {
        const value = event.target.value as Kind;
        setKind(value); setEditing(false); setFailure(""); setNotice(false);
        setLoading(listing.documents.some((entry) => entry.kind === value));
      }}>
        {kinds.map((value) => <option key={value} value={value}>{t(value)}</option>)}
      </select>
    </label>
    {failure && <BuilderAlert code={failure} locale={locale} />}
    {notice && <p className="notice success" role="status">{t("saved")}</p>}
    {listing.archived && <p className="notice">{t("archived")}</p>}
    {!listing.archived && <div className="founder-buttons">
      <button type="button" className="button button-primary button-small" disabled={busy || loading}
        onClick={() => void mutateDraft("compose")}>{t(present ? "recompose" : "compose")}</button>
      {shown?.version === present?.version && shown && <button type="button"
        className="text-button" onClick={() => setEditing(!editing)}>{t(editing ? "cancel" : "edit")}</button>}
    </div>}
    {loading && <p role="status" className="field-hint">{t("loading")}</p>}
    {!shown && !loading && <p className="field-hint">{t("empty")}</p>}
    {shown && <>
      <div className="founder-buttons">
        <strong>{t("version")} {shown.version} · {t(shown.origin)}</strong>
        {shown.version > 1 && <button type="button" className="text-button"
          onClick={() => void viewVersion(shown.version - 1)}>{t("history")}</button>}
        {shown.version < shown.current_version && <button type="button" className="text-button"
          onClick={() => void viewVersion(shown.current_version)}>{t("current")}</button>}
      </div>
      {shown.stale && <p className="notice">{t("stale")}</p>}
      {!editing && <>
        {needsReview && <label className="research-consent">
          <input type="checkbox" checked={acknowledged === versionKey}
            onChange={(event) => setAcknowledged(event.target.checked ? versionKey : "")} />
          {locale === "pt-BR" ? "Exportar a versão histórica ou desatualizada que estou vendo."
            : "Export the historical or outdated version shown."}
        </label>}
        <div className="founder-buttons">
          {(["pdf", "docx"] as const).map((format) => <DownloadButton
            key={`${versionKey}:${format}`} locale={locale}
            path={`/businesses/${businessId}/release/documents/${kind}/${format}`}
            data={{ version: shown.version, acknowledge_stale: acknowledged === versionKey }}
            disabled={needsReview && acknowledged !== versionKey}
            filename={`eifounder-${kind}.${format}`}>{`${locale === "pt-BR" ? "Baixar" : "Download"} ${format.toUpperCase()}`}</DownloadButton>)}
        </div>
      </>}
      {!!shown.missing.length && <p className="notice">
        {t("pending")} · {shown.missing.map((item) => t(item)).join(", ")}
      </p>}
      {editing ? <BuilderForm key={shown.version} locale={locale} fields={[field("body", 11000, false, "long")]}
        values={{ body: shown.body }} submit={(values) => mutateDraft("edit", String(values.body))} /> :
        <article className="builder-document"><FounderMarkdown content={shown.body} /></article>}
      {!!shown.references.length && <details className="builder-entry">
        <summary>{t("references")}</summary>
        <ul className="research-rows">{shown.references.map((source, index) => {
          const href = sourcePath(`/app/businesses/${businessId}`, source);
          const title = source.kind === "section" ? t(source.title.split(".")[1]) : source.title;
          return <li key={`${source.id}-${index}`}>
            {href ? <Link href={href}>{title}</Link> : title}{" "}
            {source.version && <span className="field-hint">· {t("version")} {source.version}</span>}
          </li>;
        })}</ul>
      </details>}
    </>}
    <Link href={`/app/businesses/${businessId}/finance`}>{locale === "pt-BR" ? "Projeções financeiras em CSV" : "Financial forecasts in CSV"}</Link>
    <PackageDownload businessId={businessId} locale={locale} />
  </div>;
}
