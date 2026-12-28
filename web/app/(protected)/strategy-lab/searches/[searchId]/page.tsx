import React from "react";
import { FUTURES_LIMITS, ResearchLimits } from "../../../../components/research-results/limits";
import Link from "next/link";
import { notFound } from "next/navigation";
import { SearchDetailView } from "../../../../components/strategy-searches/search-detail";
import { buttonClass } from "../../../../components/ui/button";
import { StateNotice } from "../../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { getStrategySearch, getWorkspaceContext, unreadText } from "../../../../lib/data-access";
import { isReason, isSearchId } from "../../../../lib/strategy-searches";
import { titled } from "../../../../lib/page-title";

export const generateMetadata = titled("Search");
export const dynamic = "force-dynamic";

export default async function SearchPage({ params, searchParams }: { params: Promise<{ searchId: string }>; searchParams?: Promise<{ reason?: string; from?: string }> }) {
  const { searchId } = await params; const { reason = "", from = "" } = (await searchParams) ?? {};
  if (!isSearchId(searchId)) notFound();
  const ctx = await getWorkspaceContext();
  const detail = await getStrategySearch(ctx, searchId, isReason(String(reason)) ? String(reason) : null, /^\d{1,4}$/.test(String(from)) ? Number(from) : 0);
  if (detail.state === "EMPTY") notFound();
  return (
    <div className="workspace-container" data-testid="search-page">
      <WorkspaceToolbar title={detail.state === "AVAILABLE" ? `Search on ${detail.value.search.market}` : "Search"} subtitle="What was tried, what was rejected and why." asOf={ctx.evidenceTime}
        actions={<Link href="/strategy-lab/searches" className={buttonClass()}>All searches</Link>} />
      <ResearchLimits items={FUTURES_LIMITS} />
      {detail.state === "AVAILABLE" ? <SearchDetailView detail={detail.value} />
        : <StateNotice tone="warning" title="This search could not be read" role="status">{unreadText(detail)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
