import { RequestError } from "./browser";

export type Topic = "problem" | "audience" | "value" | "objective" | "resource" |
  "constraint" | "hypothesis" | "decision" | "risk" | "question" | "opportunity";
export type Nature = "declared" | "inference" | "suggestion" | "unvalidated" | "decision" | "unknown" | "external" | "calculation" | "estimate";
export type RunStatus = "running" | "completed" | "failed" | "interrupted";
export type Conversation = { id: string; title: string; created_at: string; updated_at: string };
export type Message = {
  id: string; role: "user" | "assistant"; content: string; origin: "text" | "voice";
  status: RunStatus; position: number; generation_id: string | null; created_at: string;
};
export type KnowledgeFields = { topic: Topic; nature: Nature; title: string; content: string };
export type Proposal = KnowledgeFields & {
  id: string; status: "pending" | "accepted" | "rejected"; source_message_id: string;
  target_id: string | null; target_version: number | null; result_id: string | null; evidence_ids?: string[];
};
export type Knowledge = KnowledgeFields & {
  simulated?: boolean;
  id: string; version: number; origin: "user_declared" | "user_edited" | "model_proposed";
  needs_review: boolean; source_message_id: string | null; source_conversation_id: string | null;
};
export type History = { messages: Message[]; proposals: Proposal[]; has_previous: boolean };
export type Capability = {
  text: "disabled" | "test" | "openai";
  voice: "disabled" | "safety_blocked";
  archived: boolean;
  message_limit: number;
};
export type Usage = {
  business_microusd: number; account_microusd: number;
  business_limit_microusd: number; account_limit_microusd: number;
  runs: Array<{
    id: string; model: string; status: RunStatus; mode: "openai" | "test";
    input_tokens: number | null; output_tokens: number | null; cached_tokens: number | null;
    reserved_microusd: number; estimated_microusd: number | null;
  }>;
};

export type Turn = { request_id: string; content: string } | { request_id: string; retry_of: string };
export type TurnEvent =
  | { event: "start"; generation_id: string; user_message_id: string; assistant_message_id: string;
      status: RunStatus; replayed: boolean }
  | { event: "delta"; content: string }
  | { event: "done" | "error"; status: RunStatus; code: string | null }
  | { event: "replay"; status: RunStatus }
  | { event: "heartbeat" };

export async function loadFounder<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    cache: "no-store", redirect: "error", signal: signal ?? AbortSignal.timeout(15000),
  });
  if (!response.ok) await throwResponse(response);
  return await response.json() as T;
}

async function throwResponse(response: Response): Promise<never> {
  const data = await response.json().catch(() => ({}));
  throw new RequestError(typeof data.detail === "string" ? data.detail : "unavailable");
}

export async function readTurn(
  path: string, turn: Turn, signal: AbortSignal, receive: (event: TurnEvent) => void,
) {
  const response = await fetch(`/api/v1${path}/turns`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-EiFounder-Request": "1" },
    body: JSON.stringify(turn), cache: "no-store", redirect: "error",
    signal: AbortSignal.any([signal, AbortSignal.timeout(140000)]),
  });
  if (!response.ok) await throwResponse(response);
  const reader = response.body?.getReader();
  if (!reader || !response.headers.get("content-type")?.includes("application/x-ndjson")) {
    throw new RequestError("generation_interrupted");
  }
  const decoder = new TextDecoder();
  let buffer = "";
  let terminal = false;
  try {
    while (!terminal) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      if (buffer.length > 512 * 1024) throw new RequestError("generation_interrupted");
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (!line) continue;
        const event = JSON.parse(line) as TurnEvent;
        receive(event);
        terminal = ["done", "error", "replay"].includes(event.event);
      }
    }
    if (!terminal) throw new RequestError("generation_interrupted");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
