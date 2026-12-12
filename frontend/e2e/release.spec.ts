import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

const headers = { "X-EiFounder-Request": "1" };

test("downloads a persisted document and a scoped package from the workspace", async ({ page }, info) => {
  const signup = await page.request.post("/api/v1/auth/register", {
    headers,
    data: { email: `release+${randomUUID()}@example.com`, password: "release fixture passphrase" },
  });
  expect(signup.status()).toBe(201);
  const business = await page.request.post("/api/v1/businesses", {
    headers,
    data: { name: "Oficina de Bairro (teste)", objective: "Validar horários de retirada", journey: "idea" },
  });
  expect(business.status()).toBe(201);
  const id = (await business.json()).id;
  await page.goto(`/app/businesses/${id}/documents`);
  await page.getByRole("button", { name: "Compor documento", exact: true }).click();
  await expect(page.getByRole("article")).toContainText("Validar horários de retirada");
  const pdf = page.waitForEvent("download");
  await page.getByRole("button", { name: "Baixar PDF", exact: true }).click();
  expect((await pdf).suggestedFilename()).toBe("eifounder-executive-v1.pdf");
  await page.getByText("Founder Project Package", { exact: true }).click();
  await page.getByLabel("Conhecimento e decisões").uncheck();
  const archive = page.waitForEvent("download");
  await page.getByRole("button", { name: "Baixar pacote ZIP", exact: true }).click();
  expect((await archive).suggestedFilename()).toMatch(/^founder-project-package-.*\.zip$/);
  await expect(page.getByRole("button", { name: "Baixar pacote ZIP" })).toBeEnabled();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth
    - document.documentElement.clientWidth)).toBe(0);
  if (process.env.PLAYWRIGHT_CAPTURE_DIR) {
    const directory = join(process.env.PLAYWRIGHT_CAPTURE_DIR, info.project.name);
    await mkdir(directory, { recursive: true });
    await page.screenshot({ path: join(directory, "release-documentos.png"), fullPage: true });
  }
});
