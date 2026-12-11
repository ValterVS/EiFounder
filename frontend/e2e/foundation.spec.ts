import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

import { expect, type Page, test } from "@playwright/test";

const password = "password for local test only";
const mutationHeaders = { "X-EiFounder-Request": "1" };

async function checkWidth(page: Page) {
  await expect.poll(() => page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth,
  )).toBe(0);
}

async function capture(page: Page, viewport: string, screen: string) {
  await page.evaluate(async () => { await document.fonts.ready; });
  await checkWidth(page);
  if (!process.env.PLAYWRIGHT_CAPTURE_DIR) return;
  const folder = join(process.env.PLAYWRIGHT_CAPTURE_DIR, viewport);
  await mkdir(folder, { recursive: true });
  await page.screenshot({ path: join(folder, `${screen}.png`), fullPage: true, animations: "disabled" });
}

async function auth(page: Page, email: string, submit: string, touch: boolean) {
  const registration = submit === "Criar conta";
  const endpoint = registration ? "/api/v1/auth/register" : "/api/v1/auth/login";
  await expect(page).toHaveURL(registration ? /\/register$/ : /\/login$/);
  const submitButton = page.getByRole("button", { name: submit, exact: true });
  const form = page.locator("form").filter({ has: submitButton });
  const emailField = form.getByLabel("E-mail", { exact: true });
  const passwordField = form.getByLabel("Senha", { exact: true });
  await emailField.fill(email);
  await passwordField.fill(password);
  await expect(emailField).toHaveValue(email);
  await expect(passwordField).toHaveValue(password);

  const button = form.getByRole("button", { name: submit, exact: true });
  try {
    const [result] = await Promise.all([
      page.waitForResponse((response) =>
        new URL(response.url()).pathname === endpoint && response.request().method() === "POST",
      { timeout: 10_000 }),
      touch ? button.tap() : button.click(),
    ]);
    expect(result.status()).toBe(registration ? 201 : 200);
  } catch (error) {
    const feedback = await page.getByRole("alert").allTextContents();
    const focus = await page.evaluate(() => document.activeElement?.id || document.activeElement?.tagName);
    throw new Error(`Authentication form failed (focus: ${focus}; feedback: ${feedback.join(" | ") || "none"})`, { cause: error });
  }
}

