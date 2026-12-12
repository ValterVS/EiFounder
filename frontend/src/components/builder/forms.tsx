"use client";

import { type FormEvent, useId, useState } from "react";

import type { Locale } from "@/lib/contracts";
import { founderError } from "@/lib/founder-messages";
import { hasBuilderLabel, label } from "./copy";

export type Scalar = string | number | boolean | null | string[];
export type Values = Record<string, Scalar>;
export type Choice = { value: string; text?: string };
export type Field = {
  name: string; limit?: number; required?: boolean; kind?: "long" | "number" | "date" | "decimal" | "select" | "multi";
  choices?: Choice[]; nullable?: boolean; min?: number; max?: number; alias?: string;
};

export const field = (name: string, limit: number, required = false, kind?: Field["kind"]): Field =>
  ({ name, limit, required, kind });
export const select = (name: string, values: string[], alias?: string): Field =>
  ({ name, kind: "select", choices: values.map((value) => ({ value })), alias });
export const ref = (name: string, values: Choice[], required = false): Field =>
  ({ name, kind: "select", choices: required ? values : [{ value: "", text: "—" }, ...values], nullable: !required, required });

export function collect(data: FormData, fields: Field[]): Values {
  return Object.fromEntries(fields.map(({ name, kind, nullable }) => {
    if (kind === "multi") return [name, data.getAll(name).map(String)];
    const value = String(data.get(name) ?? "").trim();
    if (!value && nullable) return [name, null];
    if (kind === "number") return [name, Number(value)];
    if (kind === "decimal") return [name, value.replace(",", ".")];
    return [name, value];
  }));
}

export function Controls({ locale, fields, values = {}, prefix = "" }: {
  locale: Locale; fields: Field[]; values?: Values; prefix?: string;
}) {
  const id = useId();
  return <>{fields.map((item) => {
    const key = `${id}-${item.name}`;
    const name = `${prefix}${item.name}`;
    const text = label(locale, item.alias ?? item.name);
    const value = values[item.name];
    if (item.kind === "multi") return <fieldset key={name} className="research-checks">
      <legend>{text}</legend>
      {item.choices?.map((choice) => <label key={choice.value}>
        <input type="checkbox" name={name} value={choice.value}
          defaultChecked={Array.isArray(value) && value.includes(choice.value)} />{choice.text ?? label(locale, choice.value)}
      </label>)}
    </fieldset>;
    return <div className="field" key={name}>
      <label htmlFor={key}>{text}</label>
      {item.kind === "select" ? <select id={key} name={name} required={item.required}
        defaultValue={String(value ?? item.choices?.[0]?.value ?? "")}>
        {item.choices?.map((choice) => <option value={choice.value} key={choice.value}>
          {choice.text ?? label(locale, choice.value)}
        </option>)}
      </select> : item.kind === "long" ? <textarea id={key} name={name} rows={3}
        maxLength={item.limit} defaultValue={String(value ?? "")} required={item.required} /> :
        <input id={key} name={name} type={item.kind === "number" || item.kind === "date" ? item.kind : "text"}
          inputMode={item.kind === "decimal" ? "decimal" : undefined}
          pattern={item.kind === "decimal" ? "-?[0-9]+([.,][0-9]+)?" : undefined}
          min={item.min} max={item.max} maxLength={item.limit} defaultValue={String(value ?? "")}
          required={item.required} />}
    </div>;
  })}</>;
}

export function BuilderForm({ locale, fields, more = [], values = {}, submit, button }: {
  locale: Locale; fields: Field[]; more?: Field[]; values?: Values;
  submit: (values: Values) => Promise<boolean> | boolean; button?: string;
}) {
  const [busy, setBusy] = useState(false);
  async function handle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      await submit(collect(new FormData(event.currentTarget), [...fields, ...more]));
    } finally {
      setBusy(false);
    }
  }
  return <form method="post" className="fields builder-form" aria-busy={busy} onSubmit={(event) => void handle(event)}>
    <Controls locale={locale} fields={fields} values={values} />
    {!!more.length && <details className="founder-details">
      <summary>{label(locale, "more")}</summary>
      <div className="fields"><Controls locale={locale} fields={more} values={values} /></div>
    </details>}
    <button className="button button-primary button-small form-submit" disabled={busy}>{button ?? label(locale, "save")}</button>
  </form>;
}

export function BuilderAlert({ code, locale }: { code: string; locale: Locale }) {
  return <p role="alert" className="notice failure">
    {hasBuilderLabel(code) ? label(locale, code) : founderError(locale, code)}
  </p>;
}
