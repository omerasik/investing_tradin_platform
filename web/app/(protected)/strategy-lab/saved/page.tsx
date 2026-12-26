import React from "react";
import { SavedTests } from "../../../components/strategy-log/saved-tests";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getStrategyLog, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Saved tests");
export const dynamic = "force-dynamic";

/** The strategy tests the reader kept, rejected ones included. */
export default async function SavedTestsPage({ searchParams }: { searchParams?: Promise<{ from?: string }> }) {
  const ctx = await getWorkspaceContext();
  const from = (await searchParams)?.from ?? "";
  const log = await getStrategyLog(ctx, /^\d{1,4}$/.test(from) ? Number(from) : 0);
  return (
    <div className="workspace-container" data-testid="saved-tests-page">
      <WorkspaceToolbar title="Saved tests" subtitle="What you tried, what came out and why you kept or rejected it." asOf={ctx.evidenceTime} />
      {log.state === "AVAILABLE" ? <SavedTests log={log.value} />
        : <StateNotice tone="warning" title="Your saved tests could not be read" role="status">{unreadText(log)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
