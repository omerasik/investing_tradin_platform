import Link from "next/link";
import React, { useId } from "react";
import { cn } from "../../lib/cn";
import { glossaryEntry } from "../../lib/glossary";

/**
 * A short hint on hover and keyboard focus. The trigger must be focusable (a link or a button), and
 * the hint is its description, so it is read out as well as shown. Pure CSS: nothing to hydrate.
 */
export function Tip({ hint, children, align = "center", className }: {
  hint: React.ReactNode; children: (describedBy: string) => React.ReactNode; align?: "start" | "center" | "end"; className?: string;
}) {
  const id = useId();
  return (
    <span className={cn("tip", align === "start" && "tip-start", align === "end" && "tip-end", className)}>
      {children(id)}
      <span role="tooltip" id={id} className="tip-body">{hint}</span>
    </span>
  );
}

/** A glossary term in running text or a label: the definition on hover or focus, the full list one click away. */
export function Term({ id, children, align }: { id: string; children?: React.ReactNode; align?: "start" | "center" | "end" }) {
  const entry = glossaryEntry(id);
  if (!entry) return <>{children ?? id}</>;
  return (
    <Tip hint={entry.definition} align={align}>
      {(describedBy) => (
        <Link href={`/learn#${entry.id}`} aria-describedby={describedBy}
          className="ui text-inherit underline decoration-line-strong decoration-dotted underline-offset-[3px] hover:decoration-fg-muted">
          {children ?? entry.term}
        </Link>
      )}
    </Tip>
  );
}
