import React from "react";
import { LiquidationWorkspace } from "../../../components/liquidation-price/liquidation-workspace";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";

export const dynamic = "force-dynamic";
export const metadata = { title: "Liquidation price" };

export default function LiquidationPage() {
  return (
    <div className="workspace-container" data-testid="liquidation-page">
      <WorkspaceToolbar
        title="Liquidation price"
        subtitle="The price at which the venue would close a position on margin, and whether your stop comes first. You type every number. This is a calculation only: nothing is saved or sent to a venue."
      />
      <LiquidationWorkspace />
    </div>
  );
}
