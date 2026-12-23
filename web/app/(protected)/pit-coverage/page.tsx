import React from "react";
import { PitEvidenceCoverageView } from "../../components/pit-evidence-coverage-view";
import { StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { authorityUrl, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { PIT_COVERAGE_LIMIT, parsePitEvidenceCoverage } from "../../lib/pit-evidence-coverage";
import { readEvidence } from "../../operator-contracts";

export const dynamic = "force-dynamic";

/** Which kinds of data are stored for each instrument and up to when they were known. Read-only. */
export default async function CoveragePage() {
  const ctx = await getWorkspaceContext();
  // No stale_after_hours: a threshold carries economic meaning and is never assumed here.
  const result = await readEvidence<unknown>(
    authorityUrl(ctx.origin, `/operator-dashboard/pit-evidence-coverage?limit=${PIT_COVERAGE_LIMIT}`),
    ctx.protectedApi,
    "The coverage is unavailable.",
  );
  const page = result.state === "AVAILABLE" ? parsePitEvidenceCoverage(result.value) : null;
  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Data coverage" asOf={page?.as_of ?? ctx.evidenceTime}
        subtitle={<>What is stored for each instrument. <span role="note">It does not say that the data is enough for a decision, and it recommends nothing.</span></>} />
      {page ? <PitEvidenceCoverageView page={page} /> : (
        <section aria-label="Coverage matrix" data-pit-state="UNAVAILABLE">
          <StateNotice tone="warning" title="The coverage could not be read">{unreadText(result)}</StateNotice>
        </section>
      )}
    </div>
  );
}
