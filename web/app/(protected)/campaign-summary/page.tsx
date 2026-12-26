import { CampaignSummaryBanner, CampaignSummaryView } from "../../components/campaign-summary-view";
import { StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { authorityUrl, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { CAMPAIGN_SUMMARY_LIMIT, parseCampaignSummary } from "../../lib/campaign-summary";
import { readEvidence } from "../../operator-contracts";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Research campaigns");
export const dynamic = "force-dynamic";

export default async function CampaignSummaryPage() {
  const ctx = await getWorkspaceContext();
  const result = await readEvidence<unknown>(
    authorityUrl(ctx.origin, `/operator-dashboard/research-campaign-summary?limit=${CAMPAIGN_SUMMARY_LIMIT}`),
    ctx.protectedApi,
    "The research campaign summary is unavailable.",
  );
  const page = result.state === "AVAILABLE" ? parseCampaignSummary(result.value) : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Research campaigns" asOf={page?.as_of ?? ctx.evidenceTime}
        subtitle="How many variants each study tried and how they were tested. The more variants are tried, the easier it is to find a good result by luck." />
      <CampaignSummaryBanner />
      {page ? <CampaignSummaryView page={page} /> : (
        <section aria-label="Campaign studies" data-campaign-state="UNAVAILABLE">
          <StateNotice title="The summary is unavailable" tone="warning">
            {result.state !== "AVAILABLE" ? unreadText(result) : "The answer did not match the expected format, so it is not shown."}
          </StateNotice>
        </section>
      )}
    </div>
  );
}
