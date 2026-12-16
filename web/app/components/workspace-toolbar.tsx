import React from "react";
import { Clock } from "lucide-react";
import { QualityStateBadge } from "./quality-state-badge";
import { utc } from "../lib/data-access";

/** Compact page header: title, its state, one line of meaning and the evidence time. */
export function WorkspaceToolbar({
  title,
  subtitle,
  status,
  statusLabel,
  asOf,
  actions,
  meta,
}: {
  title: string;
  subtitle?: string;
  status?: string;
  statusLabel?: string;
  asOf?: string;
  actions?: React.ReactNode;
  /** Extra context shown beside the state, e.g. a claim ceiling. Not a quality verdict. */
  meta?: React.ReactNode;
}) {
  return (
    <header className="workspace-toolbar ui mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2" aria-label={`${title} Workspace Toolbar`}>
      <div className="min-w-0 max-w-4xl">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="workspace-title m-0 text-xl font-semibold tracking-tight text-fg">{title}</h1>
          {status && <QualityStateBadge status={status} label={statusLabel} />}
          {meta}
        </div>
        {subtitle && <p className="workspace-subtitle m-0 mt-1 text-xs text-fg-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {asOf && (
          <div className="workspace-asof flex items-center gap-1.5 text-2xs text-fg-subtle">
            <Clock aria-hidden="true" className="size-3.5" />
            <span className="asof-label">As of:</span>
            <time className="asof-time num font-mono text-fg-muted" dateTime={asOf}>{utc(asOf)}</time>
          </div>
        )}
        {actions && <div className="workspace-toolbar-actions flex items-center gap-2">{actions}</div>}
      </div>
    </header>
  );
}
