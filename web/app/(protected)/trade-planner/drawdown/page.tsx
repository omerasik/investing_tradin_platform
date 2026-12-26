import React from "react";
import { DrawdownOddsWorkspace } from "../../../components/drawdown-odds/drawdown-odds-workspace";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { titled } from "../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("How deep can it fall");

export default function DrawdownOddsPage() {
  return (
    <div className="workspace-container" data-testid="drawdown-odds-page">
      <WorkspaceToolbar
        title="How deep can it fall?"
        subtitle="Even good trading has losing streaks. See how far your account would fall from its highest value, and what a smaller or larger risk per trade changes. This is a calculation only: nothing is saved."
      />
      <DrawdownOddsWorkspace />
    </div>
  );
}
