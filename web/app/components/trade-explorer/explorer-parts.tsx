import React from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { StateNotice } from "../ui/panel";
import { ResearchStatusBadge } from "../research-status-badge";
import type { EvidenceResult } from "../../operator-contracts";

/** Strategy Lab → Backtest Results → Trade Ledger → (Trade) trail; the current step is not a link. */
export function ExplorerBreadcrumb({ steps }: { steps: Array<{ label: string; href?: string }> }) {
  return (
    <nav aria-label="Trade Explorer path" className="ui mb-2 text-2xs text-fg-subtle">
      <ol className="m-0 flex list-none flex-wrap items-center gap-x-1.5 gap-y-0.5 p-0">
        {steps.map((step, index) => (
          <li key={step.label} className="flex items-center gap-1.5">
            {index > 0 ? <span aria-hidden="true">/</span> : null}
            {step.href ? <Link href={step.href} className="text-accent-fg hover:underline">{step.label}</Link>
              : <span aria-current="page" className="font-medium text-fg-muted">{step.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** What a reader may and may not conclude from this evidence: always visible beside the numbers. */
export function TierBanner({ classification, tier, ceiling, claim }: {
  classification: string; tier: string | null; ceiling: string | null; claim: string | null;
}) {
  return (
    <StateNotice tone="warning" title={<span className="flex flex-wrap items-center gap-2">
      <ResearchStatusBadge classification={classification} />
      <span data-testid="tier-banner-tier">Evidence tier {tier ?? "UNAVAILABLE"}</span>
    </span>} role="note" className="mb-4 [overflow-wrap:anywhere]">
      <span data-testid="tier-banner-ceiling">Claim ceiling: {ceiling ?? "UNAVAILABLE"}.</span>{" "}
      {claim ?? "No claim recorded."} Research only: not a performance claim, not a recommendation and never execution authority.
    </StateNotice>
  );
}

/** An unavailable, empty, blocked or errored read: the reason in words, and a retry that reloads this view. */
export function EvidenceProblem({ title, result, reason, retryHref }: {
  title: string; result?: EvidenceResult<unknown>; reason?: string; retryHref: string;
}) {
  const detail = reason ?? (result && result.state !== "AVAILABLE" ? `${result.state}: ${result.detail}` : "UNAVAILABLE");
  const tone = result?.state === "ERROR" ? "negative" : result?.state === "EXTERNAL_BLOCKED" ? "blocked" : "warning";
  return (
    <div data-testid="evidence-problem" role="status">
      <StateNotice tone={tone} title={title}>
        <p className="m-0">{detail}</p>
        <p className="m-0 mt-2">
          <Link href={retryHref} prefetch={false} className="inline-flex items-center gap-1.5 text-accent-fg hover:underline">
            <RefreshCw aria-hidden="true" className="size-3.5" />Retry
          </Link>
        </p>
      </StateNotice>
    </div>
  );
}
