"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import { type Knowledge, type KnowledgeFields, type Proposal, type Usage } from "@/lib/founder";
import { founderError, founderMessages } from "@/lib/founder-messages";
import { errorCode } from "../preferences";
import { researchCopy } from "../research/copy";

export function ProposalReview({ item, locale, path, researchPath, disabled, reviewed }: {
  item: Proposal; locale: Locale; path: string; researchPath?: string; disabled: boolean;
  reviewed: (proposal: Proposal) => void;
}) {
  const t = founderMessages[locale];
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");

  async function send(action: "accept" | "reject", edited?: KnowledgeFields) {
    if (busy || disabled) return;
    setBusy(true);
    setFailure("");
    try {
      reviewed(await mutate<Proposal>(`${path}/proposals/${item.id}/review`, "POST", { action, edited }));
      setEditing(false);
    } catch (error) {
      setFailure(errorCode(error));
    } finally {
      setBusy(false);
    }
  }

  function acceptEdited(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void send("accept", {
      topic: item.topic, nature: item.nature,
      title: String(data.get("title")), content: String(data.get("content")),
    });
  }

  return <article className="founder-proposal">
    <p className="field-hint">{t.topic[item.topic]} · {t.nature[item.nature]}</p>
    <h4>{item.title}</h4>
    <p className="founder-plain">{item.content}</p>
    <p className="field-hint">
      {item.target_id ? t.updatedProposal : t.newProposal} · <a href={`#message-${item.source_message_id}`}>{t.proposalOrigin}</a>
    </p>
    {!!item.evidence_ids?.length && researchPath && <ul className="research-references">
      {item.evidence_ids.map((id, index) => <li key={id}><Link href={`${researchPath}?evidence=${id}#research-evidence-${id}`}>
        {researchCopy[locale].evidence} {index + 1}
      </Link></li>)}
    </ul>}
    {item.status !== "pending" ? <p className="founder-review-status">{t[item.status]}</p> :
      !disabled && (editing ? <form className="fields" onSubmit={acceptEdited} method="post">
        <label className="field">{t.fields.title}<input name="title" required maxLength={120} defaultValue={item.title} /></label>
        <label className="field">{t.fields.content}<textarea name="content" required maxLength={1600} defaultValue={item.content} /></label>
        <div className="founder-buttons">
          <button className="button button-primary button-small" disabled={busy}>{t.accept}</button>
          <button className="text-button" type="button" onClick={() => setEditing(false)} disabled={busy}>{t.cancelEdit}</button>
        </div>
      </form> : <div className="founder-buttons">
        <button className="button button-primary button-small" disabled={busy} onClick={() => void send("accept")}>{t.accept}</button>
        <button className="text-button" disabled={busy} onClick={() => setEditing(true)}>{t.editAccept}</button>
        <button className="text-button" disabled={busy} onClick={() => void send("reject")}>{t.reject}</button>
      </div>)}
    {failure && <p role="alert" className="notice failure">{founderError(locale, failure)}</p>}
  </article>;
}

export function KnowledgePanel({ items, locale, conversationPath }: {
  items: Knowledge[]; locale: Locale; conversationPath: string;
}) {
  const t = founderMessages[locale];
  return <details className="founder-details">
    <summary>{t.knowledge}</summary>
    {items.length === 0 ? <p className="field-hint">{t.noKnowledge}</p> :
      <ul className="founder-knowledge">{items.map((item) => <li key={item.id}>
        <p className="field-hint">{t.topic[item.topic]} · {t.nature[item.nature]}</p>
        <h4>{item.title}</h4>
        <p className="founder-plain">{item.content}</p>
        <p className="field-hint">
          {t.origins[item.origin]} · {t.version} {item.version}
          {item.source_conversation_id && item.source_message_id && <> · <Link href={`${conversationPath}?conversation=${item.source_conversation_id}#message-${item.source_message_id}`}>
            {t.recordOrigin}
          </Link></>}
        </p>
        {item.simulated && <p className="field-hint">{locale === "pt-BR" ? "Conhecimento simulado" : "Simulated knowledge"}</p>}
        {item.needs_review && <p className="notice">{t.review}</p>}
      </li>)}</ul>}
  </details>;
}

export function UsagePanel({ locale, usage, load }: { locale: Locale; usage: Usage | null; load: () => void }) {
  const t = founderMessages[locale];
  const usd = new Intl.NumberFormat(locale, {
    style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 6,
  });
  const money = (microusd: number) => usd.format(microusd / 1000000);
  const count = (value: number | null) => value === null ? t.unknown
    : `${new Intl.NumberFormat(locale).format(value)} ${t.tokens}`;

  return <details className="founder-details" onToggle={(event) => { if (event.currentTarget.open) load(); }}>
    <summary>{t.usage}</summary>
    {usage ? <>
      <p className="field-hint">{t.usageEstimate}</p>
      <dl className="founder-usage">
        <dt>{t.usageBusiness}</dt><dd>{usage.business_limit_microusd
          ? `${money(usage.business_microusd)} / ${money(usage.business_limit_microusd)}` : t.noBudget}</dd>
        <dt>{t.usageAccount}</dt><dd>{usage.account_limit_microusd
          ? `${money(usage.account_microusd)} / ${money(usage.account_limit_microusd)}` : t.noBudget}</dd>
      </dl>
      {!usage.runs.length ? <p className="field-hint">{t.noUsage}</p> :
        <ul className="founder-knowledge">{usage.runs.slice(0, 5).map((run) => <li key={run.id}>
          <p>{run.model} · {t.status[run.status]}</p>
          <p className="field-hint">{t.input} {count(run.input_tokens)} · {t.output} {count(run.output_tokens)}</p>
          <p className="field-hint">{t.cache} {count(run.cached_tokens)}</p>
        </li>)}</ul>}
    </> : <p className="field-hint">{t.opening}</p>}
  </details>;
}
