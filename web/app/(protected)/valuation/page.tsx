import React from "react";
import { getFundamentalsWorkspace, getWorkspaceContext } from "../../lib/data-access";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { DemoEvidenceBanner } from "../../components/demo-evidence-banner";
import { StateNotice } from "../../components/ui/panel";
import { ValuationWorkspace } from "../../components/valuation/valuation-workspace";
import { filedInputs, type FiledInputs } from "../../lib/valuation-calculator";
import { titled } from "../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Valuation");

const ID = /^(?:[A-Za-z0-9_-]|\.(?!\.)|:){1,240}$/;

export default async function ValuationPage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const asked = (await searchParams)?.instrument;
  const instrumentId = typeof asked === "string" && ID.test(asked) ? asked : null;
  let filed: FiledInputs | null = null;
  if (instrumentId) {
    const result = await getFundamentalsWorkspace(await getWorkspaceContext(), { instrumentId, asOfDay: null });
    if (result.state === "AVAILABLE" && result.value.state === "AVAILABLE") filed = filedInputs(result.value);
  }
  return (
    <div className="workspace-container" data-testid="valuation-page">
      <WorkspaceToolbar
        title={filed ? `${filed.name} valuation` : "Valuation"}
        subtitle="What a share is worth under your own assumptions, and what growth its price assumes. This is a calculation only: nothing is saved."
      />
      {filed?.synthetic ? <DemoEvidenceBanner message="This company was made up to test the platform. Its figures describe no real business." /> : null}
      {asked !== undefined && !filed ? (
        <StateNotice tone="warning" title="No company figures were found for this instrument" className="mb-4">You can still type the numbers yourself.</StateNotice>
      ) : null}
      <ValuationWorkspace key={instrumentId ?? "none"} filed={filed} />
    </div>
  );
}
