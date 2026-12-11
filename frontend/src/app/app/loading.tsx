import { messages } from "@/lib/messages";
import { getLocale } from "@/lib/server";

export default async function Loading() {
  return <div className="page-width page-section" role="status">{messages[await getLocale()].preparing}</div>;
}
