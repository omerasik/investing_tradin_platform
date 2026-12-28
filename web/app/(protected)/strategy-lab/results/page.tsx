import React from "react";
import { ResultsList } from "../../../components/research-results/results-list";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getResearchResults, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Research results");
export const dynamic = "force-dynamic";

/** Every research result that is held, side by side. */
export default async function ResultsPage() {
  const ctx = await getWorkspaceContext();
  const list = await getResearchResults(ctx);
  return (
    <div className="workspace-container" data-testid="results-page">
      <WorkspaceToolbar title="Research results" subtitle="What research tried and found, the rejected strategies included." asOf={ctx.evidenceTime} />
      {list.state === "AVAILABLE" ? <ResultsList list={list.value} />
        : <StateNotice tone="warning" title="The results could not be read" role="status">{unreadText(list)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
