import React from "react";
import Link from "next/link";
import { ResultDetail } from "../../../../components/research-results/result-detail";
import { StateNotice } from "../../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { getResearchResult, getWorkspaceContext, unreadText } from "../../../../lib/data-access";
import { titled } from "../../../../lib/page-title";

export const generateMetadata = titled("Research result");
export const dynamic = "force-dynamic";

export default async function ResultPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ s?: string }> }) {
  const [{ id }, { s }, ctx] = await Promise.all([params, searchParams, getWorkspaceContext()]);
  const view = /^[0-9a-f]{64}$/.test(id) ? await getResearchResult(ctx, id) : null;
  return (
    <div className="workspace-container" data-testid="result-page">
      <WorkspaceToolbar title={view?.state === "AVAILABLE" ? view.value.title : "Research result"} subtitle="A research record. Nothing here trades or admits a strategy." asOf={ctx.evidenceTime} />
      <p className="ui m-0 mb-3 text-sm"><Link href="/strategy-lab/results">All results</Link></p>
      {view?.state === "AVAILABLE" ? <ResultDetail view={view.value} selected={s ?? null} />
        : <StateNotice tone="warning" title="This result could not be read" role="status">{view ? unreadText(view) : "There is no such result."}</StateNotice>}
    </div>
  );
}
