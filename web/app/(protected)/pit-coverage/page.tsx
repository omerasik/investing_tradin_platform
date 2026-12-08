import { EvidenceReviewLinks } from "../../components/evidence-review-links";
import { PitEvidenceCoverageBanner, PitEvidenceCoverageView } from "../../components/pit-evidence-coverage-view";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { authorityUrl, getWorkspaceContext, stateText } from "../../lib/data-access";
import { PIT_COVERAGE_LIMIT, parsePitEvidenceCoverage } from "../../lib/pit-evidence-coverage";
import { readEvidence } from "../../operator-contracts";

export const dynamic = "force-dynamic";

export default async function PitEvidenceCoveragePage() {
  const ctx = await getWorkspaceContext();
  // No stale_after_hours: a threshold carries economic meaning and is never assumed here.
  const result = await readEvidence<unknown>(
    authorityUrl(ctx.origin, `/operator-dashboard/pit-evidence-coverage?limit=${PIT_COVERAGE_LIMIT}`),
    ctx.protectedApi,
    "The PIT evidence coverage is unavailable.",
  );
  const page = result.state === "AVAILABLE" ? parsePitEvidenceCoverage(result.value) : null;
  const unavailable = result.state !== "AVAILABLE"
    ? stateText(result)
    : page === null ? "UNAVAILABLE: the response did not match the expected coverage contract and is not shown." : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar
        title="PIT Evidence Coverage"
        subtitle="Which point-in-time evidence families exist per instrument, and how recent their knowledge time is. Read only."
        status={page?.state ?? "UNAVAILABLE"}
        asOf={page?.as_of ?? ctx.evidenceTime}
      />
      <EvidenceReviewLinks current="pit-coverage" />
      <PitEvidenceCoverageBanner />
      {page ? <PitEvidenceCoverageView page={page} /> : (
        <section className="panel" aria-label="Coverage matrix" data-pit-state="UNAVAILABLE">
          <p className="empty-state">{unavailable}</p>
        </section>
      )}
    </div>
  );
}
