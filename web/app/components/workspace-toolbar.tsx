import React from "react";
import { QualityStateBadge } from "./quality-state-badge";
import { utc } from "../lib/data-access";
import { readableTimestamp } from "../lib/format-decimal";

/** The page header: title, its state, one line on what the page is for and when it was read. */
export function WorkspaceToolbar({
  title,
  subtitle,
  status,
  statusLabel,
  asOf,
  actions,
  meta,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  status?: string;
  statusLabel?: string;
  asOf?: string;
  actions?: React.ReactNode;
  /** Extra context shown beside the state, e.g. a claim ceiling. Not a quality verdict. */
  meta?: React.ReactNode;
}) {
  return (
    <header className="ui mb-5 flex flex-wrap items-start justify-between gap-x-6 gap-y-3" aria-label={typeof title === "string" ? `${title} Workspace Toolbar` : undefined}>
      <div className="min-w-0 max-w-[92ch]">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="ui m-0 text-xl font-semibold tracking-[-0.01em] text-fg">{title}</h1>
          {status && <QualityStateBadge status={status} label={statusLabel} />}
          {meta}
        </div>
        {subtitle && <p className="ui m-0 mt-1 text-sm text-fg-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {asOf && (
          <p className="ui m-0 text-xs text-fg-subtle">
            Read <time className="num" dateTime={asOf} title={utc(asOf)}>{readableTimestamp(asOf)?.text ?? utc(asOf)}</time>
          </p>
        )}
        {actions && <div className="flex items-center gap-2">{actions}</div>}
      </div>
    </header>
  );
}
