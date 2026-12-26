import { getRiskDecisions, getCommandCenterEvidence, getSreEvidence, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, PointList, RecordSection, RecordView, When, chosen, hrefWith } from "../../components/browse";
import { FILTER_FIELD, FILTER_INPUT, FILTER_LABEL, FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { PaperRiskStrip } from "../../components/paper-risk-strip";
import { emergencyStop } from "../../lib/emergency-stop";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { formatPrice, trimDecimal } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Risk decisions");
export const dynamic = "force-dynamic";

function outcome(approved: boolean) {
  return <StatusPill status={approved ? "APPROVED" : "REJECTED"} label={approved ? "Allowed" : "Refused"} />;
}

function limitText(value: unknown): string {
  return typeof value === "string" ? codeWords(trimDecimal(value)) : JSON.stringify(value) ?? "";
}

const flag = (value: string | undefined) => (value === "true" ? true : value === "false" ? false : undefined);

export default async function RiskPage({ searchParams }: {
  searchParams?: Promise<{
    approved?: string; has_reservation?: string; account_id?: string; policy_version_id?: string; business_date?: string;
    selected?: string; offset?: string;
  }>;
}) {
  const params = await searchParams;
  const filters = {
    approved: chosen(params?.approved), has_reservation: chosen(params?.has_reservation), account_id: chosen(params?.account_id),
    policy_version_id: chosen(params?.policy_version_id), business_date: chosen(params?.business_date),
  };
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const [command, operations, discovery] = await Promise.all([
    getCommandCenterEvidence(ctx), getSreEvidence(ctx),
    getRiskDecisions(ctx, { ...filters, approved: flag(filters.approved), has_reservation: flag(filters.has_reservation), limit: 20, offset }),
  ]);
  const platform = operations.state === "AVAILABLE" ? operations.value : undefined;
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.risk_decision_id;
  const decision = items.find((item) => item.risk_decision_id === selectedId);
  const limits = Object.entries(decision?.policy_limits ?? {});
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Risk decisions" asOf={ctx.evidenceTime}
        subtitle="Every paper order is checked against fixed limits first. This is the record of what was allowed or refused, and why. No decision can be overridden here." />

      <PaperRiskStrip stop={emergencyStop(command)} riskStatus={platform?.risk_status} />

      <FilterBar resetHref="/risk" ariaLabel="Risk decision filters" groups={[
        { id: "filter-risk-approved", name: "approved", label: "Decision", defaultValue: filters.approved ?? "ALL",
          options: [{ label: "All", value: "ALL" }, { label: "Allowed", value: "true" }, { label: "Refused", value: "false" }] },
        { id: "filter-risk-reservation", name: "has_reservation", label: "Money set aside", defaultValue: filters.has_reservation ?? "ALL",
          options: [{ label: "All", value: "ALL" }, { label: "Yes", value: "true" }, { label: "No", value: "false" }] },
      ]}>
        <SearchField id="filter-risk-account" name="account_id" defaultValue={filters.account_id ?? ""} placeholder="Exact account ID" label="Account" />
        {filters.policy_version_id ? <input type="hidden" name="policy_version_id" value={filters.policy_version_id} /> : null}
        <div className={FILTER_FIELD}>
          <label htmlFor="filter-risk-business-date" className={FILTER_LABEL}>Trading day</label>
          <input id="filter-risk-business-date" name="business_date" type="date" defaultValue={filters.business_date ?? ""} className={FILTER_INPUT} />
        </div>
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Decisions" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.risk_decision_id,
            href: hrefWith("/risk", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.risk_decision_id }),
            title: item.account_id ?? item.policy_name,
            note: <>{item.reasons.length > 0 ? item.reasons.map(codeWords).join(", ") : "No reason recorded"}, <When value={item.decided_at} dateOnly /></>,
            aside: outcome(item.approved),
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No decision matches these filters." : "No risk decision is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/risk"
                searchParams={Object.fromEntries(Object.entries(filters).map(([key, value]) => [key, value ?? ""]))} />
            </div>
          ) : null} />
      }>
        {decision ? (
          <RecordView label="Risk decision details" title={decision.approved ? "The order was allowed" : "The order was refused"}
            note={<>{decision.account_id ? `Account ${decision.account_id}` : "No account recorded"}, decided <When value={decision.decided_at} /></>}
            badges={outcome(decision.approved)}>
            <RecordSection title="Reasons">
              <PointList items={decision.reasons.map(codeWords)} empty="No reason is recorded." />
            </RecordSection>

            <RecordSection title="Money set aside" description="An allowed order sets aside part of the account's limit, so two orders cannot use the same room.">
              {decision.reservation_id ? (
                <Facts items={[
                  { label: "Amount", value: formatPrice(decision.reserved_notional) },
                  { label: "Trading day", value: decision.business_date },
                  { label: "Set aside at", value: <When value={decision.reservation_created_at} /> },
                ]} />
              ) : <Missing>Nothing was set aside.</Missing>}
            </RecordSection>

            <RecordSection title="Limits in force" description={`${decision.policy_name}, version ${decision.policy_version}`}>
              {limits.length > 0
                ? <Facts items={limits.map(([key, value]) => ({ label: codeWords(key), value: limitText(value) }))} />
                : <Missing>The limits are not recorded.</Missing>}
            </RecordSection>

            <div className="flex flex-col gap-2">
              <TechnicalDetails summary="Record identities">
                <Facts items={[
                  { label: "Paper order", value: <code>{decision.intent_id}</code> },
                  { label: "Policy version", value: <code>{decision.policy_version_id}</code> },
                  { label: "Money set aside", value: decision.reservation_id ? <code>{decision.reservation_id}</code> : null },
                ]} />
              </TechnicalDetails>
              <ProvenancePanel source="Risk decisions (PostgreSQL)" recordId={decision.risk_decision_id} version={decision.policy_version}
                contentHash={decision.policy_content_hash} asOf={decision.decided_at}
                limitations={["Decisions never change once recorded. This page cannot evaluate, override, release or reserve.", "Research and paper trading only."]} />
            </div>
          </RecordView>
        ) : (
          <StateNotice title={items.length > 0 ? "That decision is not on this page of results" : "Nothing to show"}>
            {items.length > 0 ? "Choose a decision from the list." : filtered ? "Change or reset the filters." : "Decisions appear here once a paper order has been checked."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
