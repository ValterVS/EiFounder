"use client";

import { ArrowUp, Pencil, Plus, Square } from "lucide-react";
import Link from "next/link";
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";
import {
  type Capability, type Conversation, type History, type Knowledge, type Message,
  type Proposal, type Turn, type Usage, loadFounder, readTurn,
} from "@/lib/founder";
import { founderError, founderMessages } from "@/lib/founder-messages";
import { errorCode } from "../preferences";
import { researchCopy } from "../research/copy";
import { FounderMarkdown } from "./markdown";
import { KnowledgePanel, ProposalReview, UsagePanel } from "./review";

const emptyHistory: History = { messages: [], proposals: [], has_previous: false };

type LiveTurn = {
  generationId: string; assistantId: string; userId: string; prompt: string;
  response: string; replayed: boolean;
};

function ChatMessage({ message, locale, researchPath }: { message: Pick<Message, "id" | "role" | "status" | "content">; locale: Locale; researchPath?: string }) {
  const t = founderMessages[locale];
  return <article id={`message-${message.id}`} className={`founder-message founder-${message.role}`}>
    <header>
      <strong>{t[message.role]}</strong>
      {message.status !== "completed" && <span>{t.status[message.status]}</span>}
    </header>
    {message.role === "assistant" ? <FounderMarkdown content={message.content} />
      : <p className="founder-plain">{message.content}</p>}
    {researchPath && message.status === "completed" && <Link className="text-button" href={`${researchPath}?message=${message.id}`}>
      {researchCopy[locale].investigate}
    </Link>}
  </article>;
}

