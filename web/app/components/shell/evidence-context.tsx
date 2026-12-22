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
  return (
    <aside role="status" aria-label={label} className={cn("ui border-b px-4 lg:px-6", tone === "warning" ? "border-warning/25 bg-warning-soft" : "border-line-subtle bg-surface-2")}>
      <details className="disclosure group">
        <summary className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-0.5 py-1.5 text-xs">
          <strong className={cn("font-semibold", tone === "warning" ? "text-warning-fg" : "text-fg")}>{headline}</strong>
          <span className="hidden min-w-0 flex-1 text-fg-muted sm:block">{summary}</span>
          <span className="ml-auto inline-flex items-center gap-1 text-fg-muted group-hover:text-fg">
            Data limits
            <svg className="chev size-3" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M6 4l4 4-4 4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </span>
        </summary>
        <div className="max-w-[90ch] space-y-1.5 pb-3 text-sm text-fg-muted [&_p]:m-0">{children}</div>
      </details>
    </aside>
  );
}

export function EvidenceContext() {
  if (isPhase1BArchiveReplay()) {
    const probe = isSyntheticTerminalFixture();
    return (
      <ContextBar label="Archive replay limits" tone={probe ? "warning" : "accent"}
        headline={probe ? "SYNTHETIC PROBE" : "PUBLIC TRADE ARCHIVE"}
        summary="BTCUSDT, one UTC day of event-time bars. When each bar was published is unknown.">
        <p>One UTC day of event-time bars. Publication lag is unknown. Strategy scoring, verified trading costs and net profitability are unavailable.</p>
        <p>Holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  const real = realSealedDatasetLabel();
  if (isSyntheticTerminalFixture() && real) {
    return (
      <ContextBar label="Mixed evidence terminal limits" tone="accent"
        headline="MIXED DATA"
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
        headline="SYNTHETIC DATA"
        summary="These prices and results were generated to show how the platform works. They are not market data.">
        <p>Generated BTCUSDT bars and stored gross results demonstrate the research workflow. Trading costs and net profitability are unavailable. Holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  if (process.env.TRADE_PLATFORM_LITE === "1") {
    return (
      <ContextBar label="Research Terminal Lite limits" tone="accent"
        headline="REAL HISTORICAL DATA"
        summary="A verified subset of public archives. Historical bars, not live prices.">
        <p>BTC, ETH and SOL charts use a bounded, verified public archive subset. These are historical event-time bars; timing eligibility and profitability are not established.</p>
        <p>Study results, trials, trades and performance are unavailable in this environment. Comparison requires imported study evidence. Research commands, holdout access, paper execution, brokers and live trading are disabled.</p>
      </ContextBar>
    );
  }
  return null;
}
