import React from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CampaignView } from "../../../../components/campaigns/campaign-view";
import { StateNotice } from "../../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { getCampaign, getCampaignWorkspace, getWorkspaceContext, unreadText } from "../../../../lib/data-access";
import { titled } from "../../../../lib/page-title";

export const generateMetadata = titled("Research campaign");
export const dynamic = "force-dynamic";

export default async function CampaignPage({ params }: { params: Promise<{ campaign: string }> }) {
  const { campaign } = await params;
  if (!/^[0-9a-f]{64}$/.test(campaign)) notFound();
  const ctx = await getWorkspaceContext();
  const [found, workspace] = await Promise.all([getCampaign(ctx, campaign), getCampaignWorkspace(ctx)]);
  return (
    <div className="workspace-container" data-testid="campaign-page">
      <WorkspaceToolbar title="Research campaign" subtitle="Progress and results. Research only." asOf={ctx.evidenceTime} />
      <p className="ui m-0 text-sm"><Link href="/strategy-lab/campaigns">All campaigns and a new one</Link></p>
      {found.state === "AVAILABLE" ? <CampaignView initial={found.value} measures={workspace.state === "AVAILABLE" ? workspace.value.options.measures : null} />
        : <StateNotice tone="warning" title="The campaign could not be read" role="status">{unreadText(found)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
