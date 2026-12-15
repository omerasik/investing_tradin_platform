import React from "react";
import { cn } from "../../lib/cn";

/**
 * The workstation surface: a flat, bordered region with an optional compact header.
 * ``as`` keeps the landmark the content needs (article for a self-contained evidence view).
 */
export function Panel({
  as: Tag = "section", title, titleId, description, actions, children, className, bodyClassName, headingLevel = 2, ...rest
}: {
  as?: "section" | "article" | "div" | "aside";
  title?: React.ReactNode;
  titleId?: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  headingLevel?: 2 | 3;
} & Omit<React.HTMLAttributes<HTMLElement>, "title">) {
  const Heading = headingLevel === 2 ? "h2" : "h3";
  return (
    <Tag className={cn("ui min-w-0 rounded-lg border border-line bg-surface", className)} {...rest}>
      {title || actions ? (
        <header className="ui flex min-h-10 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-line-subtle px-4 py-2">
          <div className="min-w-0">
            {title ? (
              <Heading id={titleId} className="ui m-0 flex items-center gap-2 text-sm font-semibold tracking-normal normal-case text-fg">
                {title}
              </Heading>
            ) : null}
            {description ? <p className="ui m-0 mt-0.5 text-xs text-fg-subtle normal-case tracking-normal">{description}</p> : null}
          </div>
          {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
        </header>
      ) : null}
      <div className={cn("p-4", bodyClassName)}>{children}</div>
    </Tag>
  );
}

/** One labelled financial or evidence value. Missing values stay words, never zero. */
export function Metric({ label, value, hint, className, valueClassName }:
  { label: React.ReactNode; value: React.ReactNode; hint?: React.ReactNode; className?: string; valueClassName?: string }) {
  return (
    <div className={cn("min-w-0", className)}>
      <div className="text-2xs font-medium uppercase tracking-wider text-fg-subtle">{label}</div>
      <div className={cn("num mt-0.5 truncate text-sm font-semibold text-fg", valueClassName)}>{value}</div>
      {hint ? <div className="mt-0.5 text-2xs text-fg-subtle">{hint}</div> : null}
    </div>
  );
}

/** An honest empty / unavailable / blocked state: what is missing and why, never a blank area. */
export function StateNotice({ title, children, tone = "neutral", icon, className, role }:
  { title: React.ReactNode; children?: React.ReactNode; tone?: "neutral" | "warning" | "negative" | "blocked";
    icon?: React.ReactNode; className?: string; role?: string }) {
  const toneClass = {
    neutral: "border-line bg-surface-inset",
    warning: "border-warning/35 bg-warning-soft",
    negative: "border-negative/35 bg-negative-soft",
    blocked: "border-blocked/35 bg-blocked-soft",
  }[tone];
  return (
    <div role={role} className={cn("flex gap-3 rounded-md border px-3 py-2.5 text-xs", toneClass, className)}>
      {icon ? <div className="mt-0.5 shrink-0 text-fg-muted [&_svg]:size-4">{icon}</div> : null}
      <div className="min-w-0">
        <div className="font-semibold text-fg">{title}</div>
        {children ? <div className="mt-0.5 text-fg-muted">{children}</div> : null}
      </div>
    </div>
  );
}

/** Expandable technical detail: exact codes, hashes and identities, out of the way until asked for. */
export function TechnicalDetails({ summary = "Technical details", children, className, open }:
  { summary?: React.ReactNode; children: React.ReactNode; className?: string; open?: boolean }) {
  return (
    <details className={cn("disclosure group rounded-md border border-line-subtle bg-surface-inset", className)} open={open}>
      <summary className="flex items-center gap-2 px-3 py-2 text-xs font-medium text-fg-muted hover:text-fg">
        <svg className="chev size-3.5" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M6 4l4 4-4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
        {summary}
      </summary>
      <div className="border-t border-line-subtle px-3 py-2.5 text-xs text-fg-muted">{children}</div>
    </details>
  );
}

export function Kbd({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <kbd className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded-sm border border-line bg-surface-2 px-1 font-sans text-2xs font-medium text-fg-subtle", className)}>
      {children}
    </kbd>
  );
}
