import { Cloud, CircleHelp, FlaskConical, Laptop, Server } from "lucide-react";
import type { EnvironmentInfo } from "../../dashboard-config";
import { cn } from "../../lib/cn";

const PRESENTATION: Record<EnvironmentInfo["environment"], { label: string; icon: typeof Cloud; className: string }> = {
  HOSTED: { label: "Hosted", icon: Cloud, className: "text-accent-fg" },
  STAGING: { label: "Staging", icon: Server, className: "text-warning-fg" },
  PAPER: { label: "Paper environment", icon: Server, className: "text-accent-fg" },
  CI: { label: "CI", icon: FlaskConical, className: "text-fg-muted" },
  LOCAL: { label: "Local", icon: Laptop, className: "text-fg-muted" },
  UNKNOWN: { label: "Environment unknown", icon: CircleHelp, className: "text-warning-fg" },
};

/**
 * Where this dashboard runs, from server configuration or the platform's own runtime variables.
 * Never inferred from the URL; an unestablished environment says so.
 */
export function EnvironmentBadge({ info }: { info: EnvironmentInfo }) {
  const view = PRESENTATION[info.environment];
  const Icon = view.icon;
  const detail = `Environment: ${info.environment} (source: ${info.source}${info.detail ? `; ${info.detail}` : ""})`;
  return (
    <span
      className="inline-flex h-7 items-center gap-1.5 rounded-md border border-line px-2 text-2xs font-semibold"
      title={detail}
      data-environment={info.environment}
    >
      <Icon aria-hidden="true" className={cn("size-3.5", view.className)} />
      <span className="sr-only">{detail}</span>
      <span aria-hidden="true" className="hidden text-fg-muted md:inline">{view.label}</span>
    </span>
  );
}
