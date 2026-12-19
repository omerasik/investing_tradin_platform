import React from "react";
import { cn } from "../../lib/cn";
import { reasonText, type SectionState } from "../../lib/performance-analytics";
import { StateNotice } from "../ui/panel";

/** COMPLETE / PARTIAL / UNAVAILABLE (or NOT CONFIGURED): always words, never colour alone. */
export function SectionBadge({ state, label }: { state: SectionState | string; label?: string }) {
  const text = label ?? state.replaceAll("_", " ");
  return <span className={cn("badge", `perf-state-${state.toLowerCase()}`)} data-testid={`state-${state.toLowerCase()}`}>{text}</span>;
}

/** The reason one section is disabled; the other sections stay usable. */
export function SectionUnavailable({ title, state, reason, detail, children }: {
  title: string; state: string; reason?: string | null; detail?: string | null; children?: React.ReactNode;
}) {
  return (
    <div data-testid="section-unavailable" role="status">
      <StateNotice tone={state === "NOT_CONFIGURED" ? "neutral" : "warning"} title={title}>
        <p className="m-0">{reasonText(reason)}</p>
        {detail ? <p className="m-0 mt-1 text-2xs">{detail}</p> : null}
        <p className="m-0 mt-1 text-2xs num [overflow-wrap:anywhere]" data-testid="reason-code">{reason ?? ""}</p>
        {children}
      </StateNotice>
    </div>
  );
}
