import React from "react";
import { FUTURES_LIMITS, ResearchLimits } from "../../../components/research-results/limits";
import { SearchList } from "../../../components/strategy-searches/search-list";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getStrategySearches, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Searches");
export const dynamic = "force-dynamic";

/** Reports of automated strategy searches, those that found nothing included. */
export default async function SearchesPage() {
  const ctx = await getWorkspaceContext();
  const rows = await getStrategySearches(ctx);
  return (
    <div className="workspace-container" data-testid="searches-page">
      <WorkspaceToolbar title="Searches" subtitle="What automated searches tried, what they rejected and what may be worth a look." asOf={ctx.evidenceTime} />
      <ResearchLimits items={FUTURES_LIMITS} />
      {rows.state === "AVAILABLE" ? <SearchList rows={rows.value} />
        : <StateNotice tone="warning" title="The searches could not be read" role="status">{unreadText(rows)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