export function FounderChat({ businessId, locale, initialConversationId, initialPrompt }: {
  businessId: string; locale: Locale; initialConversationId?: string; initialPrompt?: string;
}) {
  const t = founderMessages[locale];
  const path = `/businesses/${businessId}/founder`;
  const conversationPath = `/app/businesses/${businessId}/conversation`;
  const [capability, setCapability] = useState<Capability>();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string>();
  const [history, setHistory] = useState(emptyHistory);
  const [knowledge, setKnowledge] = useState<Knowledge[]>([]);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [draft, setDraft] = useState(initialPrompt ?? "");
  const [busy, setBusy] = useState(false);
  const [changeBusy, setChangeBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [historyBusy, setHistoryBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [live, setLive] = useState<LiveTurn>();
  const [boot, setBoot] = useState(0);
  const active = conversations.find((item) => item.id === activeId);
  const activePath = activeId ? `${path}/conversations/${activeId}` : "";
  const controller = useRef<AbortController | null>(null);
  const uncertain = useRef<Turn | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const currentRun = live?.generationId ?? history.messages.findLast(
    (message) => message.status === "running",
  )?.generation_id;
  const allowText = capability?.text !== "disabled" && !capability?.archived;
  const lastMessage = history.messages.at(-1);

  useEffect(() => {
    const request = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(15000)]);
    void Promise.all([
      loadFounder<Capability>(`${path}/status`, signal),
      loadFounder<Conversation[]>(`${path}/conversations`, signal),
      loadFounder<Knowledge[]>(`${path}/knowledge`, signal),
    ]).then(([config, items, records]) => {
      if (request.signal.aborted) return;
      setCapability(config);
      setConversations(items);
      setKnowledge(records);
      setActiveId(items.find((item) => item.id === initialConversationId)?.id ?? items[0]?.id);
    }).catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [path, initialConversationId, boot]);

  useEffect(() => () => controller.current?.abort(), []);

  useEffect(() => {
    if (!activePath) return;
    const request = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(15000)]);
    void loadFounder<History>(activePath, signal).then((data) => {
      if (!request.signal.aborted) setHistory(data);
    }).catch((error) => { if (!request.signal.aborted) setFailure(errorCode(error)); });
    return () => request.abort();
  }, [activePath]);

  useEffect(() => {
    if (busy || !activePath || !currentRun) return;
    const request = new AbortController();
    let polling = false;
    const interval = window.setInterval(() => {
      if (polling) return;
      polling = true;
      void loadFounder<History>(activePath, AbortSignal.any([
        request.signal, AbortSignal.timeout(6000),
      ])).then((data) => {
        if (!request.signal.aborted) setHistory(data);
      }).catch((error) => {
        if (!request.signal.aborted) setFailure(errorCode(error));
      }).finally(() => { polling = false; });
    }, 1500);
    return () => { request.abort(); window.clearInterval(interval); };
  }, [activePath, busy, currentRun]);

  useEffect(() => {
    if (stick.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [history, live]);

  function choose(id: string) {
    if (busy) return;
    setFailure("");
    setHistory(emptyHistory);
    setLive(undefined);
    setDraft(initialPrompt ?? "");
    setEditing(false);
    uncertain.current = null;
    stick.current = true;
    setActiveId(id);
    window.history.replaceState(null, "", `${conversationPath}?conversation=${id}`);
  }

  async function newConversation() {
    if (changeBusy || busy) return;
    setChangeBusy(true);
    setFailure("");
    try {
      const item = await mutate<Conversation>(`${path}/conversations`, "POST", { title: t.defaultTitle });
      setConversations((items) => [item, ...items]);
      choose(item.id);
    } catch (error) {
      setFailure(errorCode(error));
    } finally {
      setChangeBusy(false);
    }
  }

  async function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (changeBusy || !activePath) return;
    setChangeBusy(true);
    setFailure("");
    try {
      const title = String(new FormData(event.currentTarget).get("title"));
      const updated = await mutate<Conversation>(activePath, "PATCH", { title });
      setConversations((items) => items.map((item) => item.id === updated.id ? updated : item));
      setEditing(false);
    } catch (error) {
      setFailure(errorCode(error));
    } finally {
      setChangeBusy(false);
    }
  }

  async function priorMessages() {
    const first = history.messages[0];
    if (!first || historyBusy) return;
    setHistoryBusy(true);
    stick.current = false;
    try {
      const older = await loadFounder<History>(`${activePath}?before=${first.position}`);
      setHistory((current) => ({
        messages: [...older.messages, ...current.messages],
        proposals: [...older.proposals, ...current.proposals], has_previous: older.has_previous,
      }));
    } catch (error) {
      setFailure(errorCode(error));
    } finally {
      setHistoryBusy(false);
    }
  }

  async function send(turn: Turn) {
    if (controller.current || !activePath || currentRun || !allowText) return;
    const request = new AbortController();
    controller.current = request;
    uncertain.current = turn;
    setBusy(true);
    setFailure("");
    stick.current = true;
    try {
      await readTurn(activePath, turn, request.signal, (event) => {
        if (event.event === "start") {
          uncertain.current = null;
          setDraft("");
          setLive({
            generationId: event.generation_id, assistantId: event.assistant_message_id,
            userId: event.user_message_id, prompt: "content" in turn ? turn.content : "",
            response: "", replayed: event.replayed,
          });
        } else if (event.event === "delta") {
          setLive((current) => current && { ...current, response: current.response + event.content });
        } else if (event.event === "error") {
          setFailure(event.code ?? "provider_failed");
        }
      });
    } catch (error) {
      setFailure(request.signal.aborted ? "generation_interrupted" : errorCode(error));
    } finally {
      try {
        setHistory(await loadFounder<History>(activePath));
      } catch (error) {
        setFailure(errorCode(error));
      }
      setLive(undefined);
      setBusy(false);
      controller.current = null;
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = draft.trim();
    if (!content || Array.from(content).length > (capability?.message_limit ?? 4000)) return;
    const replay = uncertain.current;
    void send(replay && "content" in replay && replay.content === content
      ? replay : { request_id: crypto.randomUUID(), content });
  }

  function composeKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  async function cancel() {
    if (!activePath) return;
    if (!currentRun) {
      controller.current?.abort();
      return;
    }
    try {
      await mutate<void>(`${activePath}/generations/${currentRun}/cancel`, "POST");
    } catch (error) {
      setFailure(errorCode(error));
    }
  }

  async function reviewed(updated: Proposal) {
    setHistory((current) => ({
      ...current, proposals: current.proposals.map((proposal) => proposal.id === updated.id ? updated : proposal),
    }));
    try {
      setKnowledge(await loadFounder<Knowledge[]>(`${path}/knowledge`));
    } catch (error) {
      setFailure(errorCode(error));
    }
  }

  async function loadUsage() {
    try {
      setUsage(await loadFounder<Usage>(`${path}/usage`));
    } catch (error) {
      setFailure(errorCode(error));
    }
  }

  if (!capability) return failure
    ? <><p role="alert" className="notice failure">{founderError(locale, failure)}</p>
      <button className="text-button" onClick={() => { setFailure(""); setBoot((attempt) => attempt + 1); }}>{t.retry}</button></>
    : <p role="status" className="field-hint">{t.opening}</p>;

  return <div className="founder-layout">
    <div className="founder-chat">
      {capability.archived && <p className="notice">{founderError(locale, "business_archived")}</p>}
      {capability.text === "test" && <p className="notice">{t.simulated}</p>}
      {capability.text === "disabled" && <p className="notice">{t.textDisabled}</p>}
      {capability.text === "openai" && <p className="field-hint">{t.externalText}</p>}
      <div className="founder-toolbar">
        {active && <label className="field founder-picker">{t.conversations}
          <select value={active.id} disabled={busy || historyBusy} onChange={(event) => choose(event.target.value)}>
            {conversations.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </label>}
        {!capability.archived && <div className="founder-buttons">
          <button className="button button-outline button-small" type="button" disabled={busy || changeBusy}
            onClick={() => void newConversation()}><Plus size={16} aria-hidden="true" />{t.newConversation}</button>
          {active && <button className="text-button" type="button" disabled={busy || changeBusy}
            onClick={() => setEditing(!editing)}><Pencil size={15} aria-hidden="true" />{t.editTitle}</button>}
        </div>}
      </div>
      {editing && active && <form method="post" className="fields founder-rename" onSubmit={rename}>
        <label className="field">{t.title}<input name="title" required maxLength={120} defaultValue={active.title} /></label>
        <div className="founder-buttons">
          <button className="button button-primary button-small" disabled={changeBusy}>{t.save}</button>
          <button className="text-button" type="button" onClick={() => setEditing(false)}>{t.cancelEdit}</button>
        </div>
      </form>}
      {failure && <p role="alert" className="notice failure">{founderError(locale, failure)}</p>}
      {!active ? <p className="founder-empty">{t.noConversation}</p> : <>
        {history.has_previous && <button className="text-button" onClick={() => void priorMessages()} disabled={historyBusy || busy}>{t.older}</button>}
        <div className="founder-log" ref={log} role="log" aria-live="off" aria-label={t.conversations}
          onScroll={(event) => {
            const target = event.currentTarget;
            stick.current = target.scrollHeight - target.scrollTop - target.clientHeight < 48;
          }}>
          {history.messages.length === 0 && !live && <p className="founder-empty">{t.noMessages}</p>}
          {history.messages.map((message) => <ChatMessage key={message.id} message={message} locale={locale} researchPath={`/app/businesses/${businessId}/market`} />)}
          {live && !live.replayed && <>
            {live.prompt && <ChatMessage locale={locale} message={{
              id: live.userId, role: "user", content: live.prompt, status: "completed",
            }} />}
            <ChatMessage locale={locale} message={{
              id: live.assistantId, role: "assistant", content: live.response, status: "running",
            }} />
          </>}
        </div>
        {(busy || currentRun) && <p className="field-hint" role="status">{t.composing}</p>}
        {(busy || currentRun) ? <button className="button button-outline button-small" onClick={() => void cancel()}>
          <Square size={15} aria-hidden="true" />{t.cancel}
        </button> : allowText && lastMessage?.generation_id &&
          (lastMessage.status === "failed" || lastMessage.status === "interrupted") &&
          <button className="text-button" onClick={() => void send({
            request_id: crypto.randomUUID(), retry_of: lastMessage.generation_id!,
          })}>{t.retry}</button>}
        {allowText && <form method="post" className="founder-composer field" onSubmit={submit}>
          <label htmlFor="founder-message">{t.compose}</label>
          <textarea id="founder-message" name="message" rows={3} value={draft}
            maxLength={capability.message_limit} onChange={(event) => setDraft(event.target.value)}
            onKeyDown={composeKey} disabled={busy || !!currentRun} />
          <button className="button button-primary button-small" disabled={!draft.trim() || busy || !!currentRun}>
            {t.send}<ArrowUp size={17} aria-hidden="true" />
          </button>
        </form>}
        {history.proposals.length > 0 && <section className="founder-proposals" aria-label={t.proposals}>
          <h3>{t.proposals}</h3>
          {history.proposals.map((item) => <ProposalReview key={item.id} item={item} locale={locale}
            path={path} researchPath={`/app/businesses/${businessId}/market`} disabled={capability.archived} reviewed={(updated) => void reviewed(updated)} />)}
        </section>}
      </>}
    </div>
    <aside className="founder-context">
      <KnowledgePanel items={knowledge} locale={locale} conversationPath={conversationPath} />
      <UsagePanel locale={locale} usage={usage} load={() => void loadUsage()} />
      <details className="founder-details"><summary>{t.voice}</summary>
        <p className="field-hint">{capability.voice === "disabled" ? t.voiceDisabled : t.voiceBlocked}</p>
      </details>
    </aside>
  </div>;
}
