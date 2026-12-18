import React from "react";
import { cn } from "../../lib/cn";
import { statusMeaning, type Tone } from "../../lib/status-language";

export const TONE_CLASS: Record<Tone, string> = {
  positive: "bg-positive-soft text-positive-fg border-positive/30",
  negative: "bg-negative-soft text-negative-fg border-negative/35",
  warning: "bg-warning-soft text-warning-fg border-warning/35",
  blocked: "bg-blocked-soft text-blocked-fg border-blocked/35",
  neutral: "bg-neutral-soft text-neutral-fg border-line",
  accent: "bg-accent-soft text-accent-fg border-accent/35",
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
        "inline-flex max-w-full items-center gap-1.5 rounded-sm border px-1.5 py-px text-2xs font-semibold leading-4 tracking-wide",
        mono && "font-mono font-medium tracking-normal",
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
 * A canonical state shown in reader language with the exact code kept beside it
 * (``data-state`` and the visible code), e.g. "Awaiting authorization  EXTERNAL_BLOCKED".
 */
export function StatusPill({ status, label, showCode = true, className, wrap = false }:
  { status: string | null | undefined; label?: string; showCode?: boolean; className?: string; wrap?: boolean }) {
  const meaning = statusMeaning(status);
  const text = label ?? meaning.label;
  return (
    <span className={cn("inline-flex min-w-0 items-center gap-2", className)} data-state={meaning.code}>
      <Badge tone={meaning.tone} dot wrap={wrap}>{text}</Badge>
      {showCode && text.toUpperCase() !== meaning.code ? (
        <code className={cn(wrap ? "break-all" : "truncate", "text-2xs text-fg-subtle")}>{meaning.code}</code>
      ) : null}
    </span>
  );
}
