import React from "react";
import { cn } from "../../lib/cn";
import { inputClass } from "./number-field";

/** One line of typed text or a date, with its hint and what is wrong with it. */
export function TextField({ id, label, hint, value, maxLength, type = "text", max, placeholder, list, problem, onChange }: {
  id: string; label: string; hint?: string; value: string; maxLength?: number; type?: "text" | "date"; max?: string; placeholder?: string; list?: readonly string[]; problem?: string;
  onChange: (value: string) => void;
}) {
  const described = [hint ? `${id}-hint` : null, problem ? `${id}-problem` : null].filter(Boolean).join(" ");
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">{label}</label>
      <input id={id} data-testid={id} type={type} value={value} max={max} maxLength={maxLength} placeholder={placeholder} autoComplete="off" list={list?.length ? `${id}-list` : undefined}
        className={cn(inputClass, "font-sans", problem ? "border-negative" : "border-line")} aria-invalid={Boolean(problem)} aria-describedby={described || undefined} onChange={(event) => onChange(event.target.value)} />
      {list?.length ? <datalist id={`${id}-list`}>{list.map((item) => <option key={item} value={item} />)}</datalist> : null}
      {hint ? <p id={`${id}-hint`} className="ui m-0 mt-1 text-2xs text-fg-subtle">{hint}</p> : null}
      {problem ? <p id={`${id}-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{problem}</p> : null}
    </div>
  );
}

/** A longer note in the reader's own words. */
export function TextArea({ id, label, hint, value, problem, onChange }: { id: string; label: string; hint: string; value: string; problem?: string; onChange: (value: string) => void }) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">{label}</label>
      <textarea id={id} data-testid={id} rows={3} maxLength={1000} value={value} aria-invalid={Boolean(problem)} aria-describedby={`${id}-hint${problem ? ` ${id}-problem` : ""}`} onChange={(event) => onChange(event.target.value)}
        className={cn("ui w-full resize-y rounded-md border bg-surface-inset px-2 py-1.5 text-sm text-fg", problem ? "border-negative" : "border-line")} />
      <p id={`${id}-hint`} className="ui m-0 mt-1 text-2xs text-fg-subtle">{hint}</p>
      {problem ? <p id={`${id}-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{problem}</p> : null}
    </div>
  );
}
