import React from "react";
import Link from "next/link";
import type { EvidenceResult } from "../../operator-contracts";
import { screenerHref, type ScreenerQuery, type ScreenerView } from "../../lib/research-screener";
import { buttonClass } from "../ui/button";
import { StateNotice } from "../ui/panel";
import { EvidenceProblem } from "../trade-explorer/explorer-parts";
import type { Watchlist } from "../../lib/research-screener-data";
import { MoveBrowserStars, WatchButton } from "./watch-button";
import { ComparePanel, ScreenerLimitations, ScreenerSummary, ScreenerTable, ScreenerViews } from "./screener-workspace";

/** The company table with its comparison, shared by the screener and the watch list. */
export function ScreenerResults({ q, result, watchlist, compareResult }: {
  q: ScreenerQuery;
  /** Null when there is nothing to read: an empty watch list. */
  result: EvidenceResult<ScreenerView> | null;
  watchlist: Watchlist;
  compareResult: EvidenceResult<ScreenerView> | null;
}) {
  const { ids: watchedIds, saved, browserIds } = watchlist;
  const view = result?.state === "AVAILABLE" ? result.value : undefined;
  const compareView = compareResult?.state === "AVAILABLE" ? compareResult.value : undefined;
  const tooMany = view?.reason === "UNIVERSE_EXCEEDS_SCREENER_BOUND_NARROW_THE_SEARCH";
  const missing = q.view === "watchlist" && view ? watchedIds.filter((id) => !view.rows.some((row) => row.instrument_id === id)) : [];
  return (
    <>
      <section aria-label="Results" className="ui min-w-0 rounded-lg border border-line bg-surface">
        {result ? <ScreenerViews q={q} watchedCount={watchedIds.length} /> : null}
        {saved && browserIds.length > 0 ? <MoveBrowserStars instrumentIds={browserIds} /> : null}
        {!result ? (
          <StateNotice title="Your watchlist is empty" role="status" className="m-3">
            Open the <Link href="/instruments/screener" className="text-accent-fg">screener</Link> and use the star next to a company to follow it here.
          </StateNotice>
        ) : !view ? (
          <div className="p-3"><EvidenceProblem title={q.view === "watchlist" ? "Your watchlist could not be read" : "Screener unavailable"} result={result} retryHref={screenerHref(q)} /></div>
        ) : (
          <>
            <ScreenerSummary q={q} view={view} />
            {view.rows.length > 0 ? <ScreenerTable q={q} view={view} watched={new Set(watchedIds)} saved={saved} /> : (
              q.view === "watchlist" ? null : <StateNotice title={tooMany ? "Too many companies to screen at once" : "No company matches"} role="status" className="m-3">
                {tooMany ? "Narrow the search. A partial list is never shown." : "Loosen or remove a condition. A company without the figure cannot meet a condition on it."}
              </StateNotice>
            )}
            {missing.length > 0 ? (
              <div className="border-t border-line-subtle px-4 py-3 text-sm text-fg-muted">
                <p className="ui m-0">Starred, but not found on file. Use the star to remove one.</p>
                <ul className="ui m-0 mt-1 list-none p-0">{missing.map((id) => <li key={id} className="flex items-center gap-2"><WatchButton instrumentId={id} symbol={id} watched saved={saved} />{id}</li>)}</ul>
              </div>
            ) : null}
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
      {view ? <ScreenerLimitations q={q} view={view} saved={saved} /> : null}
    </>
  );
}
