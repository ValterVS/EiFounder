export const locales = ["pt-BR", "en"] as const;
export const journeys = ["idea", "discovery", "existing"] as const;
export type Locale = typeof locales[number];
export type Journey = typeof journeys[number];

export function isLocale(value: unknown): value is Locale {
  return locales.some((locale) => locale === value);
}

export function isJourney(value: unknown): value is Journey {
  return journeys.some((journey) => journey === value);
}

export type Account = { id: string; email: string; locale: Locale };
export type BusinessFields = { name: string; objective: string; description: string };
export type Business = BusinessFields & {
  id: string;
  journey: Journey;
  demo_only?: boolean;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
  last_opened_at: string | null;
};
export type BusinessList = { businesses: Business[]; resume_id: string | null };

export const domains = [
  ["overview", "conversation"],
  ["market", "competitors", "validation", "audience"],
  ["model", "finance", "brand", "product", "launch"],
  ["documents"],
] as const;
export type Domain = typeof domains[number][number];

export function isDomain(value: unknown): value is Domain {
  return domains.some((group) => group.some((domain) => domain === value));
}

export function workspacePath(id: string, domain: Domain = "overview") {
  return `/app/businesses/${id}${domain === "overview" ? "" : `/${domain}`}`;
}
