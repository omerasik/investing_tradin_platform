import React from "react";
import { ChallengeOddsWorkspace } from "../../../components/challenge-odds/challenge-odds-workspace";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { titled } from "../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Challenge odds");

export default function ChallengeOddsPage() {
  return (
    <div className="workspace-container" data-testid="challenge-odds-page">
      <WorkspaceToolbar
        title="Challenge odds"
        subtitle="How often your trading would reach the profit target of a prop firm challenge before it breaks a loss limit. You type the rules and your results. This is a calculation only: nothing is saved."
      />
      <ChallengeOddsWorkspace />
    </div>
  );
}
