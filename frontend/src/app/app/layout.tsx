import { LayoutGrid, UserRound } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";
import type { ReactNode } from "react";

import { Brand } from "@/components/brand";
import { Failure, Language, Logout } from "@/components/preferences";
import { messages } from "@/lib/messages";
import { getAccount, getLocale } from "@/lib/server";

export default async function PrivateLayout({ children }: { children: ReactNode }) {
  const [account, locale] = await Promise.all([getAccount(), getLocale()]);
  const t = messages[locale];
  if (!account.ok) {
    if (account.status === 401) redirect("/login");
    return <main className="page-width page-section" id="main">
      <Failure locale={locale} code="unavailable" />
      <Link className="button button-outline" href="/app">{t.retry}</Link>
    </main>;
  }
  return <>
    <header className="site-header private-header">
      <div className="page-width header-inner">
        <Brand href="/app" label={t.businesses} />
        <nav className="header-actions" aria-label={t.mainNavigation}>
          <Link className="text-button desktop-business-link" href="/app">
            <LayoutGrid size={16} aria-hidden="true" />{t.businesses}
          </Link>
          <Link className="text-button account-link" href="/app/account" aria-label={t.account}>
            <UserRound size={17} aria-hidden="true" /><span>{t.account}</span>
          </Link>
          <Language locale={locale} signedIn />
          <Logout locale={locale} />
        </nav>
      </div>
    </header>
    {children}
  </>;
}
