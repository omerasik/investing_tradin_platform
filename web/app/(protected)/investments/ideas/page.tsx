import React from "react";
import { IdeasWorkspace } from "../../../components/ideas/ideas-workspace";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getIdeaLog, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Ideas");
export const dynamic = "force-dynamic";

/** The reader's own ideas with an end date, and what became of them. */
export default async function IdeasPage({ searchParams }: { searchParams?: Promise<{ from?: string }> }) {
  const ctx = await getWorkspaceContext();
  const from = (await searchParams)?.from ?? "";
  const log = await getIdeaLog(ctx, /^\d{1,4}$/.test(from) ? Number(from) : 0);
  return (
    <div className="workspace-container" data-testid="ideas-page">
      <WorkspaceToolbar title="Ideas" subtitle="Write down what you expect and by when, then see how often you were right. Nothing here is a recommendation or an order." asOf={ctx.evidenceTime} />
      {log.state === "AVAILABLE" ? <IdeasWorkspace log={log.value} today={new Date().toISOString().slice(0, 10)} />
        : <StateNotice tone="warning" title="Your ideas could not be read" role="status">{unreadText(log)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
