import React from "react";
import Link from "next/link";
import { cookies } from "next/headers";
import { getWorkspaceContext } from "../../../lib/data-access";
import { getSavedWatchlist, getScreener } from "../../../lib/research-screener-data";
import { WATCHLIST_COOKIE, compareQuery, parseScreenerQuery, parseWatchlist, screenerHref, validFilter, type ScreenerQuery } from "../../../lib/research-screener";
import { RATIO_LABELS, GROUP_LABELS } from "../../../lib/fundamentals-workspace";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { Panel, StateNotice } from "../../../components/ui/panel";
import { DemoEvidenceBanner } from "../../../components/demo-evidence-banner";
import { EvidenceProblem } from "../../../components/trade-explorer/explorer-parts";
import { MoveBrowserStars } from "../../../components/screener/watch-button";
import { ComparePanel, ScreenerControls, ScreenerLimitations, ScreenerSummary, ScreenerTable } from "../../../components/screener/screener-workspace";

export const dynamic = "force-dynamic";
export const metadata = { title: "Stock Screener" };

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
      <WorkspaceToolbar
        title="Stock Screener and Research Workspace"
        subtitle="Equity and ETF universe from the instrument master, filtered and compared on the fundamentals engine's own annual ratios. Read-only research evidence: no scores, no signals."
        status={view ? view.state : main ? main.state : "UNAVAILABLE"}
        asOf={ctx.evidenceTime}
      />
      {[...(view?.rows ?? []), ...(compareView?.rows ?? [])].some((r) => r.synthetic_demo)
        ? <DemoEvidenceBanner message="Rows marked DEMO are synthetic instruments; any figures are fixtures, not company data." /> : null}
      <nav className="fw-toggle" aria-label="Universe or watch list">
        <Link href={screenerHref({ ...q, view: "universe", offset: 0 })} aria-current={!watchView} data-testid="tab-universe">Universe</Link>
        <Link href={screenerHref({ ...q, view: "watchlist", offset: 0 })} aria-current={watchView} data-testid="tab-watchlist">Watch list ({watchedIds.length})</Link>
      </nav>
      {saved && browserIds.length > 0 ? <MoveBrowserStars instrumentIds={browserIds} /> : null}
      <ScreenerControls q={q} metrics={metrics} />
      {q.notices.length > 0 ? (
        <StateNotice tone="warning" title="Some options were ignored" role="note" className="mb-2">
          <ul className="m-0 list-disc pl-4">{q.notices.map((n) => <li key={n}>{n}</li>)}</ul>
        </StateNotice>
      ) : null}

      {compareView && compareView.rows.length > 0 ? <ComparePanel q={q} view={compareView} /> : null}
      {compareResult && !compareView ? <EvidenceProblem title="Comparison unavailable" result={compareResult} retryHref={screenerHref(q)} /> : null}

      {watchView && watchedIds.length === 0 ? (
        <StateNotice tone="neutral" title="Your watch list is empty" role="status">
          Use the ☆ in the universe table to add instruments. {saved ? "The list is saved in the platform." : "The saved list cannot be read, so stars stay in this browser only."}
        </StateNotice>
      ) : !view ? (
        main ? <EvidenceProblem title="Screener unavailable" result={main} retryHref={screenerHref(q)} /> : null
      ) : (
        <Panel title={watchView ? "Watch list" : "Universe"} bodyClassName="p-2 sc-body">
          <ScreenerSummary q={q} view={view} />
          {view.rows.length === 0 ? (
            <StateNotice tone="blocked" title="No instruments match" role="status">
              {view.reason === "UNIVERSE_EXCEEDS_SCREENER_BOUND_NARROW_THE_SEARCH"
                ? "The universe exceeds the bounded screen; narrow the search. Nothing partial is shown."
                : "Instruments whose metric is unavailable cannot satisfy a filter and are excluded, never treated as zero. Loosen or remove a filter."}
            </StateNotice>
          ) : <ScreenerTable q={q} view={view} watched={watched} saved={saved} />}
          {view.page.offset > 0 || view.page.has_more ? (
            <nav className="sc-pager" aria-label="Pagination">
              {view.page.offset > 0 ? <Link href={screenerHref({ ...q, offset: Math.max(0, view.page.offset - view.page.limit) })} className="table-link">← Previous</Link> : <span />}
              <span className="fw-sub">{view.page.offset + 1}–{view.page.offset + view.page.returned} of {view.matched}</span>
              {view.page.has_more ? <Link href={screenerHref({ ...q, offset: view.page.offset + view.page.limit })} className="table-link">Next →</Link> : <span />}
            </nav>
          ) : null}
          <ScreenerLimitations view={view} saved={saved} />
        </Panel>
      )}
    </div>
  );
}
