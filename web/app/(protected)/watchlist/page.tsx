import React from "react";
import Link from "next/link";
import { cookies } from "next/headers";
import { WatchlistGateView } from "../../components/watchlist-gate-view";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { ScreenerResults } from "../../components/screener/screener-results";
import { buttonClass } from "../../components/ui/button";
import { PriceAlerts } from "../../components/price-alerts";
import { SharePriceTable, sharePriceSource } from "../../components/share-price-table";
import { Panel } from "../../components/ui/panel";
import { getPriceAlerts, getSharePriceBoard, getTerminalOverview, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { SCREENER_METRICS, WATCHLIST_COOKIE, compareQuery, parseScreenerQuery, watchQuery } from "../../lib/research-screener";
import { getScreener, getWatchlist } from "../../lib/research-screener-data";
import { parseWatchlistGate } from "../../lib/watchlist-gate";
import { titled } from "../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Watchlist");

export default async function WatchlistPage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const q = watchQuery(parseScreenerQuery((await searchParams) ?? {}, SCREENER_METRICS));
  const ctx = await getWorkspaceContext();
  const watchlist = await getWatchlist(ctx, (await cookies()).get(WATCHLIST_COOKIE)?.value);
  const [overview, result, compareResult, board, alerts] = await Promise.all([
    getTerminalOverview(ctx),
    watchlist.ids.length > 0 ? getScreener(ctx, q, watchlist.ids) : null,
    q.compare.length > 0 ? getScreener(ctx, compareQuery(q), q.compare) : null,
    watchlist.ids.length > 0 ? getSharePriceBoard(ctx) : null,
    getPriceAlerts(ctx),
  ]);
  const gate = overview.state === "AVAILABLE" ? parseWatchlistGate(overview.value) : null;

  const chart = board?.state === "AVAILABLE" && board.value.state === "AVAILABLE" ? board.value : null;
  const rows = chart ? watchlist.ids.flatMap((id) => chart.rows.filter((row) => row.instrument_id === id)) : [];
  const without = watchlist.ids.length - rows.length;

  return (
    <div className="workspace-container" data-testid="watchlist-page">
      <WorkspaceToolbar title="Watchlist" asOf={ctx.evidenceTime}
        subtitle={`The companies you starred, with their latest annual figures. ${watchlist.saved ? "The list is saved in the platform." : "The saved list cannot be read; these are the stars kept in this browser."}`}
        actions={<Link href="/instruments/screener" className={buttonClass()}>Find companies</Link>} />
      {chart && rows.length > 0 ? (
        <Panel title="Prices" className="mb-5" bodyClassName="p-0" description={sharePriceSource(chart)}>
          <SharePriceTable rows={rows} label="Recorded prices of your watchlist" />
          {without > 0 ? <p className="ui m-0 border-t border-line-subtle px-4 py-2.5 text-sm text-fg-muted">{without === 1 ? "One starred company has" : `${without} starred companies have`} no recorded price.</p> : null}
        </Panel>
      ) : null}
      {alerts === null || alerts.length > 0 ? <PriceAlerts alerts={alerts} /> : null}
      <ScreenerResults q={q} result={result} watchlist={watchlist} compareResult={compareResult} />
      <WatchlistGateView gate={gate} problem={overview.state === "AVAILABLE" ? null : unreadText(overview)} />
    </div>
  );
}
