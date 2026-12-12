import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

const headers = { "X-EiFounder-Request": "1" };
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

async function business(page: Page) {
  const signup = await page.request.post("/api/v1/auth/register", {
    headers, data: { email: `builder+${randomUUID()}@example.com`, password: "builder fixture passphrase" },
  });
  expect(signup.status()).toBe(201);
  const response = await page.request.post("/api/v1/businesses", {
    headers, data: { name: "Ateliê Oficina", objective: "Planejar retirada local", journey: "idea" },
  });
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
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

test("projects cash and compares independent persisted scenarios", async ({ page }, info) => {
  const id = await business(page);
  await page.goto(`/app/businesses/${id}/finance`);
  await button(page, "Novo cenário").click();
  const form = page.locator("form").filter({ has: page.getByLabel("Horizonte em meses") });
  await form.getByLabel("Título", { exact: true }).fill("Vendas projetadas");
  await form.getByLabel("Horizonte em meses").fill("3");
  await form.getByRole("checkbox", { name: /categorias sem linhas/ }).check();
  await button(page, "Adicionar receita").click();
  const revenue = form.locator("fieldset").filter({ has: button(page, "Adicionar receita") });
  await revenue.getByLabel("Nome", { exact: true }).fill("Produção local");
  await revenue.getByLabel("Preço", { exact: true }).fill("100,00");
  await revenue.getByLabel("Quantidade ou clientes ativos").fill("10");
  await revenue.getByLabel("Crescimento mensal (%)").fill("10");
  await revenue.getByLabel("Deduções (%)").fill("0");
  await button(page, "Adicionar desembolso ou reserva").click();
  const initial = form.locator("fieldset").filter({ has: button(page, "Adicionar desembolso ou reserva") });
  await initial.getByLabel("Nome", { exact: true }).fill("Ferramentas");
  await initial.getByLabel("Valor", { exact: true }).fill("1500");
  await button(page, "Adicionar custo").click();
  const costs = form.locator("fieldset").filter({ has: button(page, "Adicionar custo") });
  await costs.getByLabel("Nome", { exact: true }).fill("Aluguel");
  await costs.getByLabel("Valor", { exact: true }).fill("300");
  await button(page, "Salvar").click();
  await expect(page.locator("dd").getByText("Mês 2", { exact: true })).toBeVisible();
  await expect(page.getByRole("table", { name: "Projeção mensal" })).toContainText("1.100,00");

  await button(page, "Novo cenário").click();
  await form.getByLabel("Título", { exact: true }).fill("Pessimista sem dados");
  await form.getByLabel("Tipo", { exact: true }).selectOption("pessimistic");
  await button(page, "Salvar").click();
  await expect(page.getByRole("table", { name: "Comparar cenários" })).toContainText("Pessimista sem dados");
  await page.reload();
  await expect(page.getByRole("table", { name: "Comparar cenários" })).toContainText("Vendas projetadas");
  await page.getByRole("combobox", { name: "Cenários" }).selectOption({ label: "Vendas projetadas · Base" });
  await expect(page.locator("dd").getByText("Mês 2", { exact: true })).toBeVisible();
  await capture(page, info.project.name, "financeiro");
});

test("links planning records and detects stale internal documents", async ({ page }, info) => {
  const id = await business(page);
  const work = `/app/businesses/${id}`;
  await page.goto(work + "/model");
  const problem = page.locator("details.builder-entry").filter({
    has: page.locator("summary").getByText("Problema", { exact: true }),
  });
  await problem.locator(":scope > summary").click();
  await problem.getByLabel("Conteúdo", { exact: true }).fill("Clientes esperam na retirada de encomendas.");
  await problem.getByLabel("Estado", { exact: true }).selectOption("confirmed");
  await problem.getByRole("button", { name: "Salvar", exact: true }).click();
  await expect(problem.getByText("Clientes esperam na retirada de encomendas.")).toBeVisible();
  await capture(page, info.project.name, "modelo");

  await page.goto(work + "/audience");
  await button(page, "Adicionar").click();
  await page.getByLabel("Nome", { exact: true }).fill("Clientes do bairro");
  await button(page, "Salvar").click();
  await expect(page.getByText("Clientes do bairro", { exact: true })).toBeVisible();
  await button(page, "Personas").click();
  await button(page, "Adicionar").click();
  await page.getByLabel("Nome", { exact: true }).fill("Cliente com horário restrito");
  await page.getByLabel("Segmento", { exact: true }).selectOption({ label: "Clientes do bairro" });
  await button(page, "Salvar").click();
  await expect(page.getByText("Cliente com horário restrito", { exact: true })).toBeVisible();

  await page.goto(work + "/product");
  await button(page, "Funcionalidades e requisitos").click();
  await button(page, "Adicionar").click();
  await page.getByLabel("Título").fill("Confirmar horário de retirada");
  await page.getByLabel("Escopo do MVP").selectOption("included");
  await page.getByLabel("Critérios de aceitação").fill("Confirmar apenas horários disponíveis.");
  await button(page, "Salvar").click();
  await expect(page.locator("summary small").getByText("Incluído no MVP", { exact: false })).toBeVisible();
  await button(page, "Escopo do MVP").click();
  await expect(page.getByText("Confirmar horário de retirada", { exact: true })).toBeVisible();
  await capture(page, info.project.name, "produto-mvp");

  await page.goto(work + "/launch");
  await button(page, "Atividades de lançamento").click();
  await button(page, "Adicionar").click();
  await page.getByLabel("Título").fill("Piloto com agendamento");
  await page.getByLabel("Critério de conclusão").fill("Revisar as confirmações do piloto.");
  await button(page, "Salvar").click();
  await expect(page.getByText("Piloto com agendamento", { exact: true })).toBeVisible();

  await page.goto(work + "/documents");
  await button(page, "Compor documento").click();
  const document = page.locator("article.builder-document");
  await expect(document).toContainText("Clientes esperam na retirada de encomendas.");
  await expect(page.getByText(/Informações pendentes/)).toBeVisible();
  const changed = await page.request.patch(`/api/v1/businesses/${id}/builder/sections/model.problem`, {
    headers, data: { body: "Planejar horários de pico.", state: "confirmed", version: 1 },
  });
  expect(changed.status()).toBe(200);
  await page.reload();
  await expect(page.getByText("Uma fonte mudou. Revise este registro.")).toBeVisible();
  await expect(document).toContainText("Clientes esperam na retirada de encomendas.");
  await capture(page, info.project.name, "documentos");
});
