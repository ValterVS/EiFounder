import "server-only";
import { cookies } from "next/headers";
import { cache } from "react";

import { type Account, isJourney, isLocale } from "./contracts";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8100";
const sessionName = "eifounder_session";

type ReadResult<T> = { ok: true; data: T } | { ok: false; status: number };

export async function readApi<T>(path: string): Promise<ReadResult<T>> {
  const token = (await cookies()).get(sessionName)?.value;
  if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) return { ok: false, status: 401 };
  try {
    const response = await fetch(`${backend}/api/v1${path}`, {
      headers: { Cookie: `${sessionName}=${token}` },
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(5000),
    });
    return response.ok
      ? { ok: true, data: await response.json() as T }
      : { ok: false, status: response.status };
  } catch {
    return { ok: false, status: 503 };
  }
}

export const getAccount = cache(() => readApi<Account>("/auth/me"));

export const getLocale = cache(async () => {
  const account = await getAccount();
  if (account.ok) return account.data.locale;
  const stored = (await cookies()).get("eifounder_locale")?.value;
  return isLocale(stored) ? stored : "pt-BR";
});

export async function getJourney() {
  const stored = (await cookies()).get("eifounder_journey")?.value;
  return isJourney(stored) ? stored : null;
}
