import React from "react";
import { getPersonalPortfolio, getPersonalPortfolioInstruments, getPersonalPortfolios, getWorkspaceContext } from "../../lib/data-access";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { StateNotice } from "../../components/ui/panel";
import { PortfolioWorkspace } from "../../components/personal-portfolio/portfolio-workspace";

export const dynamic = "force-dynamic";
export const metadata = { title: "My Portfolios" };

export default async function PortfoliosPage({ searchParams }: { searchParams?: Promise<{ selected?: string }> }) {
  const ctx = await getWorkspaceContext();
  const list = await getPersonalPortfolios(ctx);
  const portfolios = list.state === "AVAILABLE" ? list.value : [];
  const requested = (await searchParams)?.selected;
  const selectedId = portfolios.find((p) => p.portfolio_id === requested)?.portfolio_id ?? portfolios[0]?.portfolio_id;
  const view = selectedId ? await getPersonalPortfolio(ctx, selectedId) : undefined;
  const instruments = await getPersonalPortfolioInstruments(ctx);
  return (
    <div className="workspace-container" data-testid="portfolios-page">
      <WorkspaceToolbar
        title="My Portfolios"
        subtitle="Personal investment tracking for long-only equities and ETFs. Records are entered by you and are not broker-verified; prices you type are labelled user-provided and unverified. No orders are placed from here."
        status={list.state}
        asOf={ctx.evidenceTime}
      />
      {list.state !== "AVAILABLE" && list.state !== "EMPTY" ? (
        <StateNotice tone="warning" title="Portfolio authority unavailable">{list.detail}</StateNotice>
      ) : (
        <PortfolioWorkspace
          portfolios={portfolios}
          selectedId={selectedId ?? null}
          view={view && view.state === "AVAILABLE" ? view.value : null}
          viewProblem={view && view.state !== "AVAILABLE" ? ("detail" in view ? view.detail : "Portfolio evidence is unavailable.") : null}
          instruments={instruments.state === "AVAILABLE" ? instruments.value : []}
          today={ctx.evidenceTime.slice(0, 10)}
        />
      )}
    </div>
  );
}
