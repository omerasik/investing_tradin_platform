import React from "react";
import { cn } from "../../lib/cn";

export const inputClass = "ui h-9 max-lg:scroll-mb-20 w-full min-w-0 rounded-md border bg-surface-inset px-2 text-sm text-fg num placeholder:text-fg-subtle";

/** One typed value of a calculator. Text in, text out: the control keeps exactly what was typed. */
export function NumberField({ id, label, unit, hint, placeholder, value, onChange, problems, numeric = true, maxLength = 40 }: {
  id: string; label: string; unit?: string; hint?: string; placeholder?: string; value: string;
  onChange: (value: string) => void; problems: string[]; numeric?: boolean; maxLength?: number;
}) {
  const described = [hint ? `${id}-hint` : null, problems.length ? `${id}-problem` : null].filter(Boolean).join(" ");
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">
        {label}{unit ? <span className="text-fg-subtle"> ({unit})</span> : null}
      </label>
      <input
        id={id} data-testid={id} type="text" inputMode={numeric ? "decimal" : "text"} autoComplete="off" spellCheck={false} maxLength={maxLength}
        className={cn(inputClass, problems.length ? "border-negative" : "border-line")} value={value} placeholder={placeholder}
        aria-invalid={problems.length > 0} aria-describedby={described || undefined} onChange={(event) => onChange(event.target.value)}
      />
      {hint ? <p id={`${id}-hint`} className="ui m-0 mt-1 text-2xs text-fg-subtle">{hint}</p> : null}
      {problems.length ? <p id={`${id}-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{problems.join(" ")}</p> : null}
    </div>
  );
}
