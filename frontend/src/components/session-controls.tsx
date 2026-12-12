"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";

import { mutate } from "@/lib/browser";
import type { Locale } from "@/lib/contracts";

export function SessionControls({ locale }: { locale: Locale }) {
  const router = useRouter();
  const pt = locale === "pt-BR";
  const [failure, setFailure] = useState(false);
  const [busy, setBusy] = useState(false);
  async function revoke(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setFailure(false);
    const data = new FormData(event.currentTarget);
    try {
      await mutate("/auth/logout-all", "POST", { password: data.get("password") });
      router.replace("/login");
      router.refresh();
    } catch {
      setFailure(true);
    } finally {
      setBusy(false);
    }
  }
  return <details className="builder-entry">
    <summary>{pt ? "Encerrar todas as sessões" : "Sign out everywhere"}</summary>
    <form className="fields builder-entry-body" onSubmit={(event) => void revoke(event)}>
      <label className="field">{pt ? "Confirme sua senha" : "Confirm your password"}
        <input type="password" name="password" autoComplete="current-password" required maxLength={128} />
      </label>
      <button className="button button-outline button-small" disabled={busy}>
        {pt ? "Encerrar em todos os dispositivos" : "Sign out on every device"}
      </button>
      {failure && <p role="alert" className="notice failure">{pt ?
        "Não foi possível encerrar as sessões. Verifique a senha." :
        "Could not end the sessions. Check your password."}</p>}
    </form>
  </details>;
}
