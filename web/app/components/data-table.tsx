import React from "react";
import { cn } from "../lib/cn";

/**
 * UX-2: the one research and market table. Every table renders through the UX-1 workstation
 * styles (``.wt``): dense rows, tabular figures, a sticky header, a named keyboard-scrollable
 * region, and on phones a pinned first column so a row stays identifiable while scrolling.
 * Presentation only: cell values are rendered exactly as the caller passes them.
 */
export function DataTable({
  children,
  caption,
  className,
  ariaLabel,
  pinFirstColumn = true,
  captionHidden = false,
  testId,
}: {
  children: React.ReactNode;
  caption?: string;
  className?: string;
  ariaLabel?: string;
  /** Keep the first column in view while the table scrolls sideways on narrow screens. */
  pinFirstColumn?: boolean;
  /** The heading above already says what the table is: keep the caption for assistive technology only. */
  captionHidden?: boolean;
  testId?: string;
}) {
  return (
    <div
      className={cn("data-table-region table-scroll scroll-thin ui mb-4 rounded-md border border-line bg-surface", className)}
      tabIndex={0}
      role="region"
      aria-label={ariaLabel ?? caption ?? "Data Table"}
    >
      <table className={cn("wt ui", pinFirstColumn && "wt-pin")} data-testid={testId}>
        {caption && <caption className={captionHidden ? "sr-only" : "wt-caption"}>{caption}</caption>}
        {children}
      </table>
    </div>
  );
}

/**
 * A hash or identifier cell value: monospace, shortened to 12 characters, the full value kept
 * in the tooltip and in the selectable text for screen readers and copying.
 */
export function IdText({ value, length = 12, className }: { value: string | null | undefined; length?: number; className?: string }) {
  if (!value) return <span className="text-fg-subtle">UNAVAILABLE</span>;
  const short = value.length > length ? value.slice(0, length) : value;
  return (
    <code className={cn("num whitespace-nowrap text-2xs", className)} title={value}>
      {short}
      {short !== value ? <span aria-hidden="true">&hellip;</span> : null}
      {short !== value ? <span className="sr-only">{value.slice(length)}</span> : null}
    </code>
  );
}
