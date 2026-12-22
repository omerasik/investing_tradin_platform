import React from "react";
import Link from "next/link";
import { cookies } from "next/headers";
import { getWorkspaceContext } from "../../../lib/data-access";
import { getSavedWatchlist, getScreener } from "../../../lib/research-screener-data";
import { WATCHLIST_COOKIE, compareQuery, parseScreenerQuery, parseWatchlist, screenerHref, validFilter, type ScreenerQuery } from "../../../lib/research-screener";
import { RATIO_LABELS, GROUP_LABELS } from "../../../lib/fundamentals-workspace";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { buttonClass } from "../../../components/ui/button";
import { StateNotice } from "../../../components/ui/panel";
import { EvidenceProblem } from "../../../components/trade-explorer/explorer-parts";
import { MoveBrowserStars } from "../../../components/screener/watch-button";
import { ComparePanel, ScreenerControls, ScreenerLimitations, ScreenerSummary, ScreenerTable, ScreenerViews } from "../../../components/screener/screener-workspace";

export const dynamic = "force-dynamic";
export const metadata = { title: "Screener" };

// The metric ids a filter may name; the backend re-validates against the engine's own catalogue and refuses anything else.
const KNOWN_METRICS = new Set([
  "revenue_growth_yoy", "net_income_growth_yoy", "gross_margin", "operating_margin", "net_margin", "roe_annual_ending_equity",
  "roic_annual_ending_capital", "eps_diluted_reported", "net_income_per_basic_share_calculated", "pe_annual", "ps_annual",
  "pb_annual", "ev_ebitda_annual", "current_ratio", "quick_ratio", "long_term_debt_to_equity", "interest_coverage",
  "operating_cash_flow", "free_cash_flow",
]);

export default async function ScreenerPage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const raw = (await searchParams) ?? {};
  let q: ScreenerQuery = parseScreenerQuery(raw, KNOWN_METRICS);
  // "Add filter" form fields are folded into the canonical filter list, then dropped from the URL on the next link.
  const nf = [raw.nf_metric, raw.nf_op, raw.nf_value].map((v) => (Array.isArray(v) ? v[0] : v));
  if (nf[0]) {
    const added = `${nf[0]}:${nf[1] ?? "gte"}:${(nf[2] ?? "").trim()}`;
    if (validFilter(added, KNOWN_METRICS) && !q.filters.includes(added)) q = { ...q, filters: [...q.filters, added].slice(0, 6), offset: 0 };
    else if (!validFilter(added, KNOWN_METRICS)) q = { ...q, notices: [...q.notices, "The new filter needs a metric and a decimal value (0.15 means 15%); it was ignored."] };
  }
  const ctx = await getWorkspaceContext();
  const browserIds = parseWatchlist((await cookies()).get(WATCHLIST_COOKIE)?.value);
  const savedIds = await getSavedWatchlist(ctx);
  const saved = savedIds !== null;
  const watchedIds = savedIds ?? browserIds;
  const watched = new Set(watchedIds);
  const watchView = q.view === "watchlist";

  const main = watchView && watchedIds.length === 0 ? null : await getScreener(ctx, q, watchView ? watchedIds : []);
  const view = main?.state === "AVAILABLE" ? main.value : undefined;
  const compareResult = q.compare.length ? await getScreener(ctx, compareQuery(q), q.compare) : null;
  const compareView = compareResult?.state === "AVAILABLE" ? compareResult.value : undefined;
  const metrics = (view ?? compareView)?.metrics ?? [...KNOWN_METRICS].map((id) => ({ metric_id: id, label: RATIO_LABELS[id] ?? id, group: "", group_label: GROUP_LABELS[""] ?? "", display: "multiple" as const }));

  return (
    <div className="workspace-container" data-testid="screener-page">
      <WorkspaceToolbar title="Screener" asOf={ctx.evidenceTime}
        subtitle="Find and compare companies by their annual figures. Nothing is scored or ranked, and a missing figure stays missing." />
      <ScreenerControls q={q} metrics={metrics} />
      {q.notices.length > 0 ? (
        <StateNotice tone="warning" title="Some options were ignored" role="note" className="mb-4">
          <ul className="m-0 list-disc pl-4">{q.notices.map((n) => <li key={n}>{n}</li>)}</ul>
        </StateNotice>
      ) : null}

      <section aria-label="Results" className="ui min-w-0 rounded-lg border border-line bg-surface">
        <ScreenerViews q={q} watchedCount={watchedIds.length} />
        {saved && browserIds.length > 0 ? <MoveBrowserStars instrumentIds={browserIds} /> : null}
        {watchView && watchedIds.length === 0 ? (
          <StateNotice title="Your watch list is empty" role="status" className="m-3">
            Use the star next to a company to add it. {saved ? "The list is saved in the platform." : "The saved list cannot be read, so stars stay in this browser only."}
          </StateNotice>
        ) : !view ? (
          main ? <div className="p-3"><EvidenceProblem title="Screener unavailable" result={main} retryHref={screenerHref(q)} /></div> : null
        ) : (
          <>
            <ScreenerSummary q={q} view={view} />
            {view.rows.length === 0 ? (
              <StateNotice title={view.reason === "UNIVERSE_EXCEEDS_SCREENER_BOUND_NARROW_THE_SEARCH" ? "Too many companies to screen at once" : "No company matches"} role="status" className="m-3">
                {view.reason === "UNIVERSE_EXCEEDS_SCREENER_BOUND_NARROW_THE_SEARCH"
                  ? "Narrow the search. A partial list is never shown."
                  : "Loosen or remove a condition. A company without the figure cannot meet a condition on it."}
              </StateNotice>
            ) : <ScreenerTable q={q} view={view} watched={watched} saved={saved} />}
            {view.page.offset > 0 || view.page.has_more ? (
              <nav className="flex items-center justify-between gap-4 border-t border-line-subtle px-4 py-2.5 text-sm" aria-label="Pagination">
                {view.page.offset > 0 ? <Link href={screenerHref({ ...q, offset: Math.max(0, view.page.offset - view.page.limit) })} className={buttonClass()}>Previous</Link> : <span />}
                <span className="num text-fg-muted">{view.page.offset + 1} to {view.page.offset + view.page.returned} of {view.matched}</span>
                {view.page.has_more ? <Link href={screenerHref({ ...q, offset: view.page.offset + view.page.limit })} className={buttonClass()}>Next</Link> : <span />}
              </nav>
            ) : null}
          </>
        )}
      </section>

      {compareView && compareView.rows.length > 0 ? <ComparePanel q={q} view={compareView} /> : null}
      {compareResult && !compareView ? <div className="mt-5"><EvidenceProblem title="Comparison unavailable" result={compareResult} retryHref={screenerHref(q)} /></div> : null}
      {view ? <ScreenerLimitations view={view} saved={saved} /> : null}
    </div>
  );
}
