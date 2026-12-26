import React from "react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { IdeaDetail } from "../../../../components/ideas/idea-detail";
import { buttonClass } from "../../../../components/ui/button";
import { StateNotice } from "../../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { getIdea, getWorkspaceContext, unreadText } from "../../../../lib/data-access";
import { titled } from "../../../../lib/page-title";

export const generateMetadata = titled("Idea");
export const dynamic = "force-dynamic";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function IdeaPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const { ideaId } = await params;
  if (!UUID.test(ideaId)) notFound();
  const ctx = await getWorkspaceContext();
  const history = await getIdea(ctx, ideaId);
  if (history.state === "EMPTY") notFound();
  const name = history.state === "AVAILABLE" ? history.value[history.value.length - 1].instrument_name : "Idea";
  return (
    <div className="workspace-container" data-testid="idea-page">
      <WorkspaceToolbar title={name} subtitle="One of your ideas, with every version you saved." asOf={ctx.evidenceTime}
        actions={<Link href="/investments/ideas" className={buttonClass()}>All ideas</Link>} />
      {history.state === "AVAILABLE" ? <IdeaDetail revisions={history.value} today={new Date().toISOString().slice(0, 10)} />
        : <StateNotice tone="warning" title="This idea could not be read" role="status">{unreadText(history)} Nothing was changed. Reload the page to try again.</StateNotice>}
    </div>
  );
}
