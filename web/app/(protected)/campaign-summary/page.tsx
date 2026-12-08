import { CampaignSummaryBanner, CampaignSummaryView } from "../../components/campaign-summary-view";
import { EvidenceReviewLinks } from "../../components/evidence-review-links";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { authorityUrl, getWorkspaceContext, stateText } from "../../lib/data-access";
import { CAMPAIGN_SUMMARY_LIMIT, parseCampaignSummary } from "../../lib/campaign-summary";
import { readEvidence } from "../../operator-contracts";

export const dynamic = "force-dynamic";

export default async function CampaignSummaryPage() {
  const ctx = await getWorkspaceContext();
  const result = await readEvidence<unknown>(
    authorityUrl(ctx.origin, `/operator-dashboard/research-campaign-summary?limit=${CAMPAIGN_SUMMARY_LIMIT}`),
    ctx.protectedApi,
    "The research campaign summary is unavailable.",
  );
  const page = result.state === "AVAILABLE" ? parseCampaignSummary(result.value) : null;
  const unavailable = result.state !== "AVAILABLE"
    ? stateText(result)
    : page === null ? "UNAVAILABLE: the response did not match the expected campaign-summary contract and is not shown." : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar
        title="Research Campaign Summary"
        subtitle="Counts and identities of recorded walk-forward reports across studies. Gross, search-tier, read only."
        status={page?.state ?? "UNAVAILABLE"}
        statusLabel={page ? "GROSS_NON_PROMOTABLE" : undefined}
        asOf={page?.as_of ?? ctx.evidenceTime}
      />
      <EvidenceReviewLinks current="campaign" />
      <CampaignSummaryBanner />
      {page ? <CampaignSummaryView page={page} /> : (
        <section className="panel" aria-label="Campaign studies" data-campaign-state="UNAVAILABLE">
          <p className="empty-state">{unavailable}</p>
        </section>
      )}
    </div>
  );
}
