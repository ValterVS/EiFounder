import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { Documents } from "@/components/builder/documents";
import { FinanceWorkspace } from "@/components/builder/finance";
import { Planning } from "@/components/builder/planning";
import { BusinessForm } from "@/components/business-form";
import { FounderChat } from "@/components/founder/chat";
import { Failure } from "@/components/preferences";
import { ResearchCatalog } from "@/components/research/catalog";
import { Studies } from "@/components/research/studies";
import { ArchiveControl, MobileDomains, TrackWorkspace } from "@/components/workspace-controls";
import { type Business, domains, isDomain, workspacePath } from "@/lib/contracts";
import { formatDate, messages } from "@/lib/messages";
import { getLocale, readApi } from "@/lib/server";

export default async function WorkspacePage({ params, searchParams }: {
  params: Promise<{ id: string; domain?: string[] }>;
  searchParams: Promise<{ created?: string; conversation?: string; message?: string; evidence?: string; guide?: string }>;
}) {
  const [{ id, domain }, search, locale] = await Promise.all([params, searchParams, getLocale()]);
  const active = domain?.[0] ?? "overview";
  if ((domain && domain.length !== 1) || !isDomain(active) ||
      !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) notFound();
  const result = await readApi<Business>(`/businesses/${id}`);
  if (!result.ok && result.status === 401) redirect("/login");
  if (!result.ok && result.status === 404) notFound();
  const t = messages[locale];
  const back = <Link className="back-link" href="/app">
    <ArrowLeft size={16} aria-hidden="true" />{t.backBusinesses}
  </Link>;
  if (!result.ok) return <main id="main" className="page-width page-section">
    {back}<Failure code="unavailable" locale={locale} />
  </main>;
  const business = result.data;

  return <main id="main" className="page-width workspace-layout">
    <aside className="workspace-sidebar">
      {back}
      <nav aria-label={t.workspaceNavigation}>
        {domains.map((group, index) => <div className="nav-group" key={group[0]}>
          <p>{t.workspaceGroups[index]}</p>
          {group.map((item) => <Link key={item} href={workspacePath(id, item)}
            aria-current={item === active ? "page" : undefined}>{t.domainLabels[item]}</Link>)}
        </div>)}
      </nav>
    </aside>
    <div className="workspace-content">
      <div className="mobile-back">{back}</div>
      <header className="workspace-heading">
        <span className="workspace-journey">{t.journeys[business.journey].short}</span>
        <h1>{business.name}</h1>
        {business.demo_only && <p className="notice">{locale === "pt-BR" ?
          "Demonstração com dados inteiramente fictícios." : "Demonstration with entirely fictional data."}</p>}
        <p className="field-hint">{t.updated} <time dateTime={business.updated_at}>
          {formatDate(business.updated_at, locale)}
        </time></p>
      </header>
      <MobileDomains id={id} locale={locale} active={active} />
      <TrackWorkspace id={id} />
      <section className="workspace-section" aria-labelledby="domain-heading">
        <h2 id="domain-heading">{t.domainLabels[active]}</h2>
        {active === "overview" ? <>
          <p className="lede">{t.overviewText}</p>
          {search.created === "1" && <p className="notice success" role="status">{t.created}</p>}
          {business.archived_at ? <>
            <p className="notice">{t.archivedText}</p>
            <dl className="read-only-fields">
              <div><dt>{t.name}</dt><dd>{business.name}</dd></div>
              <div><dt>{t.objective}</dt><dd>{business.objective}</dd></div>
              {business.description && <div><dt>{t.description}</dt><dd>{business.description}</dd></div>}
            </dl>
          </> : <BusinessForm locale={locale} initialJourney={business.journey} business={business} />}
          <ArchiveControl locale={locale} business={business} />
        </> : active === "conversation"
          ? <FounderChat key={id} businessId={id} locale={locale} initialConversationId={search.conversation}
            initialPrompt={search.guide === "interviews" ? (locale === "en"
              ? "Suggest neutral interview questions for a hypothesis in this business. Ask which hypothesis if needed."
              : "Sugira perguntas neutras para entrevistar clientes sobre uma hipótese deste negócio. Peça que eu identifique a hipótese se necessário.") : undefined} />
          : active === "market" ? <Studies key={id} businessId={id} locale={locale} messageId={search.message} evidenceId={search.evidence} />
          : active === "competitors" || active === "validation"
            ? <ResearchCatalog key={`${id}-${active}`} businessId={id} locale={locale} mode={active} />
          : active === "finance" ? <FinanceWorkspace key={id} businessId={id} locale={locale} />
          : active === "documents" ? <Documents key={id} businessId={id} locale={locale} />
          : <Planning key={`${id}-${active}`} businessId={id} locale={locale} mode={active} />}
      </section>
    </div>
  </main>;
}
