"use client";

import { useId, useState, type FormEvent } from "react";

import type { Locale } from "@/lib/contracts";
import { founderError } from "@/lib/founder-messages";
import { option, researchCopy, type Copy, type Label } from "./copy";

export type Value = string | string[] | boolean | number | null;
export type Values = Record<string, Value>;
export type Choice = readonly [string, string];
export type Field = {
  name: Label; limit?: number; required?: boolean;
  kind?: "text" | "long" | "url" | "date" | "select" | "multiple";
  choices?: Choice[]; nullable?: boolean;
};

export const field = (name: Label, limit: number, required = false, kind: Field["kind"] = "text"): Field =>
  ({ name, limit, required, kind });
export const selectField = (copy: Copy, name: Label, values: string[]): Field =>
  ({ name, kind: "select", choices: values.map((value) => [value, option(copy, value)]) });
export const reference = (name: Label, choices: Choice[], multiple = false, required = false): Field => ({
  name, kind: multiple ? "multiple" : "select", required, choices: multiple || required ? choices : [["", "—"], ...choices],
  nullable: !multiple && !required,
});
export const dateField = (name: Label): Field => ({ name, kind: "date", nullable: true });
export const urlField = (name: Label, required = false): Field => ({
  name, kind: "url", limit: 1200, nullable: !required, required,
});

export function normalizeFields(form: HTMLFormElement, fields: Field[]): Values {
  const data = new FormData(form);
  return Object.fromEntries(fields.map((item) => {
    if (item.kind === "multiple") return [item.name, data.getAll(item.name).map(String)];
    const value = String(data.get(item.name) ?? "").trim();
    return [item.name, item.nullable && !value ? null : value];
  }));
}

export function ResearchForm({ fields, copy, values = {}, label = copy.save, submit,
  confirmation = false, extraFields = [], secondary }: {
  fields: Field[]; extraFields?: Field[]; copy: Copy; values?: Values; label?: string;
  secondary?: { label: string; submit: (values: Values) => Promise<boolean> | boolean };
  confirmation?: boolean; submit: (values: Values) => Promise<boolean> | boolean;
}) {
  const id = useId();
  const [busy, setBusy] = useState(false);
  async function handle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const payload = normalizeFields(form, [...fields, ...extraFields]);
    if (confirmation) payload.human_review = new FormData(form).get("human_review") === "on";
    setBusy(true);
    try {
      const origin = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
      const action = origin?.value === "secondary" && secondary ? secondary.submit : submit;
      if (await action(payload)) form.reset();
    } finally {
      setBusy(false);
    }
  }

  function control(item: Field) {
    const inputId = `${id}-${item.name}`;
    const value = values[item.name];
    if (item.kind === "multiple") return <fieldset className="research-checks" key={item.name}>
      <legend>{copy.labels[item.name]}</legend>
      {item.choices?.length ? item.choices.map(([key, text]) => <label key={key}>
        <input type="checkbox" name={item.name} value={key}
          defaultChecked={Array.isArray(value) && value.includes(key)} />{text}
      </label>) : <p className="field-hint">{copy.none}</p>}
    </fieldset>;
    return <div className="field" key={item.name}>
      <label htmlFor={inputId}>{copy.labels[item.name]}</label>
      {item.kind === "select" ? <select id={inputId} name={item.name} required={item.required}
        defaultValue={String(value ?? item.choices?.[0]?.[0] ?? "")}>
        {item.choices?.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select> : item.kind === "long" ? <textarea id={inputId} name={item.name}
        maxLength={item.limit} rows={2} required={item.required} defaultValue={String(value ?? "")} /> :
        <input id={inputId} name={item.name} type={item.kind ?? "text"}
          maxLength={item.limit} required={item.required} defaultValue={String(value ?? "")} />}
    </div>;
  }

  return <form className="fields research-form" method="post" onSubmit={(event) => void handle(event)} aria-busy={busy}>
    {fields.map(control)}
    {!!extraFields.length && <details className="founder-details">
      <summary>{copy.record}</summary><div className="fields">{extraFields.map(control)}</div>
    </details>}
    {confirmation && <label className="research-consent">
      <input type="checkbox" name="human_review" />{copy.validatedScope}
    </label>}
    <div className="founder-buttons">
      <button className="button button-primary button-small form-submit" disabled={busy}>{label}</button>
      {secondary && <button className="text-button" value="secondary" disabled={busy}>{secondary.label}</button>}
    </div>
  </form>;
}

export function ResearchAlert({ locale, code }: { locale: Locale; code: string }) {
  const errors = researchCopy[locale].errors;
  const text = Object.hasOwn(errors, code) ? errors[code as keyof typeof errors] : founderError(locale, code);
  return <p role="alert" className="notice failure">{text}</p>;
}
