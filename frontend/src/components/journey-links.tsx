import { ArrowUpRight, Compass, Sprout, TrendingUp } from "lucide-react";
import { journeys, type Locale } from "@/lib/contracts";
import { messages } from "@/lib/messages";

const icons = { idea: Sprout, discovery: Compass, existing: TrendingUp };

export function JourneyLinks({ locale }: { locale: Locale }) {
  const t = messages[locale];
  return <ul className="journey-grid">
    {journeys.map((journey) => {
      const Icon = icons[journey];
      const path = t.journeys[journey];
      return <li key={journey}>
        <a className="journey-link" href={`/journeys/${journey}`}>
          <span className="journey-icon"><Icon size={20} strokeWidth={1.65} aria-hidden="true" /></span>
          <ArrowUpRight className="journey-arrow" size={19} strokeWidth={1.7} aria-hidden="true" />
          <h3>{path.title}</h3>
          <p>{path.description}</p>
        </a>
      </li>;
    })}
  </ul>;
}
