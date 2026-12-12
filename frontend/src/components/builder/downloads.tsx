"use client";

import { useState } from "react";

import type { Locale } from "@/lib/contracts";

const copy = {
  "pt-BR": {
    working: "Gerando arquivo…", ready: "Arquivo pronto para download.",
    failed: "Não foi possível gerar o arquivo.", limit: "O conteúdo excede o limite da exportação.", wait: "Aguarde antes de gerar outro arquivo.",
    stale: "A fonte mudou durante a preparação. Atualize a página e revise a versão selecionada.",
    simulated: "Este documento contém material simulado. Componha uma nova versão com fontes reais.",
    heading: "Founder Project Package", intro: "Selecione quais dados incluir. O perfil do negócio é obrigatório.",
    planning: "Planejamento, produto e lançamento", research: "Pesquisa, concorrentes e validação",
    knowledge: "Conhecimento e decisões", finance: "Premissas e projeções financeiras",
    zip: "Baixar pacote ZIP",
  },
  en: {
    working: "Generating file…", ready: "File ready to download.",
    failed: "The file could not be generated.", limit: "The content exceeds the export limit.", wait: "Wait before generating another file.",
    stale: "A source changed while preparing the export. Refresh and review the selected version.",
    simulated: "This document contains simulated material. Compose a new version using real sources.",
    heading: "Founder Project Package", intro: "Choose what to include. The business profile is required.",
    planning: "Planning, product and launch", research: "Research, competitors and validation",
    knowledge: "Knowledge and decisions", finance: "Assumptions and financial forecasts",
    zip: "Download ZIP package",
  },
};

export function DownloadButton({ locale, path, data, children, disabled, filename }: {
  locale: Locale; path: string; data: object; children: string; disabled?: boolean; filename: string;
}) {
  const t = copy[locale];
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [failure, setFailure] = useState(false);
  async function download() {
    setBusy(true); setFailure(false); setMessage(t.working);
    try {
      const response = await fetch(`/api/v1${path}`, {
        method: "POST", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(30000),
        headers: { "Content-Type": "application/json", "X-EiFounder-Request": "1" },
        body: JSON.stringify(data),
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        setFailure(true);
        setMessage(response.status === 429 ? t.wait : response.status === 413 ? t.limit : error.detail === "export_acknowledge_stale"
          ? t.stale : error.detail === "export_simulated_content" ? t.simulated : t.failed);
        return;
      }
      const objectUrl = URL.createObjectURL(await response.blob());
      const file = document.createElement("a");
      const headerName = response.headers.get("content-disposition")?.match(/filename="([a-z0-9.-]+)"/i)?.[1];
      file.download = headerName ?? filename;
      file.href = objectUrl;
      document.body.append(file);
      file.click();
      file.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 15000);
      setMessage(t.ready);
    } catch {
      setFailure(true); setMessage(t.failed);
    } finally {
      setBusy(false);
    }
  }
  return <span className="download-action">
    <button className="button button-outline button-small" type="button"
      disabled={busy || disabled} onClick={() => void download()}>{children}</button>
    {message && <span className="field-hint" role={failure ? "alert" : "status"}>{message}</span>}
  </span>;
}

const domains = ["planning", "research", "knowledge", "finance"] as const;

export function PackageDownload({ businessId, locale }: { businessId: string; locale: Locale }) {
  const t = copy[locale];
  const [selected, setSelected] = useState<readonly typeof domains[number][]>(domains);
  return <details className="builder-entry export-panel">
    <summary>{t.heading}</summary>
    <div className="builder-entry-body">
      <p className="field-hint">{t.intro}</p>
      <fieldset className="fields package-options" aria-label={t.heading}>
        {domains.map((domain) => <label key={domain} className="research-consent">
          <input type="checkbox" checked={selected.includes(domain)} onChange={(event) =>
            setSelected(event.target.checked ? [...selected, domain] : selected.filter((item) => item !== domain))} />
          {t[domain]}
        </label>)}
      </fieldset>
      <DownloadButton locale={locale} path={`/businesses/${businessId}/release/package`}
        data={{ domains: selected }} filename="founder-project-package.zip">{t.zip}</DownloadButton>
    </div>
  </details>;
}
