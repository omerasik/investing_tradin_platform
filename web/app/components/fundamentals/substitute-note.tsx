import React from "react";
import { SUBSTITUTE_TEXT, substitutesIn } from "../../lib/fundamentals-workspace";

/** Marks a figure for which a missing line was calculated from other reported lines. The note below the table says how. */
export function SubstituteMark({ codes }: { codes: string[] | undefined }) {
  const used = substitutesIn(codes);
  if (used.length === 0) return null;
  return <span className="ml-0.5 text-fg-muted" data-testid="substitute-mark" title={used.map((c) => SUBSTITUTE_TEXT[c]).join(" ")}><span aria-hidden="true">*</span><span className="sr-only"> (see note)</span></span>;
}

export function SubstituteNotes({ codes }: { codes: string[] }) {
  const used = substitutesIn(codes);
  if (used.length === 0) return null;
  return (
    <p className="ui m-0 mt-2 text-xs text-fg-muted" data-testid="substitute-notes">
      * Not reported as such by the company. {used.map((c) => SUBSTITUTE_TEXT[c]).join(" ")}
    </p>
  );
}
