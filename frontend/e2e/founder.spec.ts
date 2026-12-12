import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

import { type Page, expect, test } from "@playwright/test";

const headers = { "X-EiFounder-Request": "1" };
const password = "founder e2e fixture password";

test.skip(process.env.PLAYWRIGHT_FOUNDER_TEST_MODE !== "1", "Requires the explicit deterministic provider");

async function fixture(page: Page) {
  const email = `founder+${randomUUID()}@example.com`;
  expect((await page.request.post("/api/v1/auth/register", {
    headers, data: { email, password },
  })).status()).toBe(201);
  const makeBusiness = async (name: string) => {
    const response = await page.request.post("/api/v1/businesses", {
      headers, data: { journey: "discovery", objective: "Entender a retirada local", name },
    });
    expect(response.status()).toBe(201);
    return (await response.json()).id as string;
  };
  const businessId = await makeBusiness("Ateliê do bairro");
  const otherId = await makeBusiness("Projeto independente");
  return { email, businessId, otherId };
}

function tab(businessId: string) {
  return `/app/businesses/${businessId}/conversation`;
}

async function create(page: Page) {
  await page.getByRole("button", { name: "Nova conversa" }).click();
  await expect(page.getByLabel("Sua mensagem")).toBeEnabled();
}

async function submit(page: Page, input: string) {
  const composer = page.getByLabel("Sua mensagem");
  await composer.fill(input);
  await composer.press("Enter");
}

async function checkWidth(page: Page) {
  await page.evaluate(async () => { await document.fonts.ready; });
  await expect.poll(() => page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);
}

test("reviews knowledge and recovers it across conversations", async ({ page, browser, baseURL }, info) => {
  const { email, businessId, otherId } = await fixture(page);
  await page.request.post("/api/v1/auth/logout", { headers, data: {} });
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Bom ter você de volta." })).toBeVisible();
  await page.getByLabel("E-mail", { exact: true }).fill(email);
  await page.getByLabel("Senha", { exact: true }).fill(password);
  await page.getByLabel("Senha", { exact: true }).press("Enter");
  await expect(page).toHaveURL(/\/app$/);
  await page.goto(tab(businessId));
  await expect(page.getByText("Modo de teste simulado", { exact: false })).toBeVisible();
  await create(page);
  const conversationId = new URL(page.url()).searchParams.get("conversation");
  expect(conversationId).toBeTruthy();
  await submit(page, "Os moradores esperam pela retirada de encomendas.");
  await expect(page.getByText("Resposta de teste. Qual é a primeira incerteza?")).toBeVisible();
  await page.getByRole("button", { name: "Editar antes de aceitar" }).click();
  const proposal = page.getByRole("region", { name: "Propostas para o workspace" });
  await proposal.getByLabel("Título").fill("Fila na retirada");
  await proposal.getByRole("button", { name: "Aceitar", exact: true }).click();
  await expect(proposal.getByText("Aceita", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Resposta de teste. Qual é a primeira incerteza?")).toBeVisible();
  await page.getByText("Conhecimento do negócio", { exact: true }).click();
  const knowledge = page.locator("aside").getByRole("heading", { name: "Fila na retirada" });
  await expect(knowledge).toBeVisible();
  await checkWidth(page);

  if (process.env.PLAYWRIGHT_CAPTURE_DIR) {
    const directory = join(process.env.PLAYWRIGHT_CAPTURE_DIR, info.project.name);
    await mkdir(directory, { recursive: true });
    await page.screenshot({ path: join(directory, "conversacao-conhecimento.png"), fullPage: true });
  }

  await create(page);
  await expect(knowledge).toBeVisible();
  await expect(page.getByText("Resposta de teste.", { exact: false })).toHaveCount(0);
  await page.getByRole("button", { name: "Renomear conversa" }).click();
  await page.getByLabel("Título", { exact: true }).fill("Segunda conversa");
  await page.getByRole("button", { name: "Salvar", exact: true }).click();
  await expect(page.getByRole("combobox", { name: "Conversas" }).locator("option:checked"))
    .toHaveText("Segunda conversa");

  const resource = `/api/v1/businesses/${businessId}/founder/conversations/${conversationId}`;
  expect((await page.request.get(resource.replace(businessId, otherId))).status()).toBe(404);
  const outsider = await browser.newContext({ baseURL });
  try {
    expect((await outsider.request.get(resource)).status()).toBe(401);
    expect((await outsider.request.post("/api/v1/auth/register", {
      headers, data: { email: `founder+${randomUUID()}@example.com`, password },
    })).status()).toBe(201);
    expect((await outsider.request.get(resource)).status()).toBe(404);
  } finally {
    await outsider.close();
  }
});

test("streams through the same origin and preserves cancelled and failed turns", async ({ page }, info) => {
  const { businessId } = await fixture(page);
  await page.goto(tab(businessId));
  await create(page);
  await submit(page, "[test:pause]");
  await expect(page.getByText("Resposta de teste.", { exact: true })).toBeVisible();
  const stop = page.getByRole("button", { name: "Interromper geração" });
  await expect(stop).toBeVisible();
  if (process.env.PLAYWRIGHT_CAPTURE_DIR) {
    const directory = join(process.env.PLAYWRIGHT_CAPTURE_DIR, info.project.name);
    await mkdir(directory, { recursive: true });
    await page.screenshot({ path: join(directory, "conversacao-streaming.png"), fullPage: true });
  }
  await stop.click();
  await expect(page.getByText("Interrompida", { exact: true })).toBeVisible();
  await submit(page, "[test:failure]");
  await expect(page.locator("#main").getByRole("alert")).toContainText("Sua mensagem foi preservada");
  await expect(page.getByText("Falhou", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Tentar novamente" }).click();
  await expect(page.getByText("Falhou", { exact: true })).toHaveCount(2);
  await expect(page.getByText("[test:failure]", { exact: true })).toHaveCount(1);
  await page.getByText("Voz", { exact: true }).click();
  await expect(page.getByText("Voz indisponível neste ambiente.")).toBeVisible();
  await checkWidth(page);
});
