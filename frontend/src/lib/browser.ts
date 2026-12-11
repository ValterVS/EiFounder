import { useSyncExternalStore } from "react";

import type { BusinessFields, Locale } from "./contracts";

function setPreference(name: string, value: string, maxAge: number) {
  const secure = location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${name}=${value}; Path=/; Max-Age=${maxAge}; SameSite=Lax${secure}`;
}

export const saveLocale = (locale: Locale) => setPreference("eifounder_locale", locale, 31536000);
export const clearJourney = () => setPreference("eifounder_journey", "", 0);

export class RequestError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}

export async function mutate<T>(path: string, method: "POST" | "PATCH", payload: object = {}) {
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers: { "Content-Type": "application/json", "X-EiFounder-Request": "1" },
    body: JSON.stringify(payload),
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new RequestError(typeof data.detail === "string" ? data.detail : "unavailable");
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export function validateBusiness(values: BusinessFields, creation: boolean) {
  const length = (value: string) => Array.from(value.trim()).length;
  if ((!creation && !length(values.name)) || length(values.name) > 120) return "validationName";
  if (!length(values.objective) || length(values.objective) > 600) return "validationObjective";
  if (length(values.description) > 2000) return "validationDescription";
  return null;
}

const subscribeToHydration = () => () => {};
const clientReady = () => true;
const serverReady = () => false;

// Keep forms inactive until their submit handlers are attached.
export function useFormReady() {
  return useSyncExternalStore(subscribeToHydration, clientReady, serverReady);
}
