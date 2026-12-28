import React from "react";
import { FUTURES_LIMITS, ResearchLimits, SEARCH_LIMITS } from "../../../components/research-results/limits";
import { SearchView } from "../../../components/auto-search/search-view";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getAutoSearch, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Automatic search");
export const dynamic = "force-dynamic";

/** The strategies that the search made by itself, the best first. */
export default async function AutomaticSearchPage() {
  const ctx = await getWorkspaceContext();
  const search = await getAutoSearch(ctx);
  return (
    <div className="workspace-container" data-testid="automatic-page">
      <WorkspaceToolbar title="Automatic search" subtitle="Makes strategies by itself, tests them and keeps the best." asOf={ctx.evidenceTime} />
      <ResearchLimits items={[...SEARCH_LIMITS, ...FUTURES_LIMITS]} />
      {search.state === "AVAILABLE" ? <SearchView search={search.value} />
        : <StateNotice tone="warning" title="The search could not be read" role="status">{unreadText(search)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
