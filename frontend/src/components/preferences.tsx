"use client";

import { Globe2, LogOut } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";

import { mutate, RequestError, saveLocale } from "@/lib/browser";
import { type Account, isLocale, type Locale } from "@/lib/contracts";
import { apiError, messages } from "@/lib/messages";

export function Failure({ locale, code }: { locale: Locale; code: string }) {
  return <p role="alert" className="notice failure">
    {apiError(locale, code)}{code === "unauthenticated" &&
      <> <Link href="/login">{messages[locale].login}</Link></>}
  </p>;
}

export function errorCode(error: unknown) {
  return error instanceof RequestError ? error.code : "unavailable";
}

export function Language({ locale, signedIn = false }: { locale: Locale; signedIn?: boolean }) {
  const label = messages[locale].language;
  const router = useRouter();
  const id = useId();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();

  async function change(value: string) {
    if (!isLocale(value) || value === locale || busy) return;
    setFailure(undefined);
    setBusy(true);
    try {
      if (signedIn) await mutate<Account>("/auth/preferences", "PATCH", { locale: value });
      saveLocale(value);
      router.refresh();
    } catch (error) {
      setFailure(errorCode(error));
    } finally {
      setBusy(false);
    }
  }

  return <div className="language">
    <div className="language-control">
      <Globe2 size={16} aria-hidden="true" />
      <label className="sr-only" htmlFor={id}>{label}</label>
      <select id={id} value={locale} onChange={(event) => void change(event.target.value)} disabled={busy}>
        <option value="pt-BR" lang="pt-BR">PT-BR</option>
        <option value="en" lang="en">EN</option>
      </select>
    </div>
    {failure && <Failure code={failure} locale={locale} />}
  </div>;
}

export function Logout({ locale }: { locale: Locale }) {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const t = messages[locale];

  async function logout() {
    setBusy(true);
    setFailure(undefined);
    try {
      await mutate<void>("/auth/logout", "POST");
      saveLocale(locale);
      location.replace("/");
    } catch (error) {
      setFailure(errorCode(error));
      setBusy(false);
    }
  }

  return <div className="logout">
    <button className="text-button" type="button" onClick={() => void logout()} disabled={busy}>
      <LogOut size={16} aria-hidden="true" />{busy ? t.signingOut : t.logout}
    </button>
    {failure && <Failure code={failure} locale={locale} />}
  </div>;
}
