import React from "react";
import { FUTURES_LIMITS, ResearchLimits } from "../../../components/research-results/limits";
import { TrackingView } from "../../../components/forward-tracking/tracking-view";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getForwardTracking, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Forward tracking");
export const dynamic = "force-dynamic";

/** One fixed rule on new prices with virtual money. */
export default async function ForwardTrackingPage() {
  const ctx = await getWorkspaceContext();
  const tracking = await getForwardTracking(ctx);
  return (
    <div className="workspace-container" data-testid="forward-page">
      <WorkspaceToolbar title="Forward tracking" subtitle="One fixed rule on new prices, with virtual money." asOf={ctx.evidenceTime} />
      <ResearchLimits items={FUTURES_LIMITS} />
      {tracking.state === "AVAILABLE" ? <TrackingView tracking={tracking.value} />
        : <StateNotice tone="warning" title="The tracking could not be read" role="status">{unreadText(tracking)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