test("from a public journey to a persistent bilingual workspace", async ({ page }, testInfo) => {
  const viewport = testInfo.project.name;
  const email = `demo+${randomUUID()}@example.com`;
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "O que vamos construir hoje?" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Entrar", exact: true })).toBeInViewport({ ratio: 1 });
  await capture(page, viewport, "landing");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Pular para o conteúdo" })).toBeFocused();

  await page.getByRole("link", { name: /Quero empreender/ }).click();
  await expect(page).toHaveURL(/\/register$/);
  await expect(page.getByText("Descoberta de oportunidade", { exact: false })).toBeVisible();
  await capture(page, viewport, "cadastro");
  await page.getByRole("link", { name: "Entrar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Bom ter você de volta." })).toBeVisible();
  await expect(page.getByText("Descoberta de oportunidade", { exact: false })).toBeVisible();
  await capture(page, viewport, "login");
  await page.getByRole("link", { name: "Criar conta", exact: true }).click();
  await auth(page, email, "Criar conta", viewport.startsWith("mobile"));

  await expect(page).toHaveURL(/\/app\/new$/);
  await expect(page.getByRole("radio", { name: "Descoberta de oportunidade" })).toBeChecked();
  await capture(page, viewport, "criacao");
  await page.getByLabel("Objetivo inicial").fill("Identificar oportunidades no varejo local.");
  await page.getByLabel(/Descrição/).fill("Ideia em fase de descoberta.");
  await page.getByRole("button", { name: "Criar negócio", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Negócio sem nome" })).toBeVisible();
  await expect(page.getByText("Negócio criado.", { exact: true })).toBeVisible();
  await page.getByLabel("Nome do negócio").fill("Projeto Ipê");
  await page.getByRole("button", { name: "Salvar alterações" }).click();
  await expect(page.getByText("Alterações salvas.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Projeto Ipê" })).toBeVisible();
  await checkWidth(page);

  if (viewport.startsWith("mobile")) {
    await page.getByRole("combobox", { name: "Áreas do workspace" }).selectOption("conversation");
    await expect(page.getByRole("heading", { name: "Conversação" })).toBeVisible();
    await checkWidth(page);
  } else {
    await page.getByRole("link", { name: "Conversação" }).click();
    await expect(page.getByRole("heading", { name: "Conversação" })).toBeVisible();
  }

  await page.getByRole("button", { name: "Sair", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.getByRole("link", { name: "Entrar", exact: true }).click();
  await auth(page, email, "Entrar", viewport.startsWith("mobile"));
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole("link", { name: /Retomar último negócio.*Projeto Ipê/ })).toBeVisible();
  await capture(page, viewport, "negocios");
  await page.getByRole("link", { name: /Retomar último negócio.*Projeto Ipê/ }).click();
  await expect(page.getByLabel("Objetivo inicial")).toHaveValue("Identificar oportunidades no varejo local.");
  await capture(page, viewport, "workspace");

  await page.getByLabel("Idioma", { exact: true }).selectOption("en");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Language", { exact: true })).toHaveValue("en");
  await expect(page.getByLabel("Initial objective")).toHaveValue("Identificar oportunidades no varejo local.");
  await page.getByRole("button", { name: "Archive business", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.getByLabel("Initial objective")).toBeEditable();
  await page.getByRole("button", { name: "Archive business", exact: true }).click();
  await dialog.getByRole("button", { name: "Archive business" }).click();
  await expect(page.getByText("Business archived.", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Restore business" })).toBeVisible();
  await page.getByRole("link", { name: "EiFounder · My businesses" }).click();
  await expect(page.getByRole("heading", { name: "Archived" })).toBeVisible();
  await page.getByRole("link", { name: /Projeto Ipê/ }).click();
  await page.getByRole("button", { name: "Restore business" }).click();
  await expect(page.getByText("Business restored.", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Initial objective")).toBeEditable();
  await checkWidth(page);

  await page.getByRole("link", { name: "My account" }).click();
  await expect(page.getByText(email, { exact: true })).toBeVisible();
  await expect(page.getByLabel("Language", { exact: true }).last()).toHaveValue("en");
  await checkWidth(page);
});

test("private routes redirect guests and reject changes from another account", async ({ page, browser, baseURL }) => {
  const credentials = () => ({ email: `demo+${randomUUID()}@example.com`, password });
  await page.goto("/app/new");
  await expect(page).toHaveURL(/\/login$/);
  expect((await page.request.get("/api/v1/businesses")).status()).toBe(401);

  const owner = await page.request.post("/api/v1/auth/register", { headers: mutationHeaders, data: credentials() });
  expect(owner.status()).toBe(201);
  const creation = await page.request.post("/api/v1/businesses", {
    headers: mutationHeaders, data: { journey: "existing", objective: "Privado", name: "Projeto restrito" },
  });
  expect(creation.status()).toBe(201);
  const { id } = await creation.json();
  const path = `/api/v1/businesses/${id}`;
  expect((await page.request.post(`${path}/archive`, { headers: mutationHeaders, data: {} })).ok()).toBeTruthy();

  const isolated = await browser.newContext({ baseURL });
  try {
    const registration = await isolated.request.post("/api/v1/auth/register", {
      headers: mutationHeaders, data: credentials(),
    });
    expect(registration.status()).toBe(201);
    const other = await isolated.newPage();
    await other.goto(`/app/businesses/${id}`);
    await expect(other.getByRole("heading", { name: "Página indisponível" })).toBeVisible();
    await expect(other.getByText("Projeto restrito")).toHaveCount(0);
    expect((await isolated.request.get(path)).status()).toBe(404);
    expect((await isolated.request.patch(path, {
      headers: mutationHeaders, data: { name: "Mudança", objective: "Mudança" },
    })).status()).toBe(404);
    for (const action of ["archive", "restore"]) {
      expect((await isolated.request.post(`${path}/${action}`, { headers: mutationHeaders, data: {} })).status()).toBe(404);
    }
    await other.goto("/app");
    await expect(other.getByRole("heading", { name: "O que você quer desenvolver?" })).toBeVisible();
    await expect(other.getByText("Projeto restrito")).toHaveCount(0);
  } finally {
    await isolated.close();
  }
});
