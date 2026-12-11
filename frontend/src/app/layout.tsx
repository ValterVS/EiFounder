import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/instrument-sans";
import "@fontsource/instrument-serif/400.css";
import "@fontsource/instrument-serif/400-italic.css";

import { messages } from "@/lib/messages";
import { getLocale } from "@/lib/server";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "EiFounder", template: "%s · EiFounder" },
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const locale = await getLocale();
  return <html lang={locale}>
    <body>
      <a className="skip-link" href="#main">{messages[locale].skip}</a>
      {children}
    </body>
  </html>;
}
