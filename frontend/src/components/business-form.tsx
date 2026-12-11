"use client";

import { ArrowRight, Check } from "lucide-react";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { clearJourney, mutate, useFormReady, validateBusiness } from "@/lib/browser";
import { type Business, isJourney, type Journey, journeys, type Locale } from "@/lib/contracts";
import { messages } from "@/lib/messages";
import { errorCode, Failure } from "./preferences";

const fieldForError = {
  validationName: "name",
  validationObjective: "objective",
  validationDescription: "description",
} as const;

export function BusinessForm({ locale, initialJourney, business }: {
  locale: Locale; initialJourney: Journey; business?: Business;
}) {
  const t = messages[locale];
  const ready = useFormReady();
  const router = useRouter();
  const [fieldError, setFieldError] = useState<ReturnType<typeof validateBusiness>>(null);
  const [failure, setFailure] = useState<string>();
  const [saved, setSaved] = useState(false);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || pending) return;
    setFailure(undefined);
    setSaved(false);
    const form = event.currentTarget;
    const data = new FormData(form);
    const fields = {
      name: String(data.get("name")).trim(),
      objective: String(data.get("objective")).trim(),
      description: String(data.get("description")).trim(),
    };
    const invalid = validateBusiness(fields, !business);
    setFieldError(invalid);
    if (invalid) {
      const field = form.elements.namedItem(fieldForError[invalid]) as HTMLElement;
      field.focus();
      return;
    }
    const journey = data.get("journey");
    setPending(true);
    try {
      if (business) {
        await mutate<Business>(`/businesses/${business.id}`, "PATCH", fields);
        setSaved(true);
        router.refresh();
      } else if (isJourney(journey)) {
        const created = await mutate<Business>("/businesses", "POST", {
          ...fields, name: fields.name || null, journey,
        });
        clearJourney();
        router.replace(`/app/businesses/${created.id}?created=1`);
        return;
      } else {
        setFailure("invalid_input");
      }
    } catch (error) {
      setFailure(errorCode(error));
    }
    setPending(false);
  }

  function validationMessage(key: keyof typeof fieldForError) {
    return fieldError === key && <p id={`${fieldForError[key]}-error`} className="field-error" role="alert">{t[key]}</p>;
  }

  return <form className="fields business-form" method="post" onSubmit={submit} noValidate aria-busy={!ready || pending}>
    {!business && <fieldset className="journey-options" key={initialJourney} disabled={!ready}>
      <legend>{t.journey}</legend>
      {journeys.map((journey) => <label key={journey}>
        <input type="radio" name="journey" value={journey} defaultChecked={initialJourney === journey} required />
        {t.journeys[journey].short}
      </label>)}
    </fieldset>}
    <div className="field">
      <label htmlFor="name">{t.name} {!business && <span>({t.optional})</span>}</label>
      <input id="name" name="name" disabled={!ready} defaultValue={business?.name} required={!!business}
        placeholder={business ? undefined : t.provisional}
        aria-invalid={fieldError === "validationName"}
        aria-describedby={fieldError === "validationName" ? "name-error" : undefined} />
      {validationMessage("validationName")}
    </div>
    <div className="field">
      <label htmlFor="objective">{t.objective}</label>
      <textarea id="objective" name="objective" disabled={!ready} rows={3} required defaultValue={business?.objective}
        placeholder={business ? undefined : t.objectiveHint}
        aria-invalid={fieldError === "validationObjective"}
        aria-describedby={fieldError === "validationObjective" ? "objective-error" : undefined} />
      {validationMessage("validationObjective")}
    </div>
    <div className="field">
      <label htmlFor="description">{t.description} <span>({t.optional})</span></label>
      <textarea id="description" name="description" disabled={!ready} rows={3} defaultValue={business?.description}
        placeholder={business ? undefined : t.descriptionHint}
        aria-invalid={fieldError === "validationDescription"}
        aria-describedby={fieldError === "validationDescription" ? "description-error" : undefined} />
      {validationMessage("validationDescription")}
    </div>
    {failure && <Failure code={failure} locale={locale} />}
    {saved && <p className="notice success" role="status"><Check size={16} aria-hidden="true" />{t.saved}</p>}
    <button className="button button-primary form-submit" disabled={!ready || pending}>
      {!ready ? t.preparing : pending ? t.saving : business ? t.save : t.create}
      {!business && <ArrowRight size={17} aria-hidden="true" />}
    </button>
  </form>;
}
