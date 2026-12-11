import Link from "next/link";

import { PublicHeader } from "@/components/public-header";
import { messages } from "@/lib/messages";
import { getAccount, getLocale } from "@/lib/server";

export default async function NotFound() {
  const [locale, account] = await Promise.all([getLocale(), getAccount()]);
  const t = messages[locale];
  return <>
    <PublicHeader locale={locale} signedIn={account.ok} />
    <main id="main" className="page-width page-section">
      <h1>{t.notFoundTitle}</h1><p className="lede">{t.notFoundText}</p>
      <Link className="button button-outline" href={account.ok ? "/app" : "/"}>{t.home}</Link>
    </main>
  </>;
}
