import type { Metadata } from "next";
import Link from "next/link";
import { getInstrumentDetail, getInstrumentDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, OriginBadge, RecordSection, RecordView, When, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StatusPill } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { trimDecimal } from "../../lib/format-decimal";

export const metadata: Metadata = { title: "Instruments" };
export const dynamic = "force-dynamic";

/** The asset classes and lifecycle states the instrument master stores. */
const ASSET_CLASSES = [
  { value: "EQUITY", label: "Stocks" }, { value: "ETF", label: "ETFs" }, { value: "CRYPTO", label: "Crypto" },
  { value: "FOREX", label: "Currencies" }, { value: "COMMODITY", label: "Commodities" },
];
const LIFECYCLES = [{ value: "ACTIVE", label: "Active" }, { value: "DELISTED", label: "Delisted" }];

const assetLabel = (code: string) =>
  ({ EQUITY: "Stock", ETF: "ETF", CRYPTO: "Crypto", FOREX: "Currency pair", COMMODITY: "Commodity" } as Record<string, string>)[code] ?? codeWords(code);

export default async function InstrumentsPage({ searchParams }: {
  searchParams?: Promise<{ query?: string; asset_class?: string; lifecycle_status?: string; selected?: string; offset?: string; limit?: string }>;
}) {
  const params = await searchParams;
  const query = params?.query?.trim() || undefined;
  const assetClass = params?.asset_class && params.asset_class !== "ALL" ? params.asset_class : undefined;
  const lifecycle = params?.lifecycle_status && params.lifecycle_status !== "ALL" ? params.lifecycle_status : undefined;
  const offset = Number(params?.offset ?? 0) || 0;
  const limit = Number(params?.limit ?? 20) || 20;

  const ctx = await getWorkspaceContext();
  const discovery = await getInstrumentDiscovery(ctx, { query, asset_class: assetClass, lifecycle_status: lifecycle, limit, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.instrument_id;
  const detailResult = selectedId ? await getInstrumentDetail(ctx, selectedId) : undefined;
  const detail = detailResult?.state === "AVAILABLE" ? detailResult.value : undefined;
  const filters = { query, asset_class: assetClass, lifecycle_status: lifecycle };

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Instruments" asOf={ctx.evidenceTime}
        subtitle="Every stock, fund, currency and coin on file, with the names and codes it has traded under."
        actions={<Link href="/instruments/screener" data-testid="open-screener" className={buttonClass()}>Compare companies</Link>} />

      <FilterBar resetHref="/instruments" ariaLabel="Instrument filters" groups={[
        { id: "filter-asset-class", name: "asset_class", label: "Type", defaultValue: assetClass ?? "ALL", options: [{ label: "All types", value: "ALL" }, ...ASSET_CLASSES] },
        { id: "filter-lifecycle-status", name: "lifecycle_status", label: "Status", defaultValue: lifecycle ?? "ALL", options: [{ label: "All", value: "ALL" }, ...LIFECYCLES] },
      ]}>
        <SearchField id="instrument-search" name="query" defaultValue={query ?? ""} placeholder="Symbol or ID" label="Search instruments" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="On file" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.instrument_id,
            href: hrefWith("/instruments", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.instrument_id }),
            title: item.canonical_symbol,
            label: `Show ${item.canonical_symbol}`,
            note: `${assetLabel(item.asset_class)}, ${item.venue}`,
            aside: item.ambiguous_mapping ? <span className="badge badge-warning">Ambiguous</span>
              : item.synthetic_demo ? <OriginBadge classification={null} syntheticFlag />
              : item.lifecycle_status !== "ACTIVE" ? <StatusPill status={item.lifecycle_status} className="text-xs" /> : null,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY"
            ? (query || assetClass || lifecycle ? "Nothing on file matches these filters." : "No instrument has been registered yet.")
            : unreadText(discovery)}
          footer={page && items.length > 0 && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more}
                basePath="/instruments" searchParams={filters} />
            </div>
          ) : null} />
      }>
        {detail ? (
          <RecordView label="Instrument details" title={detail.canonical_symbol}
            note={`${codeWords(detail.instrument_type)} on ${detail.exchange_name}, quoted in ${detail.quote_currency}`}
            badges={<>
              <StatusPill status={detail.lifecycle_status} />
              {detail.synthetic_demo ? <OriginBadge classification={null} syntheticFlag /> : null}
              {detail.ambiguous_mapping ? <span className="badge badge-warning">Symbol is ambiguous</span> : null}
            </>}
            actions={<>
              {detail.asset_class === "EQUITY" ? (
                <Link href={`/instruments/${encodeURIComponent(detail.instrument_id)}/fundamentals`} data-testid="open-fundamentals"
                  className={buttonClass({ variant: "primary" })}>Company fundamentals</Link>
              ) : null}
              <Link href={hrefWith("/news", { instrument: detail.instrument_id })} className={buttonClass()}>News</Link>
              <Link href={hrefWith("/investments", { instrument: detail.instrument_id })} className={buttonClass()}>Theses</Link>
            </>}>
            <RecordSection title="How it trades">
              <Facts items={[
                { label: "Type", value: assetLabel(detail.asset_class) },
                { label: "Exchange", value: detail.mic ? `${detail.exchange_name} (${detail.mic})` : detail.exchange_name },
                { label: "Priced in", value: detail.quote_currency },
                { label: "Settled in", value: detail.settlement_currency },
                { label: "Smallest price step", value: <span title={detail.tick_size}>{trimDecimal(detail.tick_size)}</span> },
                { label: "Smallest quantity", value: <span title={detail.lot_size}>{trimDecimal(detail.lot_size)}</span> },
                { label: "Trading time zone", value: detail.trading_timezone.replaceAll("_", " ") },
                { label: "ISIN", value: detail.isin },
                { label: "CUSIP", value: detail.cusip },
              ]} />
            </RecordSection>

            {detail.asset_class !== "EQUITY" ? (
              <p className="ui m-0 text-sm text-fg-muted" data-testid="company-research">Company fundamentals exist for equities only, so there are none for this instrument.</p>
            ) : null}

            <RecordSection title="Symbols and codes" description="A lookup for a past date uses the symbol that was valid on that date.">
              {detail.symbol_mappings.length + detail.identifier_mappings.length > 0 ? (
                <DataTable caption="Symbols and codes" captionHidden className="mb-0">
                  <thead><tr><th scope="col">Source</th><th scope="col">Symbol or code</th><th scope="col">From</th><th scope="col">Until</th></tr></thead>
                  <tbody>
                    {[
                      ...detail.symbol_mappings.map((row) => ({ id: row.mapping_id, source: row.venue, value: row.symbol, from: row.valid_from, until: row.valid_until })),
                      ...detail.identifier_mappings.map((row) => ({ id: row.mapping_id, source: row.namespace, value: row.value, from: row.valid_from, until: row.valid_until })),
                    ].map((row) => (
                      <tr key={row.id}>
                        <td>{row.source}</td><td className="font-medium">{row.value}</td>
                        <td><When value={row.from} dateOnly /></td>
                        <td>{row.until ? <When value={row.until} dateOnly /> : "Still valid"}</td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
              ) : <Missing>No other symbol or code is recorded.</Missing>}
            </RecordSection>

            <RecordSection title="Listing history">
              {detail.lifecycle_events.length > 0 ? (
                <ul className="ui m-0 flex list-none flex-col gap-1.5 p-0">
                  {detail.lifecycle_events.map((event) => (
                    <li key={event.event_id} className="ui flex flex-wrap items-center gap-x-4 gap-y-0.5">
                      <When value={event.effective_at} dateOnly />
                      <StatusPill status={event.status} />
                      <span className="text-fg-muted" title={event.reason}>{codeWords(event.reason)}</span>
                    </li>
                  ))}
                </ul>
              ) : <Missing>No listing event is recorded.</Missing>}
            </RecordSection>

            <RecordSection title="Data on file">
              {detail.dataset_versions.length > 0 ? (
                <ul className="ui m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0">
                  {detail.dataset_versions.map((version) => <li key={version} className="ui"><code>{version}</code></li>)}
                </ul>
              ) : <Missing>No sealed dataset holds this instrument yet.</Missing>}
              <ProvenancePanel source="PostgresOperatorDashboardQueries: professional_instruments" recordId={detail.instrument_id}
                version="instruments-v1" asOf={ctx.evidenceTime}
                limitations={[
                  `Registered ${detail.registered_at}. Representation: ${detail.representation_kind}. Session: ${detail.market_session_type}.`,
                  "A symbol that could mean more than one instrument is refused, not guessed.",
                ]} />
            </RecordSection>
          </RecordView>
        ) : (
          <StateNotice title={selectedId ? "This instrument could not be shown" : "Nothing selected"}>
            {selectedId && detailResult ? unreadText(detailResult) : "Choose an instrument from the list."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
