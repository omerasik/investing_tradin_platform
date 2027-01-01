import React from "react";
import { CampaignWorkspace } from "../../../components/campaigns/campaign-workspace";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getCampaignWorkspace, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Research campaigns");
export const dynamic = "force-dynamic";

/** Set up, start and follow large research campaigns. */
export default async function CampaignsPage() {
  const ctx = await getWorkspaceContext();
  const found = await getCampaignWorkspace(ctx);
  return (
    <div className="workspace-container" data-testid="campaigns-page">
      <WorkspaceToolbar title="Research campaigns" subtitle="Test many strategy settings at once, on invented test markets or recorded prices." asOf={ctx.evidenceTime} />
      {found.state === "AVAILABLE" ? <CampaignWorkspace options={found.value.options} campaigns={found.value.campaigns} />
        : <StateNotice tone="warning" title="The campaigns could not be read" role="status">{unreadText(found)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
