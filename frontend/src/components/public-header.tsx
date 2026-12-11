import Link from "next/link";

import type { Locale } from "@/lib/contracts";
import { messages } from "@/lib/messages";
import { Brand } from "./brand";
import { Language } from "./preferences";

export function PublicHeader({ locale, signedIn = false, showLogin = true }:
  { locale: Locale; signedIn?: boolean; showLogin?: boolean }) {
  const t = messages[locale];
  return <header className="site-header">
    <div className="page-width header-inner">
      <Brand label={t.home} />
      <nav aria-label={t.home} className="header-actions">
        <Language locale={locale} signedIn={signedIn} />
        {showLogin && <Link className="button button-outline button-small" href={signedIn ? "/app" : "/login"}>
          {signedIn ? t.workspace : t.login}
        </Link>}
      </nav>
    </div>
  </header>;
}
