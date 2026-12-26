import React from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getWorkspaceContext } from "../../../lib/data-access";
import { getSavedScreens, getScreener, getWatchlist } from "../../../lib/research-screener-data";
import { SCREENER_METRICS, WATCHLIST_COOKIE, compareQuery, parseScreenerQuery, screenerHref, validFilter, watchQuery, type ScreenerQuery } from "../../../lib/research-screener";
import { screenOf } from "../../../lib/saved-screens";
import { RATIO_LABELS, GROUP_LABELS } from "../../../lib/fundamentals-workspace";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { StateNotice } from "../../../components/ui/panel";
import { ScreenerControls } from "../../../components/screener/screener-workspace";
import { SavedScreensBar } from "../../../components/screener/saved-screens";
import { ScreenerResults } from "../../../components/screener/screener-results";
import { titled } from "../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Screener");

export default async function ScreenerPage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const raw = (await searchParams) ?? {};
  let q: ScreenerQuery = parseScreenerQuery(raw, SCREENER_METRICS);
  // "Add filter" form fields are folded into the canonical filter list, then dropped from the URL on the next link.
  const nf = [raw.nf_metric, raw.nf_op, raw.nf_value].map((v) => (Array.isArray(v) ? v[0] : v));
  if (nf[0]) {
    const added = `${nf[0]}:${nf[1] ?? "gte"}:${(nf[2] ?? "").trim()}`;
    if (validFilter(added, SCREENER_METRICS) && !q.filters.includes(added)) q = { ...q, filters: [...q.filters, added].slice(0, 6), offset: 0 };
    else if (!validFilter(added, SCREENER_METRICS)) q = { ...q, notices: [...q.notices, "The new filter needs a metric and a decimal value (0.15 means 15%); it was ignored."] };
  }
  // The watch list has its own page; older links to it as a screener view still work.
  if (q.view === "watchlist") redirect(screenerHref(watchQuery(q)));
  const ctx = await getWorkspaceContext();
  const cookie = (await cookies()).get(WATCHLIST_COOKIE)?.value;
  const [watchlist, saved, main, compareResult] = await Promise.all([
    getWatchlist(ctx, cookie), getSavedScreens(ctx), getScreener(ctx, q), q.compare.length ? getScreener(ctx, compareQuery(q), q.compare) : null,
  ]);
  const view = main.state === "AVAILABLE" ? main.value : undefined;
  const compareView = compareResult?.state === "AVAILABLE" ? compareResult.value : undefined;
  const metrics = (view ?? compareView)?.metrics ?? [...SCREENER_METRICS].map((id) => ({ metric_id: id, label: RATIO_LABELS[id] ?? id, group: "", group_label: GROUP_LABELS[""] ?? "", display: "multiple" as const }));

  return (
    <div className="workspace-container" data-testid="screener-page">
      <WorkspaceToolbar title="Screener" asOf={ctx.evidenceTime}
        subtitle="Find and compare companies by their annual figures. Nothing is scored or ranked, and a missing figure stays missing." />
      <SavedScreensBar key={JSON.stringify(screenOf(q))} saved={saved} current={screenOf(q)} />
      <ScreenerControls q={q} metrics={metrics} />
      {q.notices.length > 0 ? (
        <StateNotice tone="warning" title="Some options were ignored" role="note" className="mb-4">
          <ul className="m-0 list-disc pl-4">{q.notices.map((n) => <li key={n}>{n}</li>)}</ul>
        </StateNotice>
      ) : null}

      <ScreenerResults q={q} result={main} watchlist={watchlist} compareResult={compareResult} />
    </div>
  );
}
