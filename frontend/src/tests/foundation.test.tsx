import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import BusinessesPage from "@/app/app/page";
import { AuthForm } from "@/components/auth-form";
import { BusinessForm } from "@/components/business-form";
import { Language } from "@/components/preferences";
import { messages } from "@/lib/messages";
import { readApi } from "@/lib/server";

const router = vi.hoisted(() => ({ refresh: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, redirect: vi.fn() }));
vi.mock("@/lib/server", () => ({ getLocale: async () => "pt-BR", readApi: vi.fn() }));

const pt = messages["pt-BR"];
const en = messages.en;

describe("Foundation screens", () => {
  it("does not enable credential fields or native submission in the server-rendered form", () => {
    const html = document.createElement("div");
    html.innerHTML = renderToString(<AuthForm locale="pt-BR" registration hasJourney />);
    expect(html.querySelector("form")).toHaveAttribute("method", "post");
    expect(html.querySelector("input[type=password]")).toBeDisabled();
    expect(html.querySelector("button")).toBeDisabled();
  });

  it("focuses the missing email and localizes registration validation", async () => {
    const user = userEvent.setup();
    render(<AuthForm locale="pt-BR" registration hasJourney={false} />);
    await user.click(screen.getByRole("button", { name: pt.register }));
    expect(screen.getByRole("alert")).toHaveTextContent(pt.validationEmail);
    expect(screen.getByLabelText(pt.email)).toHaveFocus();
    await user.type(screen.getByLabelText(pt.email), "founder@example.com");
    await user.type(screen.getByLabelText(pt.password), "short");
    await user.click(screen.getByRole("button", { name: pt.register }));
    expect(screen.getByRole("alert")).toHaveTextContent(pt.validationPassword);
    expect(screen.getByLabelText(pt.password)).toHaveFocus();
  });

  it("shows a localized login failure and re-enables submission", async () => {
    const user = userEvent.setup();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      Response.json({ detail: "invalid_credentials" }, { status: 401 }),
    ));
    render(<AuthForm locale="en" registration={false} hasJourney={false} />);
    await user.type(screen.getByLabelText(en.email), "founder@example.com");
    await user.type(screen.getByLabelText(en.password), "incorrect");
    await user.click(screen.getByRole("button", { name: en.login }));
    expect(await screen.findByRole("alert")).toHaveTextContent(en.errors.invalid_credentials);
    expect(screen.getByRole("button", { name: en.login })).toBeEnabled();
  });

  it("retains the selected journey, validates the objective, and allows a provisional name", async () => {
    const user = userEvent.setup();
    const api = vi.fn().mockResolvedValue(Response.json({ id: "generated-id" }, { status: 201 }));
    vi.stubGlobal("fetch", api);
    render(<BusinessForm locale="pt-BR" initialJourney="discovery" />);
    expect(screen.getByRole("radio", { name: pt.journeys.discovery.short })).toBeChecked();
    await user.click(screen.getByRole("button", { name: pt.create }));
    expect(screen.getByRole("alert")).toHaveTextContent(pt.validationObjective);
    expect(screen.getByLabelText(pt.objective)).toHaveFocus();
    expect(api).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText(pt.objective), "Investigar opções");
    await user.click(screen.getByRole("button", { name: pt.create }));
    const [path, options] = api.mock.calls[0];
    expect(path).toBe("/api/v1/businesses");
    expect(JSON.parse(options.body)).toMatchObject({ name: null, journey: "discovery" });
    expect(router.replace).toHaveBeenCalledWith("/app/businesses/generated-id?created=1");
  });

  it("persists the locale on the account before refreshing navigation", async () => {
    const user = userEvent.setup();
    const api = vi.fn().mockResolvedValue(Response.json({ locale: "en" }));
    vi.stubGlobal("fetch", api);
    render(<Language locale="pt-BR" signedIn />);
    await user.selectOptions(screen.getByRole("combobox", { name: pt.language }), "en");
    expect(api).toHaveBeenCalledWith("/api/v1/auth/preferences", expect.objectContaining({
      method: "PATCH",
      body: JSON.stringify({ locale: "en" }),
    }));
    expect(document.cookie).toContain("eifounder_locale=en");
    expect(router.refresh).toHaveBeenCalledOnce();
  });

  it("offers a creation link when the business list is empty", async () => {
    vi.mocked(readApi).mockResolvedValue({ ok: true, data: { businesses: [], resume_id: null } });
    render(await BusinessesPage());
    expect(screen.getByRole("heading", { name: pt.noBusinesses })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: pt.firstBusiness })).toHaveAttribute("href", "/app/new");
  });

  it("shows service failures distinctly from the empty state", async () => {
    vi.mocked(readApi).mockResolvedValue({ ok: false, status: 503 });
    render(await BusinessesPage());
    expect(screen.getByRole("alert")).toHaveTextContent(pt.errors.unavailable);
    expect(screen.queryByRole("heading", { name: pt.noBusinesses })).not.toBeInTheDocument();
  });
});
