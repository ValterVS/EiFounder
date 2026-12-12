import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { FounderChat } from "@/components/founder/chat";
import { FounderMarkdown } from "@/components/founder/markdown";
import { ProposalReview } from "@/components/founder/review";
import { readTurn, type Proposal, type TurnEvent } from "@/lib/founder";

const example: Proposal = {
  id: "proposal", topic: "problem", nature: "declared", title: "Filas",
  content: "A espera atrasa a retirada", status: "pending", source_message_id: "source",
  target_id: null, target_version: null, result_id: null,
};

describe("Founder Intelligence", () => {
  it("renders code and safe links without executing markup or loading images", () => {
    render(<FounderMarkdown content={[
      "<img src=x onerror=alert(1)>",
      "[unsafe](javascript:alert%281%29) [safe](https://example.com/path)",
      "![pixel](https://example.com/track.png)",
      "```text\nlinha de código\n```",
    ].join("\n\n")} />);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "unsafe" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "safe" })).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("linha de código").tagName).toBe("CODE");
  });

  it("emits progressive frames before completion and handles a split frame", async () => {
    const encoder = new TextEncoder();
    let stream!: ReadableStreamDefaultController<Uint8Array>;
    const body = new ReadableStream<Uint8Array>({ start(controller) { stream = controller; } });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(body, {
      headers: { "Content-Type": "application/x-ndjson" },
    })));
    const received: TurnEvent[] = [];
    const local = new AbortController();
    const reading = readTurn("/test", { request_id: "safe-id", content: "Ideia" }, local.signal,
      (event) => received.push(event));
    stream.enqueue(encoder.encode('{"event":"delta","cont'));
    stream.enqueue(encoder.encode('ent":"Primeira parte"}\n'));
    await vi.waitFor(() => expect(received).toEqual([{ event: "delta", content: "Primeira parte" }]));
    stream.enqueue(encoder.encode('{"event":"done","status":"completed","code":null}\n'));
    await reading;
    expect(received.at(-1)?.event).toBe("done");
  });

  it("rejects a stream that closes without a terminal frame", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"event":"heartbeat"}\n', {
      headers: { "Content-Type": "application/x-ndjson" },
    })));
    await expect(readTurn("/test", { request_id: "id", content: "Ideia" },
      new AbortController().signal, vi.fn())).rejects.toMatchObject({ code: "generation_interrupted" });
  });

  it("lets the user edit proposed knowledge before approving the typed payload", async () => {
    const user = userEvent.setup();
    const accepted = { ...example, status: "accepted", result_id: "record" };
    const fetchMock = vi.fn().mockResolvedValue(Response.json(accepted));
    vi.stubGlobal("fetch", fetchMock);
    const reviewed = vi.fn();
    render(<ProposalReview item={example} locale="pt-BR" path="/test" disabled={false} reviewed={reviewed} />);
    await user.click(screen.getByRole("button", { name: "Editar antes de aceitar" }));
    await user.clear(screen.getByLabelText("Título"));
    await user.type(screen.getByLabelText("Título"), "Novo título");
    await user.click(screen.getByRole("button", { name: "Aceitar" }));
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({
      action: "accept", edited: { title: "Novo título", topic: "problem", nature: "declared" },
    });
    expect(reviewed).toHaveBeenCalledWith(accepted);
  });

  it("renders unavailable text and voice states in English with no composer or microphone", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(url.endsWith("/status") ? {
      text: "disabled", voice: "safety_blocked", archived: false, message_limit: 4000,
    } : [])));
    render(<FounderChat businessId="business" locale="en" />);
    expect(await screen.findByText(/Text generation is unavailable/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByText("Voice", { exact: true }));
    expect(screen.getByText(/Voice is blocked/)).toBeVisible();
    expect(screen.queryByLabelText("Your message")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /microphone/i })).not.toBeInTheDocument();
  });
});
