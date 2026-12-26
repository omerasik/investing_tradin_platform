import React from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { SavedTestDetail } from "../../../../components/strategy-log/saved-test-detail";
import { buttonClass } from "../../../../components/ui/button";
import { StateNotice } from "../../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { getSavedTest, getTradeJournal, getWorkspaceContext, unreadText } from "../../../../lib/data-access";
import { isUuid } from "../../../../lib/strategy-log";
import { closedSetups } from "../../../../lib/strategy-watch";
import { titled } from "../../../../lib/page-title";

export const generateMetadata = titled("Saved test");
export const dynamic = "force-dynamic";

export default async function SavedTestPage({ params }: { params: Promise<{ testId: string }> }) {
  const { testId } = await params;
  if (!isUuid(testId)) notFound();
  const ctx = await getWorkspaceContext();
  const [history, journal] = await Promise.all([getSavedTest(ctx, testId), getTradeJournal(ctx, 0)]);
  if (history.state === "EMPTY") notFound();
  const setups = journal.state === "AVAILABLE" ? closedSetups(journal.value) : journal.state === "EMPTY" ? [] : null;
  return (
    <div className="workspace-container" data-testid="saved-test-page">
      <WorkspaceToolbar title={history.state === "AVAILABLE" ? history.value.test.name : "Saved test"} subtitle="One strategy test with your decision." asOf={ctx.evidenceTime}
        actions={<Link href="/strategy-lab/saved" className={buttonClass()}>All saved tests</Link>} />
      {history.state === "AVAILABLE" ? <SavedTestDetail history={history.value} setups={setups} />
        : <StateNotice tone="warning" title="This test could not be read" role="status">{unreadText(history)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
