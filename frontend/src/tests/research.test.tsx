import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ResearchCatalog } from "@/components/research/catalog";
import { Studies } from "@/components/research/studies";

describe("Research and validation", () => {
  it("shows the same-origin scope before starting any investigation", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn().mockResolvedValue(Response.json({
      archived: false, test_available: false, suggestions: [], investigations: [],
      usage: { business_microusd: 0, account_microusd: 0, business_limit_microusd: 0 },
    }));
    vi.stubGlobal("fetch", fetchMock);
    render(<Studies businessId="b" locale="pt-BR" />);
    await user.type(await screen.findByLabelText("Pergunta", { exact: true }), "Onde investigar?");
    await user.click(screen.getByRole("button", { name: "Revisar escopo" }));
    expect(screen.getByText("Onde investigar?", { exact: true })).toBeVisible();
    expect(screen.getByRole("button", { name: "Iniciar investigação manual" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Executar simulação" })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("compares declared competitors and keeps unknown prices explicit in English", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
      archived: false, competitors: [{ id: "one", name: "Local Shop", kind: "direct", price_status: "unknown" }],
      hypotheses: [], risks: [], experiments: [], sources: [], investigations: [], suggestions: [], evidence: [],
    })));
    render(<ResearchCatalog businessId="b" locale="en" mode="competitors" />);
    const table = await screen.findByRole("table", { name: "Compare competitors" });
    expect(within(table).getByText("Local Shop")).toBeVisible();
    expect(within(table).getByText("Direct")).toBeVisible();
    expect(within(table).getAllByText("Unknown").length).toBeGreaterThan(0);
  });

  it("requires a human confirmation control when editing hypothesis validation", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
      archived: false, competitors: [], hypotheses: [], risks: [], experiments: [],
      sources: [], investigations: [], suggestions: [], evidence: [],
    })));
    render(<ResearchCatalog businessId="b" locale="en" mode="validation" />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Create hypothesis" }));
    const confirm = screen.getByRole("checkbox", { name: /I reviewed the data/ });
    expect(confirm).not.toBeChecked();
    expect(screen.getByLabelText("Validation criteria")).toBeVisible();
  });
});
