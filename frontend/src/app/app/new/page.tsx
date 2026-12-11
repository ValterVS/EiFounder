import { ArrowLeft } from "lucide-react";
import Link from "next/link";

import { BusinessForm } from "@/components/business-form";
import { messages } from "@/lib/messages";
import { getJourney, getLocale } from "@/lib/server";

export default async function NewBusinessPage() {
  const [locale, journey] = await Promise.all([getLocale(), getJourney()]);
  const t = messages[locale];
  return <main className="page-width page-section narrow-section" id="main">
    <Link className="back-link" href="/app"><ArrowLeft size={16} aria-hidden="true" />{t.backBusinesses}</Link>
    <h1>{t.newTitle}</h1><p className="lede">{t.newIntro}</p>
    <BusinessForm locale={locale} initialJourney={journey ?? "idea"} />
  </main>;
}
