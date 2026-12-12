import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

const headers = { "X-EiFounder-Request": "1" };
test.skip(process.env.PLAYWRIGHT_RESEARCH_TEST_MODE !== "1", "Requires the explicit research simulation");

async function owner(page: Page) {
  const signup = await page.request.post("/api/v1/auth/register", {
    headers, data: { email: `research+${randomUUID()}@example.com`, password: "research fixture passphrase" },
  });
  expect(signup.status()).toBe(201);
  const business = await page.request.post("/api/v1/businesses", {
    headers, data: { name: "Ateliê do mercado", objective: "Investigar a retirada", journey: "idea" },
  });
  expect(business.status()).toBe(201);
  return (await business.json()).id as string;
}

async function capture(page: Page, viewport: string, name: string) {
  await page.evaluate(async () => { await document.fonts.ready; });
  await expect.poll(() => page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);
  if (process.env.PLAYWRIGHT_CAPTURE_DIR) {
    const directory = join(process.env.PLAYWRIGHT_CAPTURE_DIR, viewport);
    await mkdir(directory, { recursive: true });
    await page.screenshot({ path: join(directory, `${name}.png`), fullPage: true });
  }
}

const bySummary = (page: Page, name: string) => page.locator("summary").getByText(name, { exact: true });

async function scope(page: Page, question: string, mode: "manual" | "test") {
  await page.getByLabel("Pergunta", { exact: true }).fill(question);
  await page.getByRole("button", { name: "Revisar escopo" }).click();
  await page.getByRole("button", { name: mode === "manual" ? "Iniciar investigação manual" : "Executar simulação" }).click();
  await expect(page.getByRole("heading", { name: question })).toBeVisible();
}

