import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { money } from "@/components/builder/finance";
import { collect } from "@/components/builder/forms";
import { Planning } from "@/components/builder/planning";

describe("Business Builder", () => {
  it("formats authoritative decimal strings without binary rounding", () => {
    expect(money("en", "USD", "12345678901234567890.19")).toBe("$12,345,678,901,234,567,890.19");
    expect(money("en", "USD", "-0.01")).toBe("-$0.01");
    expect(money("pt-BR", "BRL", null)).toBe("Desconhecido");
  });

  it("sends localized decimals as strings and distinguishes blanks from zero", () => {
    const data = new FormData();
    data.set("price", "0,00");
    data.set("cost", "");
    data.set("month", "3");
    expect(collect(data, [
      { name: "price", kind: "decimal", nullable: true },
      { name: "cost", kind: "decimal", nullable: true },
      { name: "month", kind: "number" },
    ])).toEqual({ price: "0.00", cost: null, month: 3 });
  });

  it("keeps source knowledge separate from a business interpretation that needs review", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
      archived: false, definitions: { model: ["problem"] },
      sections: [{
        id: "plan", key: "model.problem", version: 2, body: "Retail interpretation",
        state: "confirmed", source_text: "Fila no atendimento", knowledge_version: 1, source_review: true,
      }],
      records: { segments: [], personas: [], items: [], tasks: [], metrics: [] }, references: {},
    })));
    render(<Planning businessId="b" locale="en" mode="model" />);
    await userEvent.setup().click(await screen.findByText("Problem", { exact: true }));
    expect(screen.getByText("Retail interpretation")).toBeVisible();
    expect(screen.getByText("Fila no atendimento")).toBeVisible();
    expect(screen.getByText("A source changed. Review this record.")).toBeVisible();
  });
});
