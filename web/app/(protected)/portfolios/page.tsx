import React from "react";
import { getPersonalPortfolio, getPersonalPortfolioInstruments, getPersonalPortfolios, getWorkspaceContext } from "../../lib/data-access";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { StateNotice } from "../../components/ui/panel";
import { PortfolioWorkspace } from "../../components/personal-portfolio/portfolio-workspace";

export const dynamic = "force-dynamic";
export const metadata = { title: "Portfolios" };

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
        title="Portfolios"
        subtitle="Your own record of what you put in, bought and sold. You enter everything, and no order is ever placed from here."
        asOf={ctx.evidenceTime}
      />
      {list.state !== "AVAILABLE" && list.state !== "EMPTY" ? (
        <StateNotice tone="warning" title="Your portfolios could not be read" role="status">{list.detail} Nothing was changed. Reload the page to try again.</StateNotice>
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
