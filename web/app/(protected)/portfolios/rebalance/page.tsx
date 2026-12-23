import type { Metadata } from "next";
import React from "react";
import Link from "next/link";
import { getPersonalPortfolio, getPersonalPortfolioInstruments, getPersonalPortfolios, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { FILTER_FIELD, FILTER_INPUT, FILTER_LABEL } from "../../../components/filter-bar";
import { RebalanceWorkspace } from "../../../components/personal-portfolio/rebalance-workspace";
import { buttonClass } from "../../../components/ui/button";
import { Panel, StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";

export const metadata: Metadata = { title: "Rebalance" };
export const dynamic = "force-dynamic";

/** What to buy or sell to reach the shares the owner types. It calculates only: nothing is saved and no order exists. */
export default async function RebalancePage({ searchParams }: { searchParams?: Promise<{ selected?: string }> }) {
  const ctx = await getWorkspaceContext();
  const list = await getPersonalPortfolios(ctx);
  const portfolios = list.state === "AVAILABLE" ? list.value : [];
  const requested = (await searchParams)?.selected;
  const selected = portfolios.find((p) => p.portfolio_id === requested) ?? portfolios[0];
  const [result, instruments] = await Promise.all([
    selected ? getPersonalPortfolio(ctx, selected.portfolio_id) : undefined,
    selected ? getPersonalPortfolioInstruments(ctx) : undefined,
  ]);
  const view = result?.state === "AVAILABLE" ? result.value : undefined;
  const unpriced = view?.snapshot.holdings.filter((h) => h.price === null).map((h) => h.symbol) ?? [];
  return (
    <div className="workspace-container" data-testid="rebalance-page">
      <WorkspaceToolbar title="Rebalance" subtitle="What to buy or sell so that each holding makes up the part of your portfolio you want. This is a calculation only: nothing is saved and no order is created." asOf={ctx.evidenceTime} />
      {list.state !== "AVAILABLE" && list.state !== "EMPTY" ? (
        <StateNotice tone="warning" title="Your portfolios could not be read" role="status">{unreadText(list)} Nothing was changed.</StateNotice>
      ) : !selected ? (
        <Panel title="No portfolio yet"><p className="ui m-0 mb-3 text-sm text-fg-muted">Create a portfolio first. Then you can plan it here.</p><Link href="/portfolios" className={buttonClass({ variant: "primary" })}>Create a portfolio</Link></Panel>
      ) : (
        <>
          {portfolios.length > 1 ? (
            <form method="get" className="mb-5 flex flex-wrap items-end gap-3">
              <label className={FILTER_FIELD}><span className={FILTER_LABEL}>Portfolio</span>
                <select key={selected.portfolio_id} name="selected" className={FILTER_INPUT} defaultValue={selected.portfolio_id}>
                  {portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{`${p.name} (${p.base_currency})`}</option>)}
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
          ) : (
            <RebalanceWorkspace key={selected.portfolio_id} view={view} instruments={instruments?.state === "AVAILABLE" ? instruments.value : []} />
          )}
        </>
      )}
    </div>
  );
}
