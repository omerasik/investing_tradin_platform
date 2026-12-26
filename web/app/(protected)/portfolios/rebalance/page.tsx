import React from "react";
import { getPersonalPortfolioInstruments } from "../../../lib/data-access";
import { PortfolioCalculationPage } from "../../../components/personal-portfolio/portfolio-calculation-page";
import { RebalanceWorkspace } from "../../../components/personal-portfolio/rebalance-workspace";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Rebalance");
export const dynamic = "force-dynamic";

/** What to buy or sell to reach the shares the owner types. It calculates only: nothing is saved and no order exists. */
export default async function RebalancePage({ searchParams }: { searchParams?: Promise<{ selected?: string }> }) {
  return (
    <PortfolioCalculationPage title="Rebalance" testId="rebalance-page" requested={(await searchParams)?.selected}
      subtitle="What to buy or sell so that each holding makes up the part of your portfolio you want. This is a calculation only: nothing is saved and no order is created."
      render={async (view, ctx) => {
        const instruments = await getPersonalPortfolioInstruments(ctx);
        return <RebalanceWorkspace key={view.portfolio.portfolio_id} view={view} instruments={instruments.state === "AVAILABLE" ? instruments.value : []} />;
      }} />
  );
}
