import React from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { StateNotice } from "../ui/panel";
import { reasonText } from "../../lib/research-reasons";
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

/** What a reader may and may not conclude from these figures. The recorded codes are in the tooltip and in the details below. */
export function EvidenceNote({ tier, ceiling, claim }: { tier: string | null; ceiling: string | null; claim: string | null }) {
  const sentences = [claim, ceiling].filter((code): code is string => code !== null).map(reasonText);
  return (
    <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted" data-testid="evidence-note" data-tier={tier ?? "UNAVAILABLE"} title={[tier, ceiling, claim].filter(Boolean).join(", ") || undefined}>
      {sentences.length > 0 ? sentences.join(" ") : "What these figures may be used for is not recorded."}
    </p>
  );
}

/** An unavailable, empty, blocked or errored read: the reason in words, and a retry that reloads this view. */
export function EvidenceProblem({ title, result, reason, retryHref }: {
  title: string; result?: EvidenceResult<unknown>; reason?: string; retryHref: string;
}) {
  const detail = reason ?? (result && result.state !== "AVAILABLE" ? result.detail : null);
  const tone = result?.state === "ERROR" ? "negative" : result?.state === "EXTERNAL_BLOCKED" ? "blocked" : "warning";
  return (
    <div data-testid="evidence-problem" data-state={result?.state} role="status">
      <StateNotice tone={tone} title={title}>
        <p className="ui m-0" title={detail ?? undefined}>{detail ? reasonText(detail) : "No reason was given."}</p>
        <p className="ui m-0 mt-2">
          <Link href={retryHref} prefetch={false} className="inline-flex items-center gap-1.5 text-accent-fg hover:underline">
            <RefreshCw aria-hidden="true" className="size-3.5" />Retry
          </Link>
        </p>
      </StateNotice>
    </div>
  );
}

/** What the chart library's licence asks to be shown beside every chart. */
export function ChartCredit() {
  return (
    <span>
      TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
      <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
    </span>
  );
}
