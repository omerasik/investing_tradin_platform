import React from "react";
import { cn } from "../../lib/cn";

/** Two or three options side by side, as radio buttons with the whole field as the target. */
export function Choice<T extends string>({ name, legend, options, value, onChange }: {
  name: string; legend: string; options: readonly (readonly [T, string])[]; value: string; onChange: (value: T) => void;
}) {
  return (
    <fieldset className="ui m-0 min-w-0 border-0 p-0">
      <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">{legend}</legend>
      <div className="flex gap-2">
        {options.map(([option, label]) => (
          <label key={option} className={cn(
            "flex min-h-9 flex-1 cursor-pointer items-center justify-center gap-2 rounded-md border px-3 py-1 text-sm font-medium",
            "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-accent",
            value === option ? "border-accent bg-accent-soft text-fg" : "border-line bg-surface-inset text-fg-muted",
          )}>
            <input type="radio" name={name} value={option} checked={value === option} onChange={() => onChange(option)}
              className="ui m-0 size-3.5 shrink-0 accent-accent" data-testid={`${name}-${option.toLowerCase()}`} />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
