import { EvidenceReviewLinks } from "../../components/evidence-review-links";
import { WatchlistGateView, WatchlistStubBanner } from "../../components/watchlist-gate-view";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { getTerminalOverview, getWorkspaceContext, stateText } from "../../lib/data-access";
import { parseWatchlistGate } from "../../lib/watchlist-gate";

export const dynamic = "force-dynamic";

export default async function WatchlistPage() {
  const ctx = await getWorkspaceContext();
  const result = await getTerminalOverview(ctx);
  const gate = result.state === "AVAILABLE" ? parseWatchlistGate(result.value) : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar
        title="Research Watch List (OR-9)"
        subtitle="Status of the owner review point that decides which candidates are watched. Preparation only; read only."
        status={gate ? "AVAILABLE" : "UNAVAILABLE"}
        statusLabel={gate ? `OR-9 ${gate.status}` : "UNAVAILABLE"}
        asOf={ctx.evidenceTime}
      />
      <EvidenceReviewLinks current="watchlist" />
      <WatchlistStubBanner />
      <WatchlistGateView gate={gate} />
      {result.state !== "AVAILABLE" && <p className="empty-state" role="status">{stateText(result)}</p>}
    </div>
  );
}
