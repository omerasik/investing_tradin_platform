import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { OpportunityReviewView } from "../../components/opportunity-review-view";
import { StateNotice } from "../../components/ui/panel";
import { authorityUrl, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { OPPORTUNITY_REVIEW_BANNER, OPPORTUNITY_REVIEW_LIMIT, parseOpportunityReview } from "../../lib/opportunity-review";
import { readEvidence } from "../../operator-contracts";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Review queue");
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
    ? unreadText(result)
    : page === null ? "The response did not match the expected format, so it is not shown." : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Review queue" asOf={page?.as_of ?? ctx.evidenceTime}
        subtitle="What each candidate still lacks before anyone could rely on it, and which owner decision closes the gap." />
      <p className="ui m-0 mb-4 text-sm text-fg-muted" role="note" data-opportunity-banner>{OPPORTUNITY_REVIEW_BANNER}</p>
      {page ? <OpportunityReviewView page={page} /> : (
        <section aria-label="Review queue items" data-opportunity-state="UNAVAILABLE">
          <StateNotice tone="warning" title="The review queue could not be read">{unavailable}</StateNotice>
        </section>
      )}
    </div>
  );
}
