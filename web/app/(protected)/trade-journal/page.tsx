import React from "react";
import { JournalWorkspace } from "../../components/trade-journal/journal-workspace";
import { StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { getTradeJournal, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { plannedTradeOf } from "../../lib/trade-journal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Trade journal");
export const dynamic = "force-dynamic";

/** Trades made elsewhere, typed by the reader, and what they add up to. No order is placed from here. */
export default async function TradeJournalPage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const ctx = await getWorkspaceContext();
  const query = (await searchParams) ?? {};
  const from = typeof query.from === "string" ? query.from : "";
  const journal = await getTradeJournal(ctx, /^\d{1,4}$/.test(from) ? Number(from) : 0);
  return (
    <div className="workspace-container" data-testid="trade-journal-page">
      <WorkspaceToolbar title="Trade journal" subtitle="Write down the trades you made with your broker and why, then see what works for you. Nothing here places an order." asOf={ctx.evidenceTime} />
      {journal.state === "AVAILABLE" ? <JournalWorkspace journal={journal.value} today={new Date().toISOString().slice(0, 10)} planned={plannedTradeOf(query)} />
        : <StateNotice tone="warning" title="Your journal could not be read" role="status">{unreadText(journal)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
