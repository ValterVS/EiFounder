import { type NextRequest, NextResponse } from "next/server";

import { isJourney } from "@/lib/contracts";
import { getAccount } from "@/lib/server";

export async function GET(request: NextRequest, { params }: { params: Promise<{ journey: string }> }) {
  const { journey } = await params;
  if (!isJourney(journey)) return new NextResponse(null, { status: 404 });

  const account = await getAccount();
  // A relative location avoids using an untrusted Host header to construct the redirect.
  const response = new NextResponse(null, {
    status: 303,
    headers: { Location: account.ok ? "/app/new" : "/register", "Cache-Control": "no-store" },
  });
  response.cookies.set("eifounder_journey", journey, {
    path: "/", maxAge: 7200, sameSite: "lax", secure: request.nextUrl.protocol === "https:",
  });
  return response;
}
