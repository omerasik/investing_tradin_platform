import React from "react";
import { cn } from "../lib/cn";

export type KeyValuePair = {
  key: string;
  label: string;
  value: React.ReactNode;
};

const COLUMNS = {
  1: "grid-cols-1",
  2: "grid-cols-1 sm:grid-cols-2",
  3: "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-2 lg:grid-cols-4",
} as const;

/** Labelled values in a dense grid; a missing value reads UNAVAILABLE, never blank or zero. */
export function KeyValueGrid({
  items,
  columns = 2,
}: {
  items: KeyValuePair[];
  columns?: 1 | 2 | 3 | 4;
}) {
  return (
    <dl className={cn(`key-value-grid key-value-grid-${columns}`, "ui my-3 grid gap-px overflow-hidden rounded-md border border-line-subtle bg-surface *:shadow-[0_0_0_1px_var(--color-line-subtle)]", COLUMNS[columns])}>
      {items.map((item) => (
        <div key={item.key} className="key-value-item min-w-0 bg-surface px-3 py-2">
          <dt className="key-value-label ui text-xs text-fg-subtle">{item.label}</dt>
          <dd className="key-value-value ui num m-0 mt-0.5 break-words text-sm text-fg">{item.value ?? "UNAVAILABLE"}</dd>
        </div>
      ))}
    </dl>
  );
}
