"use client";

import { ArrowRight } from "lucide-react";
import { type FormEvent, useState } from "react";

import { mutate, saveLocale, useFormReady } from "@/lib/browser";
import type { Account, Locale } from "@/lib/contracts";
import { messages } from "@/lib/messages";
import { errorCode, Failure } from "./preferences";

export function AuthForm({ locale, registration, hasJourney }: {
  locale: Locale; registration: boolean; hasJourney: boolean;
}) {
  const t = messages[locale];
  const ready = useFormReady();
  const [fieldError, setFieldError] = useState<{ field: string; message: "validationEmail" | "validationPassword" | "validationLoginPassword" }>();
  const [failure, setFailure] = useState<string>();
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || pending) return;
    setFieldError(undefined);
    setFailure(undefined);
    const form = event.currentTarget;
    const data = new FormData(form);
    const email = String(data.get("email")).trim();
    const password = String(data.get("password"));
    const emailInput = form.elements.namedItem("email") as HTMLInputElement;
    const passwordInput = form.elements.namedItem("password") as HTMLInputElement;
    if (!email || emailInput.validity.typeMismatch || email.length > 254) {
      setFieldError({ field: "email", message: "validationEmail" });
      emailInput.focus();
      return;
    }
    const length = Array.from(password).length;
    if (length < (registration ? 12 : 1) || length > 128) {
      setFieldError({ field: "password", message: registration ? "validationPassword" : "validationLoginPassword" });
      passwordInput.focus();
      return;
    }
    setPending(true);
    try {
      const account = await mutate<Account>(
        registration ? "/auth/register" : "/auth/login", "POST",
        registration ? { email, password, locale } : { email, password },
      );
      saveLocale(account.locale);
      location.replace(hasJourney ? "/app/new" : "/app");
    } catch (error) {
      setFailure(errorCode(error));
      setPending(false);
    }
  }

  return <form className="fields" method="post" onSubmit={submit} noValidate aria-busy={!ready || pending}>
    <div className="field">
      <label htmlFor="email">{t.email}</label>
      <input id="email" name="email" type="email" autoComplete="email" required disabled={!ready} maxLength={254}
        aria-invalid={fieldError?.field === "email"}
        aria-describedby={fieldError?.field === "email" ? "email-error" : undefined} />
      {fieldError?.field === "email" && <p id="email-error" role="alert" className="field-error">{t[fieldError.message]}</p>}
    </div>
    <div className="field">
      <label htmlFor="password">{t.password}</label>
      <input id="password" name="password" type="password" required disabled={!ready}
        autoComplete={registration ? "new-password" : "current-password"}
        aria-invalid={fieldError?.field === "password"}
        aria-describedby={fieldError?.field === "password" ? "password-error" :
          registration ? "password-hint" : undefined} />
      {registration && <p id="password-hint" className="field-hint">{t.passwordHint}</p>}
      {fieldError?.field === "password" && <p id="password-error" role="alert" className="field-error">{t[fieldError.message]}</p>}
    </div>
    {failure && <Failure code={failure} locale={locale} />}
    <button className="button button-primary form-submit" disabled={!ready || pending}>
      {!ready ? t.preparing : registration ? (pending ? t.registering : t.register) : (pending ? t.signingIn : t.login)}
      <ArrowRight size={17} aria-hidden="true" />
    </button>
  </form>;
}
