import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { messages } from "@/lib/messages";
import { getAccount, getJourney, getLocale } from "@/lib/server";
import { AuthForm } from "./auth-form";
import { Mark } from "./brand";
import { PublicHeader } from "./public-header";

export async function AuthPage({ registration }: { registration: boolean }) {
  const [locale, account, journey] = await Promise.all([getLocale(), getAccount(), getJourney()]);
  if (account.ok) redirect(journey ? "/app/new" : "/app");
  const t = messages[locale];
  return <>
    <PublicHeader locale={locale} showLogin={false} />
    <main id="main" className="page-width auth-layout">
      <div className="auth-panel">
        <Link className="back-link" href="/"><ArrowLeft size={16} aria-hidden="true" />{t.backHome}</Link>
        <h1>{registration ? t.registerTitle : t.loginTitle}</h1>
        <p className="lede">{registration ? t.registerIntro : t.loginIntro}</p>
        {journey && <p className="intent"><span>{t.journey}</span> {t.journeys[journey].short}</p>}
        <AuthForm locale={locale} registration={registration} hasJourney={journey !== null} />
        <p className="auth-switch">{registration ? t.hasAccount : t.noAccount}{" "}
          <Link href={registration ? "/login" : "/register"}>{registration ? t.login : t.register}</Link>
        </p>
      </div>
      <aside className="auth-art" aria-hidden="true">
        <Mark />
      </aside>
    </main>
  </>;
}
