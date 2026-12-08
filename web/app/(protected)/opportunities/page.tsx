import { EvidenceReviewLinks } from "../../components/evidence-review-links";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { OpportunityReviewBanner, OpportunityReviewView } from "../../components/opportunity-review-view";
import { authorityUrl, getWorkspaceContext, stateText } from "../../lib/data-access";
import { OPPORTUNITY_REVIEW_LIMIT, parseOpportunityReview } from "../../lib/opportunity-review";
import { readEvidence } from "../../operator-contracts";

export const dynamic = "force-dynamic";

export default async function OpportunityReviewPage() {
  const ctx = await getWorkspaceContext();
  const result = await readEvidence<unknown>(
    authorityUrl(ctx.origin, `/operator-dashboard/opportunity-review?limit=${OPPORTUNITY_REVIEW_LIMIT}`),
    ctx.protectedApi,
    "The review queue is unavailable.",
  );
  const page = result.state === "AVAILABLE" ? parseOpportunityReview(result.value) : null;
  const unavailable = result.state !== "AVAILABLE"
    ? stateText(result)
    : page === null ? "UNAVAILABLE: the response did not match the expected review-queue contract and is not shown." : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar
        title="Opportunity Review Queue"
        subtitle="What evidence each instrument or candidate still lacks, and which owner review point closes it. Read only."
        status={page?.state ?? "UNAVAILABLE"}
        asOf={page?.as_of ?? ctx.evidenceTime}
      />
      <EvidenceReviewLinks current="review-queue" />
      <OpportunityReviewBanner />
      {page ? <OpportunityReviewView page={page} /> : (
        <section className="panel" aria-label="Review queue items" data-opportunity-state="UNAVAILABLE">
          <p className="empty-state">{unavailable}</p>
        </section>
      )}
    </div>
  );
}
