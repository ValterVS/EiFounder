import Link from "next/link";

export function Mark({ className }: { className?: string }) {
  return <svg className={className} viewBox="0 0 48 48" aria-hidden="true">
    <rect width="48" height="48" rx="11" fill="currentColor" />
    <path d="M13 34h10a12 12 0 0 0 12-12V12H25a12 12 0 0 0-12 12v10Zm0 0 16-16M21 26v-7m0 7h7"
      fill="none" stroke="var(--paper)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>;
}

export function Brand({ href = "/", label }: { href?: string; label: string }) {
  return <Link href={href} className="brand" aria-label={`EiFounder · ${label}`}>
    <Mark /><span>Ei<span>Founder</span></span>
  </Link>;
}
