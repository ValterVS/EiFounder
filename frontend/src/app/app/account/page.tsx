import { ArrowLeft } from "lucide-react";
import Link from "next/link";

import { SessionControls } from "@/components/session-controls";
import { Language } from "@/components/preferences";
import { messages } from "@/lib/messages";
import { getAccount } from "@/lib/server";

export default async function AccountPage() {
  const account = await getAccount();
  if (!account.ok) return null;
  const { email, locale } = account.data;
  const t = messages[locale];
  return <main className="page-width page-section narrow-section" id="main">
    <Link className="back-link" href="/app"><ArrowLeft size={16} aria-hidden="true" />{t.backBusinesses}</Link>
    <h1>{t.account}</h1>
    <p className="lede">{t.accountText}</p>
    <dl className="account-details">
      <div><dt>{t.email}</dt><dd>{email}</dd></div>
      <div><dt>{t.language}</dt><dd><Language locale={locale} signedIn /></dd></div>
    </dl>
    <SessionControls locale={locale} />
  </main>;
}
