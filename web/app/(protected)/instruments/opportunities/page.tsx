import Link from "next/link";
import React from "react";
import { OpportunityList } from "../../../components/opportunities/opportunity-list";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getOpportunities, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Opportunities");
export const dynamic = "force-dynamic";

/** Every company on file under the same seven questions, the strongest answers first. */
export default async function OpportunitiesPage() {
  const ctx = await getWorkspaceContext();
  const result = await getOpportunities(ctx);
  const view = result.state === "AVAILABLE" ? result.value : null;
  return (
    <div className="workspace-container" data-testid="opportunities-page">
      <WorkspaceToolbar title="Opportunities" asOf={view?.as_of ?? ctx.evidenceTime}
        subtitle="Which company to look at first: what speaks for it, what speaks against it, and what would change that." />
      {result.state !== "AVAILABLE" ? <StateNotice tone="warning" title="The companies could not be compared" role="status">{unreadText(result)}</StateNotice>
        : view?.state === "AVAILABLE" ? <OpportunityList view={view} />
          : <StateNotice title="There is nothing to compare yet" role="status">No company on file has an annual report. Start the terminal with python scripts/my_terminal.py: it fetches the reports. You can see what is there in the <Link href="/instruments/screener" className="text-accent-fg">screener</Link>.</StateNotice>}
    </div>
  );
}
