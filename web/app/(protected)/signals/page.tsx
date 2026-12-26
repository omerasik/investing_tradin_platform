import { getSignalDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, OriginBadge, PointList, RecordSection, RecordView, When, chosen, hrefWith } from "../../components/browse";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StateNotice } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords, statusMeaning } from "../../lib/status-language";
import { trimDecimal } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Signals");
export const dynamic = "force-dynamic";

/** Every state the signal lifecycle stores. */
const STATUSES = ["CANDIDATE", "VALIDATED", "BLOCKED_BY_RISK", "BLOCKED_BY_DATA", "WAITING_FOR_ENTRY", "ACTIVE", "PARTIALLY_FILLED",
  "FILLED", "INVALIDATED", "EXPIRED", "CLOSED", "CANCELLED"];

const EXPIRY: Record<string, { label: string; status: string }> = {
  CURRENT: { label: "Still valid", status: "ACTIVE" },
  OVERDUE: { label: "Past its expiry, not closed", status: "OVERDUE" },
  EXPIRED: { label: "Expired", status: "DISABLED" },
};

export default async function SignalsPage({ searchParams }: {
  searchParams?: Promise<{ status?: string; instrument?: string; strategy_version?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const filters = { status: chosen(params?.status), instrument: chosen(params?.instrument), strategy_version: chosen(params?.strategy_version) };
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getSignalDiscovery(ctx, { ...filters, limit: 20, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.signal_id;
  const signal = items.find((item) => item.signal_id === selectedId);
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Signals" asOf={page?.as_of ?? ctx.evidenceTime}
        subtitle="What each strategy suggested, why, and how it ended. A signal is not an order: nothing on this page can place one." />

      <FilterBar resetHref="/signals" ariaLabel="Signal filters" groups={[
        { id: "filter-signal-status", name: "status", label: "Status", defaultValue: filters.status ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...STATUSES.map((value) => ({ value, label: codeWords(value) }))] },
      ]}>
        <SearchField id="signal-instrument-search" name="instrument" defaultValue={filters.instrument ?? ""} placeholder="Exact instrument ID" label="Instrument" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Recorded signals" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.signal_id,
            href: hrefWith("/signals", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.signal_id }),
            title: `${codeWords(item.direction)} ${item.instrument}`,
            note: <>{item.strategy_version}, <When value={item.created_at} dateOnly /></>,
            aside: <StatusPill status={item.status} label={codeWords(item.status)} className="text-xs" />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No signal matches these filters." : "No signal is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/signals"
                searchParams={{ status: filters.status ?? "", instrument: filters.instrument ?? "", strategy_version: filters.strategy_version ?? "" }} />
            </div>
          ) : null} />
      }>
        {signal ? (
          <RecordView label="Signal details" title={`${codeWords(signal.direction)} ${signal.instrument}`}
            note={<>Suggested by {signal.strategy_version} on <When value={signal.created_at} /></>}
            badges={<>
              <StatusPill status={signal.status} label={codeWords(signal.status)} />
              <StatusPill status={EXPIRY[signal.expiry_state]?.status ?? signal.expiry_state} label={EXPIRY[signal.expiry_state]?.label ?? codeWords(signal.expiry_state)} />
              <OriginBadge classification={signal.evidence_classification} />
            </>}>
            <RecordSection title="Reason">
              <p className="ui m-0 max-w-[80ch]">{signal.explanation}</p>
            </RecordSection>

            <RecordSection title="What speaks against it">
              <PointList items={signal.contradicting_evidence} empty="Nothing is recorded against this signal. That does not mean nothing exists." />
            </RecordSection>

            <RecordSection title="Checks">
              <Facts items={[
                { label: "Passed", value: signal.passed_stages.map(codeWords).join(", ") || "None" },
                { label: "Failed", value: signal.failed_stages.map(codeWords).join(", ") || "None" },
                { label: "Latest result", value: codeWords(signal.latest_reason) },
                { label: "Strength (0 to 1)", value: trimDecimal(signal.strength) },
                { label: "Confidence (0 to 1)", value: trimDecimal(signal.confidence) },
                { label: "Data quality (0 to 1)", value: trimDecimal(signal.data_quality_score) },
                { label: "Valid until", value: <When value={signal.expires_at} /> },
              ]} />
            </RecordSection>

            <RecordSection title="History">
              {signal.lifecycle.length > 0 ? (
                <ol aria-label="Signal history" className="ui m-0 flex list-none flex-col gap-2 p-0">
                  {signal.lifecycle.map((event) => (
                    <li key={event.event_id} className="ui border-l-2 border-line pl-3" title={event.evidence_references.join(", ") || undefined}>
                      <span className="font-medium">{codeWords(event.from_status)} to {statusMeaning(event.to_status).kind === "unknown" ? codeWords(event.to_status).toLowerCase() : statusMeaning(event.to_status).label.toLowerCase()}</span>
                      <span className="block text-xs text-fg-muted"><When value={event.occurred_at} />, by {event.actor}: {codeWords(event.reason)}</span>
                    </li>
                  ))}
                </ol>
              ) : <Missing>No change of state is recorded.</Missing>}
            </RecordSection>

            <ProvenancePanel source="Signal lifecycle (PostgreSQL)" recordId={signal.signal_id} version={signal.strategy_version} asOf={signal.created_at}
              limitations={["Research and paper trading only. A signal has no authority to trade.", ...(signal.validation_id ? [`Validation ${signal.validation_id}`] : [])]} />
          </RecordView>
        ) : (
          <StateNotice title={items.length > 0 ? "That signal is not on this page of results" : "Nothing to show"}>
            {items.length > 0 ? "Choose a signal from the list." : filtered ? "Change or reset the filters." : "Signals appear here once a strategy records one."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
