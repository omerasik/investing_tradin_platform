import React from "react";
import Link from "next/link";
import { getPersonalPortfolio, getPersonalPortfolios, getWorkspaceContext, unreadText, type WorkspaceContext } from "../../lib/data-access";
import type { PortfolioView } from "../../lib/personal-portfolio";
import { FILTER_FIELD, FILTER_INPUT, FILTER_LABEL } from "../filter-bar";
import { buttonClass } from "../ui/button";
import { Panel, StateNotice } from "../ui/panel";
import { WorkspaceToolbar } from "../workspace-toolbar";

/** The frame of a page that calculates with one portfolio: choose it, ask for missing prices, then show the calculation. */
export async function PortfolioCalculationPage({ title, subtitle, testId, requested, render }: {
  title: string; subtitle: string; testId: string; requested: string | undefined; render: (view: PortfolioView, ctx: WorkspaceContext) => React.ReactNode | Promise<React.ReactNode>;
}) {
  const ctx = await getWorkspaceContext();
  const list = await getPersonalPortfolios(ctx);
  const portfolios = list.state === "AVAILABLE" ? list.value : [];
  const selected = portfolios.find((p) => p.portfolio_id === requested) ?? portfolios[0];
  const result = selected ? await getPersonalPortfolio(ctx, selected.portfolio_id) : undefined;
  const view = result?.state === "AVAILABLE" ? result.value : undefined;
  const unpriced = view?.snapshot.holdings.filter((h) => h.price === null).map((h) => h.symbol) ?? [];
  return (
    <div className="workspace-container" data-testid={testId}>
      <WorkspaceToolbar title={title} subtitle={subtitle} asOf={ctx.evidenceTime} />
      {list.state !== "AVAILABLE" && list.state !== "EMPTY" ? (
        <StateNotice tone="warning" title="Your portfolios could not be read" role="status">{unreadText(list)} Nothing was changed.</StateNotice>
      ) : !selected ? (
        <Panel title="No portfolio yet"><p className="ui m-0 mb-3 text-sm text-fg-muted">Create a portfolio first. Then you can use it here.</p><Link href="/portfolios" className={buttonClass({ variant: "primary" })}>Create a portfolio</Link></Panel>
      ) : (
        <>
          {portfolios.length > 1 ? (
            <form method="get" className="mb-5 flex flex-wrap items-end gap-3">
              <label className={FILTER_FIELD}><span className={FILTER_LABEL}>Portfolio</span>
                <select key={selected.portfolio_id} name="selected" className={FILTER_INPUT} defaultValue={selected.portfolio_id}>
                  {portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id} translate="no">{`${p.name} (${p.base_currency})`}</option>)}
                </select>
              </label>
              <button type="submit" className={buttonClass()}>Show</button>
            </form>
          ) : null}
          {!view ? (
            <StateNotice tone="warning" title="This portfolio could not be read" role="status">{result ? unreadText(result) : null} Nothing was changed. Reload the page to try again.</StateNotice>
          ) : unpriced.length ? (
            <Panel title={unpriced.length === 1 ? "One price is missing" : `${unpriced.length} prices are missing`}>
              <p className="ui m-0 mb-3 text-sm text-fg-muted">The current split is known once every holding has a price. Enter a current price for {unpriced.join(", ")}.</p>
              <Link href={`/portfolios?selected=${encodeURIComponent(selected.portfolio_id)}`} className={buttonClass({ variant: "primary" })}>Enter prices</Link>
            </Panel>
          ) : await render(view, ctx)}
        </>
      )}
    </div>
  );
}
