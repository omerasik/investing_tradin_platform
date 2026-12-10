import { AppShell } from "../components/app-shell";
import { isPhase1BArchiveReplay, isSyntheticTerminalFixture, loadDashboardConfig, realSealedDatasetLabel } from "../dashboard-config";

export default function ProtectedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const config = loadDashboardConfig();
  return <AppShell environment={config.environment}>
    {isPhase1BArchiveReplay() ? (
      <aside className="panel margin-bottom-24" role="status" aria-label="Archive replay limits">
        <strong>{isSyntheticTerminalFixture() ? "SYNTHETIC PROBE" : "PUBLIC TRADE ARCHIVE"} · BTCUSDT · READ ONLY</strong>
        <p>One UTC day of event-time bars. Publication lag is unknown. Strategy scoring, verified trading costs and net profitability are unavailable.</p>
        <p>Holdout access, paper execution, brokers and live trading are disabled.</p>
      </aside>
    ) : isSyntheticTerminalFixture() && realSealedDatasetLabel() ? (
      <aside className="panel margin-bottom-24" role="status" aria-label="Mixed evidence terminal limits">
        <strong>MIXED EVIDENCE · SYNTHETIC DATA fixture windows + REAL sealed dataset · READ ONLY</strong>
        <p>The BTC/ETH/SOL research windows and stored studies are generated fixtures, not market data. The series
          {" "}<code>{realSealedDatasetLabel()}</code> is real Bybit V5 public REST history (BTCUSDT perpetual, one UTC day, retrospective T1:
          no historical knowledge time, never a performance claim). It is not live data.</p>
        <p>Trading costs and net profitability are unavailable. Holdout access, paper execution, brokers and live trading are disabled.</p>
      </aside>
    ) : isSyntheticTerminalFixture() ? (
      <aside className="panel margin-bottom-24" role="status" aria-label="Synthetic research terminal limits">
        <strong>SYNTHETIC DATA · RESEARCH FIXTURE · READ ONLY</strong>
        <p>Generated BTCUSDT bars and stored gross results demonstrate the research workflow. Trading costs and net profitability are unavailable. Holdout access, paper execution, brokers and live trading are disabled.</p>
      </aside>
    ) : process.env.TRADE_PLATFORM_LITE === "1" ? (
      <aside className="panel margin-bottom-24" role="status" aria-label="Research Terminal Lite limits">
        <strong>RESEARCH TERMINAL LITE · REAL HISTORICAL EVIDENCE · READ ONLY</strong>
        <p>BTC, ETH and SOL charts use a bounded, verified public archive subset. These are historical event-time bars; timing eligibility and profitability are not established.</p>
        <p>Study results, trials, trades and performance are unavailable in this environment. Comparison requires imported study evidence. Research commands, holdout access, paper execution, brokers and live trading are disabled.</p>
      </aside>
    ) : null}
    {children}
  </AppShell>;
}
