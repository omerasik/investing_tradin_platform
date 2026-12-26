import React from "react";
import { PortfolioCalculationPage } from "../../../components/personal-portfolio/portfolio-calculation-page";
import { StressWorkspace } from "../../../components/personal-portfolio/stress-workspace";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Stress test");
export const dynamic = "force-dynamic";

/** What the portfolio would be worth after price changes the owner types. It calculates only: nothing is saved. */
export default async function StressPage({ searchParams }: { searchParams?: Promise<{ selected?: string }> }) {
  return (
    <PortfolioCalculationPage title="Stress test" testId="stress-page" requested={(await searchParams)?.selected}
      subtitle="What you would lose or gain if the prices of your holdings changed. You type the changes. This is a calculation only: nothing is saved."
      render={(view) => <StressWorkspace key={view.portfolio.portfolio_id} view={view} />} />
  );
}
