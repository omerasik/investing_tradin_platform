import Link from "next/link";
import { getNewsEventDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, OriginBadge, RecordSection, RecordView, When, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { newsStanding, type NewsStanding } from "../../lib/news-standing";
import { codeWords, statusMeaning } from "../../lib/status-language";
import { trimDecimal } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("News & events");
export const dynamic = "force-dynamic";

/** The event types and revision kinds the news authority stores. */
const EVENT_TYPES = ["EARNINGS", "GUIDANCE", "CORPORATE_ACTION", "INDEX_CHANGE", "MERGER_ACQUISITION", "REGULATORY", "MANAGEMENT",
  "PRODUCT", "LITIGATION", "CREDIT", "MACRO_RELEASE", "GEOPOLITICAL", "OTHER"];
const REVISIONS = [
  { value: "INITIAL", label: "First reports" }, { value: "FOLLOW_UP", label: "Follow-ups" },
  { value: "CORRECTION", label: "Corrections" }, { value: "RETRACTION", label: "Retractions" },
];

const STANDING_BADGE: Record<NewsStanding, { label: string; className: string } | null> = {
  CURRENT: null,
  CORRECTS: { label: "Correction", className: "badge badge-warning" },
  CORRECTED: { label: "Corrected later", className: "badge badge-warning" },
  RETRACTS: { label: "Retraction", className: "badge badge-danger" },
  RETRACTED: { label: "Withdrawn", className: "badge badge-danger" },
};

export default async function NewsPage({ searchParams }: {
  searchParams?: Promise<{ instrument?: string; entity?: string; category?: string; correction_state?: string; start?: string; end?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const pick = (value: string | undefined) => (value && value.trim() !== "ALL" ? value.trim() || undefined : undefined);
  const filters = {
    instrument: pick(params?.instrument), entity: pick(params?.entity), category: pick(params?.category),
    correction_state: pick(params?.correction_state), start: pick(params?.start), end: pick(params?.end),
  };
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getNewsEventDiscovery(ctx, { ...filters, limit: 20, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const providerState = page?.provider_state ?? "EXTERNAL_BLOCKED";
  const selectedId = params?.selected || items[0]?.event_id;
  const selected = items.find((item) => item.event_id === selectedId);
  const standing = selected ? newsStanding(selected) : "CURRENT";
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="News & events" asOf={ctx.evidenceTime}
        subtitle="Company and market events on record, with every correction. This is not a live feed, and an event never creates an order." />

      {providerState === "EXTERNAL_BLOCKED" ? (
        <div className="mb-4" data-state={providerState}>
          <StateNotice tone="blocked" title="No news provider is connected">
            {items.length > 0 ? "The events below did not come from an approved provider. They show how corrections are handled and are not news to act on." : "Real news appears here once a provider is approved."}
          </StateNotice>
        </div>
      ) : null}

      <FilterBar resetHref="/news" ariaLabel="News filters" groups={[
        { id: "filter-news-category", name: "category", label: "Kind of event", defaultValue: filters.category ?? "ALL",
          options: [{ label: "All kinds", value: "ALL" }, ...EVENT_TYPES.map((value) => ({ value, label: codeWords(value) }))] },
        { id: "filter-news-correction-state", name: "correction_state", label: "Revision", defaultValue: filters.correction_state ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...REVISIONS] },
      ]}>
        <SearchField id="filter-news-instrument" name="instrument" defaultValue={filters.instrument ?? ""} placeholder="Exact instrument ID" label="Instrument" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Events" selectedId={selectedId}
          items={items.map((item) => {
            const badge = STANDING_BADGE[newsStanding(item)];
            return {
              id: item.event_id,
              href: hrefWith("/news", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.event_id }),
              title: item.headline,
              note: <>{codeWords(item.category)}, <When value={item.published_at} dateOnly /></>,
              aside: badge ? <span className={badge.className}>{badge.label}</span> : null,
            };
          })}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No event matches these filters." : "No event is on record.") : unreadText(discovery)}
          footer={page && items.length > 0 && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/news" searchParams={filters} />
            </div>
          ) : null} />
      }>
        {selected ? (
          <RecordView label="Event details" title={selected.headline}
            note={<>{codeWords(selected.category)}, published <When value={selected.published_at} /></>}
            badges={<>
              {STANDING_BADGE[standing] ? <span className={STANDING_BADGE[standing]!.className} data-revision-kind={selected.revision_kind}>{STANDING_BADGE[standing]!.label}</span> : null}
              <OriginBadge classification={selected.source} />
            </>}>
            {standing === "RETRACTED" || standing === "RETRACTS" ? (
              <StateNotice tone="negative" title={standing === "RETRACTED" ? "This report was withdrawn" : "This withdraws an earlier report"}>
                Do not treat the original claim as current.
              </StateNotice>
            ) : standing === "CORRECTED" ? (
              <StateNotice tone="warning" title="A later report corrects this one">Read the correction before you use these details.</StateNotice>
            ) : null}

            <RecordSection title="Instruments it mentions">
              {selected.entities.length > 0 ? (
                <DataTable caption="Linked instruments" captionHidden className="mb-0">
                  <thead><tr><th scope="col">Instrument</th><th scope="col">Match</th><th scope="col">How it was matched</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
                  <tbody>
                    {selected.entities.map((entity) => (
                      <tr key={entity.entity_link_id}>
                        <td className="font-medium">{entity.instrument}</td>
                        <td title={`Recorded confidence ${entity.confidence}`}>
                          {entity.ambiguous ? <span className="badge badge-warning">Ambiguous, not exact</span> : "Exact"}
                        </td>
                        <td>{codeWords(entity.method)}</td>
                        <td>
                          <span className="flex gap-4">
                            <Link href={hrefWith("/instruments", { selected: entity.instrument })} className="text-accent-fg">Instrument</Link>
                            <Link href={hrefWith("/investments", { instrument: entity.instrument })} className="text-accent-fg">Theses</Link>
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
              ) : <Missing>No instrument is linked to this event.</Missing>}
            </RecordSection>

            <RecordSection title="When it was known" description="Research may use an event only from the moment it was received here.">
              <Facts items={[
                { label: "Published", value: <When value={selected.published_at} /> },
                { label: "Last changed by the source", value: <When value={selected.source_updated_at} /> },
                { label: "Received here", value: <When value={selected.ingested_at} /> },
              ]} />
            </RecordSection>

            <RecordSection title="Corrections">
              {selected.correction_chain.length > 0 ? (
                <ol aria-label="Revision history" className="ui m-0 flex list-none flex-col gap-1.5 p-0">
                  {selected.correction_chain.map((link) => {
                    const otherId = link.predecessor_id === selected.document_revision_id ? link.successor_id : link.predecessor_id;
                    const other = items.find((item) => item.document_revision_id === otherId);
                    const verb = link.relation.toLowerCase().replaceAll("_", " ");
                    const headline = other
                      ? <Link href={hrefWith("/news", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: other.event_id })} className="text-accent-fg">{other.headline}</Link>
                      : <code title={otherId}>{otherId.slice(0, 8)}</code>;
                    return (
                      <li key={`${link.predecessor_id}-${link.successor_id}`} className="ui" data-relation={link.relation}>
                        {link.successor_id === selected.document_revision_id ? <>This report {verb}: {headline}</> : <>A later report {verb} this one: {headline}</>}
                      </li>
                    );
                  })}
                </ol>
              ) : <Missing>No correction or retraction is recorded.</Missing>}
            </RecordSection>

            <div className="flex flex-col gap-2">
              <TechnicalDetails summary="Source, rights and recorded scores">
                <Facts items={[
                  { label: "Source", value: selected.source },
                  { label: "Source version", value: selected.source_version },
                  { label: "Terms version", value: selected.source_terms_version },
                  { label: "Rights", value: codeWords(selected.rights_state) },
                  { label: "Provider connected", value: selected.provider_activated ? "Yes" : "No" },
                  { label: "Assessment", value: selected.assessment_status ? statusMeaning(selected.assessment_status).label : null },
                  { label: "Time horizon", value: codeWords(selected.horizon) },
                  { label: "Novelty", value: trimDecimal(selected.novelty) },
                  { label: "Urgency", value: trimDecimal(selected.urgency) },
                  { label: "Uncertainty", value: trimDecimal(selected.uncertainty) },
                  { label: "Credibility", value: selected.credibility === null ? null : trimDecimal(selected.credibility) },
                ]} />
                <p className="ui m-0 mt-3 text-xs">The scores run from 0 to 1 on fixed scales with no recorded basis. Do not rank events by them.</p>
              </TechnicalDetails>
              <ProvenancePanel source="News / Event Intelligence Authority" recordId={selected.event_id} version={String(selected.revision)}
                contentHash={selected.content_fingerprint} asOf={selected.published_at}
                limitations={[...selected.limitations, `Recorded reference: ${selected.provenance_reference}`,
                  "Only the latest recorded state is shown; a past state cannot be queried here."]} />
            </div>
          </RecordView>
        ) : (
          <StateNotice title={items.length > 0 ? "That event is not on this page of results" : "Nothing to show"}>
            {items.length > 0 ? "Choose an event from the list." : filtered ? "Change or reset the filters." : "Events appear here once they are recorded."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
