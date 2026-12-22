import React from "react";
import { cn } from "../../lib/cn";
import { statusMeaning, type Tone } from "../../lib/status-language";

export const TONE_CLASS: Record<Tone, string> = {
  positive: "bg-positive-soft text-positive-fg",
  negative: "bg-negative-soft text-negative-fg",
  warning: "bg-warning-soft text-warning-fg",
  blocked: "bg-blocked-soft text-blocked-fg",
  neutral: "bg-neutral-soft text-neutral-fg",
  accent: "bg-accent-soft text-accent-fg",
};

const DOT_CLASS: Record<Tone, string> = {
  positive: "bg-positive", negative: "bg-negative", warning: "bg-warning",
  blocked: "bg-blocked", neutral: "bg-fg-subtle", accent: "bg-accent",
};

/** A compact label. Tone is never the only signal: the text always carries the meaning. */
export function Badge({ tone = "neutral", children, className, dot = false, mono = false, wrap = false, ...rest }:
  React.HTMLAttributes<HTMLSpanElement> & { tone?: Tone; dot?: boolean; mono?: boolean; wrap?: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex max-w-full items-center gap-1.5 rounded-sm px-1.5 py-0.5 text-xs font-medium leading-4",
        mono && "font-mono",
        TONE_CLASS[tone], className,
      )}
      {...rest}
    >
      {dot ? <span aria-hidden="true" className={cn("size-1.5 shrink-0 rounded-full", DOT_CLASS[tone])} /> : null}
      <span className={wrap ? "break-words" : "truncate"}>{children}</span>
    </span>
  );
}

/**
 * A canonical state in reader language: a coloured dot and its words. The exact code stays in
 * ``data-state`` and the tooltip, and is printed beside the words when ``showCode`` is set.
 */
export function StatusPill({ status, label, tone, showCode = false, className, wrap = false }:
  { status: string | null | undefined; label?: string; tone?: Tone; showCode?: boolean; className?: string; wrap?: boolean }) {
  const meaning = statusMeaning(status);
  const text = label ?? meaning.label;
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-2 text-sm", className)} data-state={meaning.code} title={meaning.code}>
      <span className="inline-flex min-w-0 items-center gap-1.5">
        <span aria-hidden="true" className={cn("size-[7px] shrink-0 rounded-full", DOT_CLASS[tone ?? meaning.tone])} />
        <span className={wrap ? "break-words" : "truncate"}>{text}</span>
      </span>
      {showCode && text.toUpperCase() !== meaning.code ? (
        <code className={cn(wrap ? "break-all" : "truncate", "text-2xs text-fg-subtle")}>{meaning.code}</code>
      ) : null}
    </span>
  );
}
