import type { EnvironmentInfo } from "../../dashboard-config";
import { cn } from "../../lib/cn";

const PRESENTATION: Record<EnvironmentInfo["environment"], { label: string; caution?: true }> = {
  HOSTED: { label: "Hosted" },
  STAGING: { label: "Staging", caution: true },
  PAPER: { label: "Paper" },
  CI: { label: "CI" },
  LOCAL: { label: "Local" },
  UNKNOWN: { label: "Environment unknown", caution: true },
};

/**
 * Where this dashboard runs, from server configuration or the platform's own runtime variables.
 * Never inferred from the URL; an unestablished environment says so.
 */
export function EnvironmentBadge({ info }: { info: EnvironmentInfo }) {
  const view = PRESENTATION[info.environment];
  const detail = `Environment: ${info.environment} (source: ${info.source}${info.detail ? `; ${info.detail}` : ""})`;
  return (
    <span className="hidden text-xs md:inline-flex" title={detail} data-environment={info.environment}>
      <span className="sr-only">{detail}</span>
      <span aria-hidden="true" className={cn(view.caution ? "font-medium text-warning-fg" : "text-fg-subtle")}>{view.label}</span>
    </span>
  );
}
