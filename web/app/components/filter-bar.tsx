import React from "react";
import Link from "next/link";
import { buttonClass } from "./ui/button";

/** A label above its control, and the control itself, shared by every filter. */
export const FILTER_FIELD = "flex min-w-0 flex-col gap-1";
export const FILTER_LABEL = "text-xs font-medium text-fg-muted";
export const FILTER_INPUT = "ui h-8 min-w-0 rounded-md border border-line bg-surface px-2.5 text-sm text-fg";

export type FilterOption = {
  label: string;
  value: string;
};

export type FilterGroup = {
  id: string;
  name: string;
  label: string;
  options: FilterOption[];
  defaultValue?: string;
};

export function FilterBar({
  groups = [],
  children,
  resetHref,
  ariaLabel = "Filter Options",
  submitLabel = "Apply",
}: {
  groups?: FilterGroup[];
  children?: React.ReactNode;
  resetHref?: string;
  ariaLabel?: string;
  submitLabel?: string;
}) {
  return (
    <form method="GET" className="ui mb-4 flex flex-wrap items-end justify-between gap-x-4 gap-y-3" aria-label={ariaLabel}>
      <div className="flex min-w-0 flex-1 basis-full flex-wrap items-end gap-3.5 sm:basis-0">
        {children}
        {groups.map((group) => (
          <div key={group.id} className={FILTER_FIELD}>
            <label htmlFor={group.id} className={FILTER_LABEL}>
              {group.label}
            </label>
            <select
              id={group.id}
              name={group.name}
              defaultValue={group.defaultValue ?? "ALL"}
              className={FILTER_INPUT}
            >
              {group.options.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        ))}
      </div>

      <div className="flex items-center gap-2">
        <button type="submit" className={buttonClass()}>
          {submitLabel}
        </button>
        {resetHref && (
          <Link href={resetHref} className={buttonClass()}>
            Reset
          </Link>
        )}
      </div>
    </form>
  );
}
