import React from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { TradeDetail } from "../../../components/trade-journal/trade-detail";
import { buttonClass } from "../../../components/ui/button";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { getJournalTrade, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { titled } from "../../../lib/page-title";

export const generateMetadata = titled("Trade");
export const dynamic = "force-dynamic";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function JournalTradePage({ params }: { params: Promise<{ tradeId: string }> }) {
  const { tradeId } = await params;
  if (!UUID.test(tradeId)) notFound();
  const ctx = await getWorkspaceContext();
  const history = await getJournalTrade(ctx, tradeId);
  if (history.state === "EMPTY") notFound();
  const name = history.state === "AVAILABLE" ? history.value[history.value.length - 1].instrument_name : "Trade";
  return (
    <div className="workspace-container" data-testid="journal-trade-page">
      <WorkspaceToolbar title={name} subtitle="One trade of your journal, with every version you saved." asOf={ctx.evidenceTime}
        actions={<Link href="/trade-journal" className={buttonClass()}>All trades</Link>} />
      {history.state === "AVAILABLE" ? <TradeDetail revisions={history.value} today={new Date().toISOString().slice(0, 10)} />
        : <StateNotice tone="warning" title="This trade could not be read" role="status">{unreadText(history)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