test("records traced evidence, competitors, a hypothesis, experiment and risk", async ({ page }, info) => {
  const id = await owner(page);
  const workspace = `/app/businesses/${id}`;
  await page.goto(workspace + "/market");
  await expect(page.getByText(/A busca real aguarda/)).toBeVisible();
  await scope(page, "Como reduzir a espera na retirada?", "manual");
  const study = page.locator("section.research-section").filter({
    has: page.getByRole("heading", { name: "Como reduzir a espera na retirada?" }),
  });

  await bySummary(page, "Adicionar fonte").click();
  const sourceForm = study.locator("form").filter({ has: page.getByLabel("URL", { exact: true }) });
  await sourceForm.getByLabel("URL", { exact: true }).fill("https://example.com/field-report");
  await sourceForm.getByLabel("Título", { exact: true }).fill("Observação de campo");
  await sourceForm.getByRole("button", { name: "Salvar", exact: true }).click();
  await expect(study.getByRole("link", { name: "Observação de campo" })).toBeVisible();
  await bySummary(page, "Adicionar fonte").click();

  await bySummary(page, "Registrar evidência").click();
  const evidenceForm = study.locator("form").filter({ has: page.getByLabel("Afirmação", { exact: true }) });
  await evidenceForm.getByLabel("Afirmação", { exact: true }).fill("A fila cresce antes das 18h.");
  await evidenceForm.getByLabel("Relação", { exact: true }).selectOption("supports");
  await evidenceForm.getByRole("checkbox", { name: "Observação de campo" }).check();
  await evidenceForm.getByRole("button", { name: "Salvar", exact: true }).click();
  await expect(study.getByText("A fila cresce antes das 18h.", { exact: true })).toBeVisible();
  await bySummary(page, "Registrar evidência").click();
  await bySummary(page, "Revisão de qualidade e limitações").click();
  await study.getByLabel("Notas da revisão").fill("Observação local em um único dia.");
  await study.getByRole("button", { name: "Aceitar evidência" }).click();
  await expect(study.getByText(/Revisada · Observação local/)).toBeVisible();
  await bySummary(page, "Concluir investigação").click();
  const finish = study.locator("form").filter({
    has: page.getByRole("button", { name: "Concluir investigação", exact: true }),
  });
  await finish.getByLabel("Conclusão", { exact: true }).fill("Investigar horários alternativos.");
  await finish.getByLabel("Limitações", { exact: true }).fill("Um dia observado.");
  await finish.getByRole("button", { name: "Concluir investigação", exact: true }).click();
  await expect(study.getByText("Manual · Concluída", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Investigar horários alternativos.", { exact: true })).toBeVisible();
  await capture(page, info.project.name, "pesquisa-manual");

  await page.goto(workspace + "/competitors");
  await page.getByRole("button", { name: "Adicionar concorrente" }).click();
  const competitorForm = page.locator("form").filter({ has: page.getByLabel("Nome", { exact: true }) });
  await competitorForm.getByLabel("Nome", { exact: true }).fill("Guichê do bairro");
  await competitorForm.getByLabel("Tipo", { exact: true }).selectOption("substitute");
  await competitorForm.getByLabel("Produto ou serviço").fill("Retirada com agendamento");
  await competitorForm.getByRole("button", { name: "Salvar" }).click();
  await expect(page.getByRole("table", { name: "Comparar concorrentes" })).toContainText("Guichê do bairro");
  await capture(page, info.project.name, "concorrentes");

  await page.goto(workspace + "/validation");
  await page.getByRole("button", { name: "Criar hipótese" }).click();
  const hypothesisForm = page.locator("form").filter({ has: page.getByLabel("Afirmação", { exact: true }) });
  await hypothesisForm.getByLabel("Afirmação", { exact: true }).fill("O fim da tarde concentra a fila.");
  await hypothesisForm.getByLabel("Critério de validação").fill("Observar dois dias úteis no mesmo horário.");
  await hypothesisForm.getByRole("button", { name: "Salvar" }).click();
  await expect(page.getByRole("heading", { name: "O fim da tarde concentra a fila." })).toBeVisible();
  await capture(page, info.project.name, "hipoteses");
  await page.getByRole("button", { name: "Experimentos", exact: true }).click();
  await page.getByRole("button", { name: "Criar experimento" }).click();
  const experimentForm = page.locator("form").filter({ has: page.getByLabel("Objetivo", { exact: true }) });
  await experimentForm.getByLabel("Objetivo", { exact: true }).fill("Entrevistar clientes na retirada.");
  await experimentForm.getByLabel("Metodologia ou premissas").fill("Comparar dois horários.");
  await experimentForm.getByRole("button", { name: "Salvar" }).click();
  await expect(page.getByRole("heading", { name: "Entrevistar clientes na retirada." })).toBeVisible();
  await capture(page, info.project.name, "experimentos");
  await page.getByRole("button", { name: "Riscos", exact: true }).click();
  await page.getByRole("button", { name: "Registrar risco" }).click();
  const riskForm = page.locator("form").filter({ has: page.getByLabel("Afirmação", { exact: true }) });
  await riskForm.getByLabel("Afirmação", { exact: true }).fill("A amostra pode omitir outros horários.");
  await riskForm.getByLabel("Mitigação").fill("Observar manhã e tarde.");
  await riskForm.getByRole("button", { name: "Salvar" }).click();
  await expect(page.getByRole("heading", { name: "A amostra pode omitir outros horários." })).toBeVisible();
  await capture(page, info.project.name, "riscos");
});

test("labels simulation, preserves contradictory evidence and starts research from a conversation", async ({ page, browser, baseURL }, info) => {
  const id = await owner(page);
  const workspace = `/app/businesses/${id}`;
  const api = `/api/v1/businesses/${id}`;
  await page.goto(workspace + "/market");
  await scope(page, "Onde testar preços?", "test");
  await expect(page.getByText("Simulada · Concluída", { exact: true })).toBeVisible();
  await expect(page.getByText(/Há afirmações de apoio e de oposição/)).toBeVisible();
  await capture(page, info.project.name, "pesquisa-simulada");
  const records = await (await page.request.get(api + "/research")).json();
  const result = api + "/research/investigations/" + records.investigations[0].id;

  const outsider = await browser.newContext({ baseURL });
  try {
    expect((await outsider.request.get(result)).status()).toBe(401);
    expect((await outsider.request.post("/api/v1/auth/register", {
      headers, data: { email: `outsider+${randomUUID()}@example.com`, password: "research fixture passphrase" },
    })).status()).toBe(201);
    expect((await outsider.request.get(result)).status()).toBe(404);
  } finally {
    await outsider.close();
  }
  const chat = await page.request.post(api + "/founder/conversations", { headers, data: { title: "Próxima dúvida" } });
  const chatId = (await chat.json()).id;
  const turn = await page.request.post(api + `/founder/conversations/${chatId}/turns`, {
    headers, data: { request_id: randomUUID(), content: "Que horários os clientes preferem?" },
  });
  expect(turn.status()).toBe(200);
  await page.goto(workspace + `/conversation?conversation=${chatId}`);
  const origin = page.locator("article").filter({ hasText: "Que horários os clientes preferem?" });
  await origin.getByRole("link", { name: "Investigar", exact: true }).click();
  await expect(page.getByLabel("Pergunta", { exact: true })).toHaveValue("Que horários os clientes preferem?");
  await expect(page.getByRole("button", { name: "Executar simulação" })).toHaveCount(0);
});
