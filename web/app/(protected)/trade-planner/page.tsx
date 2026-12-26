import React from "react";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { TradePlannerWorkspace } from "../../components/trade-planner/planner-workspace";
import { titled } from "../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Trade planner");

export default function TradePlannerPage() {
  return (
    <div className="workspace-container" data-testid="trade-planner-page">
      <WorkspaceToolbar
        title="Trade planner"
        subtitle="Position size, loss at the stop, gain at the target and costs, from numbers you enter. This is a calculation only: nothing is saved and no order is created."
      />
      <TradePlannerWorkspace />
    </div>
  );
}
