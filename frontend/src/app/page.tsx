import { JourneyLinks } from "@/components/journey-links";
import { PublicHeader } from "@/components/public-header";
import { messages } from "@/lib/messages";
import { getAccount, getLocale } from "@/lib/server";

export default async function Landing() {
  const [locale, account] = await Promise.all([getLocale(), getAccount()]);
  const t = messages[locale];
  return <>
    <PublicHeader locale={locale} signedIn={account.ok} />
    <main id="main" className="page-width landing">
      <section className="hero">
        <div className="hero-copy">
          <h1>{locale === "pt-BR" ? <>O que vamos<br /> <em>construir hoje?</em></> :
            <>What are we<br /> <em>building today?</em></>}</h1>
          <p>{t.tagline}</p>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="art-grid" />
          <div className="art-orbit orbit-one" />
          <div className="art-orbit orbit-two" />
          <div className="art-orbit orbit-three" />
          <div className="art-dot" />
        </div>
      </section>
      <section className="paths" aria-labelledby="journeys">
        <h2 id="journeys">{t.choosePath}</h2>
        <JourneyLinks locale={locale} />
      </section>
    </main>
  </>;
}
