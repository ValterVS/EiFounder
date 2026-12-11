import { ArrowRight, FolderOpen, Plus } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { Failure } from "@/components/preferences";
import type { Business, BusinessList, Locale } from "@/lib/contracts";
import { formatDate, messages } from "@/lib/messages";
import { getLocale, readApi } from "@/lib/server";

function BusinessRows({ businesses, locale }: { businesses: Business[]; locale: Locale }) {
  const t = messages[locale];
  return <ul className="business-list">
    {businesses.map((business) => <li key={business.id}>
      <Link href={`/app/businesses/${business.id}`} className="business-row">
        <span className="row-icon"><FolderOpen size={20} strokeWidth={1.6} aria-hidden="true" /></span>
        <span className="row-copy">
          <strong>{business.name}</strong>
          <span>{t.journeys[business.journey].short}</span>
        </span>
        <time dateTime={business.updated_at}>{t.updated} {formatDate(business.updated_at, locale)}</time>
        <ArrowRight size={18} aria-hidden="true" />
      </Link>
    </li>)}
  </ul>;
}

export default async function BusinessesPage() {
  const [locale, result] = await Promise.all([getLocale(), readApi<BusinessList>("/businesses")]);
  if (!result.ok && result.status === 401) redirect("/login");
  const t = messages[locale];
  const active = result.ok ? result.data.businesses.filter((item) => !item.archived_at) : [];
  const archived = result.ok ? result.data.businesses.filter((item) => item.archived_at) : [];
  const resume = result.ok && result.data.businesses.find((item) => item.id === result.data.resume_id);
  return <main id="main" className="page-width page-section">
    <div className="page-title">
      <div><h1>{t.businesses}</h1><p className="lede">{t.businessesIntro}</p></div>
      <Link className="button button-primary" href="/app/new" prefetch={false}>
        <Plus size={18} aria-hidden="true" />{t.newBusiness}
      </Link>
    </div>
    {!result.ok ? <Failure locale={locale} code="unavailable" /> :
      result.data.businesses.length === 0 ?
        <div className="empty-state">
          <span className="row-icon"><FolderOpen size={23} aria-hidden="true" /></span>
          <h2>{t.noBusinesses}</h2><p>{t.noBusinessesText}</p>
          <Link className="button button-primary" href="/app/new" prefetch={false}>
            {t.firstBusiness}<ArrowRight size={17} aria-hidden="true" />
          </Link>
        </div> : <>
          {resume && <Link className="resume-link" href={`/app/businesses/${resume.id}`}>
            <span>{t.resume}<strong>{resume.name}</strong></span><ArrowRight size={20} aria-hidden="true" />
          </Link>}
          <section className="list-section" aria-labelledby="active">
            <h2 id="active">{t.active}</h2>
            {active.length ? <BusinessRows businesses={active} locale={locale} /> : <p>{t.noActive}</p>}
          </section>
          {archived.length > 0 && <section className="list-section" aria-labelledby="archived">
            <h2 id="archived">{t.archived}</h2><BusinessRows businesses={archived} locale={locale} />
          </section>}
        </>}
  </main>;
}
