"use client";

import { Archive, ChevronDown, RotateCcw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { mutate } from "@/lib/browser";
import { type Business, type Domain, domains, isDomain, type Locale, workspacePath } from "@/lib/contracts";
import { messages } from "@/lib/messages";
import { errorCode, Failure } from "./preferences";

export function MobileDomains({ id, locale, active }: { id: string; locale: Locale; active: Domain }) {
  const router = useRouter();
  const t = messages[locale];
  return <div className="mobile-domains">
    <label htmlFor="domain-select">{t.workspaceNavigation}</label>
    <div className="mobile-select">
      <select id="domain-select" value={active} onChange={(event) => {
        if (isDomain(event.target.value)) router.push(workspacePath(id, event.target.value));
      }}>
        {domains.map((group, index) => <optgroup key={group[0]} label={t.workspaceGroups[index]}>
          {group.map((domain) => <option key={domain} value={domain}>{t.domainLabels[domain]}</option>)}
        </optgroup>)}
      </select>
      <ChevronDown size={18} aria-hidden="true" />
    </div>
  </div>;
}

export function TrackWorkspace({ id }: { id: string }) {
  useEffect(() => {
    void mutate<void>(`/businesses/${id}/open`, "POST").catch(() => {
      // Tracking the latest visit does not gate workspace access.
    });
  }, [id]);
  return null;
}

export function ArchiveControl({ business, locale }: { business: Business; locale: Locale }) {
  const t = messages[locale];
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string>();
  const [success, setSuccess] = useState<"archiveSuccess" | "restoreSuccess">();
  const router = useRouter();

  async function apply() {
    if (busy) return;
    setFailure(undefined);
    setSuccess(undefined);
    setBusy(true);
    const action = business.archived_at ? "restore" : "archive";
    try {
      await mutate<Business>(`/businesses/${business.id}/${action}`, "POST");
      dialog.current?.close();
      setSuccess(action === "restore" ? "restoreSuccess" : "archiveSuccess");
      router.refresh();
    } catch (error) {
      dialog.current?.close();
      setFailure(errorCode(error));
    } finally {
      setBusy(false);
    }
  }

  return <div className="archive-actions">
    {business.archived_at ?
      <button className="button button-outline" type="button" disabled={busy} onClick={() => void apply()}>
        <RotateCcw size={16} aria-hidden="true" />{busy ? t.saving : t.restore}
      </button> :
      <button className="button button-outline" type="button" disabled={busy}
        onClick={() => dialog.current?.showModal()}>
        <Archive size={16} aria-hidden="true" />{t.archive}
      </button>}
    {success && <p role="status" className="notice success">{t[success]}</p>}
    {failure && <Failure code={failure} locale={locale} />}
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="archive-title"
      aria-describedby="archive-description" onCancel={(event) => { if (busy) event.preventDefault(); }}>
      <h2 id="archive-title">{t.archiveConfirm}</h2>
      <p id="archive-description">{t.archiveDescription}</p>
      <div className="dialog-actions">
        <button type="button" className="button button-outline" autoFocus disabled={busy}
          onClick={() => dialog.current?.close()}>{t.cancel}</button>
        <button type="button" className="button button-primary" disabled={busy}
          onClick={() => void apply()}>{busy ? t.saving : t.archive}</button>
      </div>
    </dialog>
  </div>;
}
