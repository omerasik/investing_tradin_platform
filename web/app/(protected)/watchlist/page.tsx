import React from "react";
import Link from "next/link";
import { cookies } from "next/headers";
import { WatchlistGateView } from "../../components/watchlist-gate-view";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { ScreenerResults } from "../../components/screener/screener-results";
import { buttonClass } from "../../components/ui/button";
import { getTerminalOverview, getWorkspaceContext, stateText } from "../../lib/data-access";
import { SCREENER_METRICS, WATCHLIST_COOKIE, compareQuery, parseScreenerQuery, parseWatchlist, watchQuery } from "../../lib/research-screener";
import { getScreener } from "../../lib/research-screener-data";
import { parseWatchlistGate } from "../../lib/watchlist-gate";

export const dynamic = "force-dynamic";
export const metadata = { title: "Watchlist" };

export default async function WatchlistPage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const q = watchQuery(parseScreenerQuery((await searchParams) ?? {}, SCREENER_METRICS));
  const ctx = await getWorkspaceContext();
  const watchedIds = parseWatchlist((await cookies()).get(WATCHLIST_COOKIE)?.value);
  const [overview, result, compareResult] = await Promise.all([
    getTerminalOverview(ctx),
    watchedIds.length > 0 ? getScreener(ctx, q, watchedIds) : null,
    q.compare.length > 0 ? getScreener(ctx, compareQuery(q), q.compare) : null,
  ]);
  const gate = overview.state === "AVAILABLE" ? parseWatchlistGate(overview.value) : null;

  return (
    <div className="workspace-container" data-testid="watchlist-page">
      <WorkspaceToolbar title="Watchlist" asOf={ctx.evidenceTime}
        subtitle="The companies you starred, with their latest annual figures. The list is kept in this browser only."
        actions={<Link href="/instruments/screener" className={buttonClass()}>Find companies</Link>} />
      <ScreenerResults q={q} result={result} watchedIds={watchedIds} compareResult={compareResult} />
      <WatchlistGateView gate={gate} problem={overview.state === "AVAILABLE" ? null : stateText(overview)} />
    </div>
  );
}
