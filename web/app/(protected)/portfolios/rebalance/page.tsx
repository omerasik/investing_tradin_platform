import React from "react";
import Link from "next/link";
import { getPersonalPortfolio, getPersonalPortfolios, getWorkspaceContext } from "../../../lib/data-access";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { StateNotice } from "../../../components/ui/panel";
import { RebalanceWorkspace } from "../../../components/rebalance/rebalance-workspace";

export const dynamic = "force-dynamic";
export const metadata = { title: "Rebalance" };

export default async function RebalancePage({ searchParams }: { searchParams?: Promise<{ selected?: string | string[] }> }) {
  const ctx = await getWorkspaceContext();
  const list = await getPersonalPortfolios(ctx);
  const portfolios = list.state === "AVAILABLE" ? list.value : [];
  const asked = (await searchParams)?.selected;
  // A portfolio that was asked for and does not exist is never replaced by another one.
  const chosen = asked === undefined ? portfolios[0] : portfolios.find((p) => p.portfolio_id === asked);
  const result = chosen ? await getPersonalPortfolio(ctx, chosen.portfolio_id) : null;
  const view = result?.state === "AVAILABLE" ? result.value : null;
  const back = chosen ? `/portfolios?selected=${encodeURIComponent(chosen.portfolio_id)}` : "/portfolios";
  const unpriced = view ? view.snapshot.holdings.filter((h) => h.price === null).map((h) => h.symbol) : [];
  return (
    <div className="workspace-container" data-testid="rebalance-page">
      <WorkspaceToolbar
        title={view ? `Rebalance ${view.portfolio.name}` : "Rebalance"}
        subtitle="What to buy or sell to reach the percentages you want. This is a calculation only: nothing is saved and no order is placed."
      />
      <p className="ui m-0 mb-4 text-sm"><Link href={back} className="text-accent-fg">Back to the portfolio</Link></p>
      {!view ? (
        <StateNotice tone="warning" title={portfolios.length === 0 && list.state === "AVAILABLE" || list.state === "EMPTY" ? "You have no portfolio yet" : "This portfolio could not be read"} role="status">
          Open Portfolios, then choose Plan a rebalance there.
        </StateNotice>
      ) : unpriced.length > 0 ? (
        <StateNotice tone="warning" title="Some prices are missing" role="status">
          <span data-testid="rebalance-unpriced">Enter a price for {unpriced.join(", ")} in the portfolio first. Without it the percentages are not known.</span>
        </StateNotice>
      ) : <RebalanceWorkspace key={view.portfolio.portfolio_id} view={view} />}
    </div>
  );
}
