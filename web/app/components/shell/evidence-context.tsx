import { Info, TriangleAlert } from "lucide-react";
import { isPhase1BArchiveReplay, isSyntheticTerminalFixture, realSealedDatasetLabel } from "../../dashboard-config";
import { cn } from "../../lib/cn";

/**
 * What kind of data this deployment serves, on every page, in one line, with the full limits one
 * click away. The wording and the status landmarks are the same contract the acceptance smokes
 * read (deploy/cloudrun/smoke.py, scripts/smoke-phase1a/1b, smoke-terminal-lite); only the layout
 * changed. Nothing here grants or withholds anything.
 */
function ContextBar({ label, tone, headline, summary, children }: {
  label: string; tone: "warning" | "accent"; headline: string; summary: string; children: React.ReactNode;
}) {
  const Icon = tone === "warning" ? TriangleAlert : Info;
  return (
    <aside role="status" aria-label={label} className="border-b border-line-subtle bg-surface/40 px-4 lg:px-6">
      <details className="disclosure group">
        <summary className="flex min-h-9 flex-wrap items-center gap-x-3 gap-y-1 py-1.5 text-xs">
          <span className={cn(
            "inline-flex items-center gap-1.5 rounded-sm border px-1.5 py-px text-2xs font-semibold tracking-wide",
            tone === "warning" ? "border-warning/35 bg-warning-soft text-warning-fg" : "border-accent/35 bg-accent-soft text-accent-fg",
          )}>
            <Icon aria-hidden="true" className="size-3.5" />
            <strong className="font-semibold">{headline}</strong>
          </span>
          <span className="hidden min-w-0 flex-1 text-fg-muted sm:block">{summary}</span>
          <span className="inline-flex items-center gap-1 text-2xs font-medium text-accent-fg">
            <svg className="chev size-3" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M6 4l4 4-4 4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
            Data limits
          </span>
        </summary>
        <div className="max-w-4xl space-y-1.5 pb-3 pl-1 text-xs text-fg-muted [&_p]:m-0">{children}</div>
      </details>
    </aside>
  );
}

export function EvidenceContext() {
  if (isPhase1BArchiveReplay()) {
    const probe = isSyntheticTerminalFixture();
    return (
      <ContextBar label="Archive replay limits" tone={probe ? "warning" : "accent"}
        headline={`${probe ? "SYNTHETIC PROBE" : "PUBLIC TRADE ARCHIVE"} · BTCUSDT · READ ONLY`}
        summary="One UTC day of event-time bars; publication lag unknown.">
        <p>One UTC day of event-time bars. Publication lag is unknown. Strategy scoring, verified trading costs and net profitability are unavailable.</p>
        <p>Holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  const real = realSealedDatasetLabel();
  if (isSyntheticTerminalFixture() && real) {
    return (
      <ContextBar label="Mixed evidence terminal limits" tone="accent"
        headline="MIXED EVIDENCE · READ ONLY"
        summary="SYNTHETIC DATA fixture windows + REAL sealed dataset (one historical day). Not live data.">
        <p>The BTC/ETH/SOL research windows and stored studies are generated fixtures, not market data. The series{" "}
          <code>{real}</code> is real Bybit V5 public REST history (BTCUSDT perpetual, one UTC day, retrospective T1:
          no historical knowledge time, never a performance claim). It is not live data.</p>
        <p>Trading costs and net profitability are unavailable. Holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  if (isSyntheticTerminalFixture()) {
    return (
      <ContextBar label="Synthetic research terminal limits" tone="warning"
        headline="SYNTHETIC DATA · RESEARCH FIXTURE · READ ONLY"
        summary="Generated BTCUSDT bars; gross results only. Not market data.">
        <p>Generated BTCUSDT bars and stored gross results demonstrate the research workflow. Trading costs and net profitability are unavailable. Holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  if (process.env.TRADE_PLATFORM_LITE === "1") {
    return (
      <ContextBar label="Research Terminal Lite limits" tone="accent"
        headline="RESEARCH TERMINAL LITE · REAL HISTORICAL EVIDENCE · READ ONLY"
        summary="Bounded, verified public archive subset; historical bars, not live prices.">
        <p>BTC, ETH and SOL charts use a bounded, verified public archive subset. These are historical event-time bars; timing eligibility and profitability are not established.</p>
        <p>Study results, trials, trades and performance are unavailable in this environment. Comparison requires imported study evidence. Research commands, holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  return null;
}
