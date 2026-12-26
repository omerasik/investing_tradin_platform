import Link from "next/link";
import { getPaperOrderDetail, getPaperOrderDiscovery, getPaperReconciliationDetail, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, PointList, RecordSection, RecordView, When, chosen, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StateNotice } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { Term } from "../../components/ui/tip";
import { buttonClass } from "../../components/ui/button";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { formatPrice, subtractDecimal, trimDecimal } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Paper trading");
export const dynamic = "force-dynamic";

/** Every state the order lifecycle stores. */
const STATUSES = ["PROPOSED", "RISK_PENDING", "RISK_REJECTED", "APPROVED", "SUBMISSION_PENDING", "SUBMITTED", "ACKNOWLEDGED",
  "PARTIALLY_FILLED", "FILLED", "CANCEL_PENDING", "CANCELLED", "REJECTED", "EXPIRED", "UNKNOWN"];

const FILL_LABEL: Record<string, string> = { UNFILLED: "Nothing filled", PARTIAL_OR_FINAL_FILL: "Partly or fully filled" };
const CHECK_LABEL: Record<string, string> = { HEALTHY: "Account agrees", RECONCILIATION_REQUIRED: "Account must be checked", UNAVAILABLE: "Never checked" };

export default async function PaperPage({ searchParams }: {
  searchParams?: Promise<{
    account?: string; instrument?: string; side?: string; status?: string; fill_state?: string; reconciliation_state?: string;
    selected?: string; offset?: string;
  }>;
}) {
  const params = await searchParams;
  const filters = {
    account: chosen(params?.account), instrument: chosen(params?.instrument), side: chosen(params?.side),
    status: chosen(params?.status), fill_state: chosen(params?.fill_state), reconciliation_state: chosen(params?.reconciliation_state),
  };
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getPaperOrderDiscovery(ctx, {
    account_id: filters.account, instrument: filters.instrument, side: filters.side, lifecycle_status: filters.status,
    fill_state: filters.fill_state, reconciliation_state: filters.reconciliation_state, limit: 20, offset,
  });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.intent_id;
  const row = items.find((item) => item.intent_id === selectedId);
  const detailResult = selectedId ? await getPaperOrderDetail(ctx, selectedId) : undefined;
  const order = detailResult?.state === "AVAILABLE" ? detailResult.value : undefined;
  const accountId = order?.account_id ?? row?.account_id;
  const checkResult = accountId ? await getPaperReconciliationDetail(ctx, accountId) : undefined;
  const check = checkResult?.state === "AVAILABLE" ? checkResult.value : undefined;
  const filtered = Object.values(filters).some(Boolean);
  const remaining = order ? subtractDecimal(order.quantity, order.filled_quantity) : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Paper trading" asOf={ctx.evidenceTime}
        subtitle={<><Term id="paper-trading">Paper trading</Term> practises with pretend money. No broker is connected, and nothing here can place, change or cancel a real order.</>} />

      <FilterBar resetHref="/paper" ariaLabel="Paper order filters" groups={[
        { id: "filter-paper-side", name: "side", label: "Side", defaultValue: filters.side ?? "ALL",
          options: [{ label: "All", value: "ALL" }, { label: "Buy", value: "BUY" }, { label: "Sell", value: "SELL" }] },
        { id: "filter-paper-status", name: "status", label: "Status", defaultValue: filters.status ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...STATUSES.map((value) => ({ value, label: codeWords(value) }))] },
        { id: "filter-paper-fill-state", name: "fill_state", label: "Filled", defaultValue: filters.fill_state ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...Object.entries(FILL_LABEL).map(([value, label]) => ({ value, label }))] },
        { id: "filter-paper-reconciliation", name: "reconciliation_state", label: "Account check", defaultValue: filters.reconciliation_state ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...Object.entries(CHECK_LABEL).map(([value, label]) => ({ value, label }))] },
      ]}>
        <SearchField id="paper-account-search" name="account" defaultValue={filters.account ?? ""} placeholder="Exact account ID" label="Account" />
        <SearchField id="paper-instrument-search" name="instrument" defaultValue={filters.instrument ?? ""} placeholder="Symbol or instrument ID" label="Instrument" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Paper orders" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.intent_id,
            href: hrefWith("/paper", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.intent_id }),
            title: `${codeWords(item.side)} ${trimDecimal(item.quantity)} ${item.canonical_symbol ?? item.instrument_id}`,
            note: <>{item.account_id}, <When value={item.created_at} dateOnly /></>,
            aside: <StatusPill status={item.lifecycle_status} label={codeWords(item.lifecycle_status)} className="text-xs" />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No paper order matches these filters." : "No paper order is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/paper"
                searchParams={Object.fromEntries(Object.entries(filters).map(([key, value]) => [key, value ?? ""]))} />
            </div>
          ) : null} />
      }>
        {order ? (
          <RecordView label="Paper order details" title={`${codeWords(order.side)} ${trimDecimal(order.quantity)} ${row?.canonical_symbol ?? order.instrument_id}`}
            note={<>Account {order.account_id}, created <When value={order.created_at} /></>}
            badges={<><StatusPill status={order.status} label={codeWords(order.status)} /><span className="badge">Paper only</span></>}
            actions={<Link href={hrefWith("/risk", { account_id: order.account_id })} className={buttonClass({ size: "sm" })}>Risk decisions for this account</Link>}>
            <RecordSection title="How much was filled">
              <Facts items={[
                { label: "Ordered", value: trimDecimal(order.quantity) },
                { label: "Filled", value: trimDecimal(order.filled_quantity) },
                { label: "Still open", value: remaining },
                { label: "Average price", value: formatPrice(order.average_fill_price) },
              ]} />
              {order.fills.length > 0 ? (
                <DataTable caption="Paper fills" captionHidden className="mb-0 mt-3">
                  <thead><tr><th scope="col">When (UTC)</th><th scope="col" className="text-right">Quantity</th><th scope="col" className="text-right">Price</th></tr></thead>
                  <tbody>
                    {order.fills.map((fill) => (
                      <tr key={fill.fill_id} title={`Fill ${fill.fill_id}, simulator reference ${fill.external_fill_id}`}>
                        <td><When value={fill.occurred_at} /></td>
                        <td className="num text-right">{trimDecimal(fill.quantity)}</td>
                        <td className="num text-right" title={fill.price}>{formatPrice(fill.price) ?? fill.price}</td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
              ) : <p className="ui m-0 mt-2 text-fg-muted">No fill is recorded.</p>}
            </RecordSection>

            <RecordSection title="History">
              {order.events.length > 0 ? (
                <ol aria-label="Order history" className="ui m-0 flex list-none flex-col gap-2 p-0">
                  {order.events.map((event) => (
                    <li key={event.event_id} title={`Event ${event.event_id}`} className="ui border-l-2 border-line pl-3">
                      <span className="font-medium">{codeWords(event.event_type)}</span>
                      <span className="block text-xs text-fg-muted"><When value={event.occurred_at} /></span>
                    </li>
                  ))}
                </ol>
              ) : <Missing>No event is recorded.</Missing>}
            </RecordSection>

            <RecordSection title="Does the paper account agree?" description="Compares the paper account with its own records. No broker is involved.">
              {check ? (
                <>
                  <Facts items={[
                    { label: "Result", value: <StatusPill status={check.complete ? "HEALTHY" : "RECONCILIATION_REQUIRED"} label={check.complete ? "Agrees" : "Does not agree"} /> },
                    { label: "Checked", value: <When value={check.occurred_at} /> },
                    { label: "Buying power", value: formatPrice(check.reconciled_account?.buying_power ?? null) },
                    { label: "Checked against", value: codeWords(check.source) },
                  ]} />
                  <div className="mt-2.5"><PointList items={check.discrepancies} empty="No difference is recorded." /></div>
                </>
              ) : <Missing>{checkResult ? unreadText(checkResult) : "No check is recorded for this account."}</Missing>}
            </RecordSection>

            <ProvenancePanel source="Paper order records (PostgreSQL)" recordId={order.intent_id} version="paper-oms-v1" asOf={order.created_at}
              limitations={["Paper only. This page cannot submit, change, cancel or route a real order."]} />
          </RecordView>
        ) : (
          <StateNotice title={detailResult ? "This order could not be read" : "Nothing to show"}>
            {detailResult ? unreadText(detailResult) : filtered ? "Change or reset the filters." : "Paper orders appear here once a paper account records one."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
