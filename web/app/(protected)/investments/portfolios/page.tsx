import type { Metadata } from "next";
import Link from "next/link";
import { getInvestmentPortfolio, getInvestmentPortfolioDiscovery, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, OriginBadge, RecordSection, RecordView, When, hrefWith } from "../../../components/browse";
import { DataTable } from "../../../components/data-table";
import { FilterBar } from "../../../components/filter-bar";
import { Pagination } from "../../../components/pagination";
import { ProvenancePanel } from "../../../components/provenance-panel";
import { SearchField } from "../../../components/search-field";
import { StatusPill } from "../../../components/ui/badge";
import { Change } from "../../../components/ui/change";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { codeWords } from "../../../lib/status-language";
import { formatPrice, formatShare } from "../../../lib/format-decimal";

export const metadata: Metadata = { title: "Portfolio reviews" };
export const dynamic = "force-dynamic";

export default async function PortfolioReviewsPage({ searchParams }: {
  searchParams?: Promise<{ portfolio_status?: string; account_id?: string; portfolio?: string; portfolio_offset?: string }>;
}) {
  const params = await searchParams;
  const pick = (value: string | undefined) => (value && value.trim() !== "ALL" ? value.trim() || undefined : undefined);
  const filters = { portfolio_status: pick(params?.portfolio_status), account_id: pick(params?.account_id) };
  const offset = Number(params?.portfolio_offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getInvestmentPortfolioDiscovery(ctx, { status: filters.portfolio_status, account_id: filters.account_id, limit: 20, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.portfolio || items[0]?.portfolio_id;
  const row = items.find((item) => item.portfolio_id === selectedId);
  const result = selectedId ? await getInvestmentPortfolio(ctx, { portfolioId: selectedId }) : undefined;
  const detail = result?.state === "AVAILABLE" ? result.value : undefined;
  const latest = detail?.performance.at(-1);
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Portfolio reviews" asOf={ctx.evidenceTime}
        subtitle={<>Long-term portfolios checked against their own written limits. A suggested change is a note for review and is never carried out here. Your own holdings are in <Link href="/portfolios" className="text-accent-fg">Portfolios</Link>.</>} />

      <FilterBar resetHref="/investments/portfolios" ariaLabel="Portfolio review filters" groups={[
        { id: "filter-portfolio-status", name: "portfolio_status", label: "State", defaultValue: filters.portfolio_status ?? "ALL",
          options: [{ label: "All", value: "ALL" }, { label: "Needs review", value: "REVIEW_REQUIRED" }, { label: "Blocked", value: "BLOCKED" }] },
      ]}>
        <SearchField id="filter-portfolio-account" name="account_id" defaultValue={filters.account_id ?? ""} placeholder="Exact portfolio ID" label="Portfolio" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Portfolios" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.portfolio_id,
            href: hrefWith("/investments/portfolios", { ...filters, portfolio_offset: offset > 0 ? String(offset) : undefined, portfolio: item.portfolio_id }),
            title: item.portfolio_id,
            label: `Show portfolio ${item.portfolio_id}`,
            note: <>{item.holdings_count} {item.holdings_count === 1 ? "holding" : "holdings"}, <When value={item.as_of} dateOnly /></>,
            aside: <span className="flex flex-col items-end gap-1"><StatusPill status={item.review_status} className="text-xs" /><OriginBadge classification={item.evidence_classification} /></span>,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No portfolio matches these filters." : "No portfolio has been submitted for review.") : unreadText(discovery)}
          footer={page && items.length > 0 && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more}
                basePath="/investments/portfolios" searchParams={filters} offsetParam="portfolio_offset" limitParam="portfolio_limit" />
            </div>
          ) : null} />
      }>
        {row ? (
          <RecordView label="Portfolio review details" title={row.portfolio_id}
            badges={<>
              <StatusPill status={row.review_status} />
              <OriginBadge classification={row.evidence_classification} />
              <span className="text-sm text-fg-muted">As of <When value={row.as_of} dateOnly /></span>
            </>}>
            {!detail ? <StateNotice title="The details of this portfolio could not be read">{result ? unreadText(result) : null}</StateNotice> : (
              <>
                {detail.assessment.approved ? (
                  <StateNotice title="Within its written limits">This is a check of the limits below, not an approval to trade.</StateNotice>
                ) : (
                  <StateNotice tone="warning" title="Outside its written limits">
                    {detail.assessment.reasons.length > 0
                      ? detail.assessment.reasons.map((reason) => <span key={reason} title={reason} className="block">{codeWords(reason)}</span>)
                      : "No reason is recorded. It needs a review."}
                  </StateNotice>
                )}

                <RecordSection title="Value and limits">
                  <Facts items={[
                    { label: "Total value", value: <span title={detail.assessment.total_value}>{formatPrice(detail.assessment.total_value) ?? detail.assessment.total_value} {detail.policy.base_currency}</span> },
                    { label: "Largest total allowed", value: <span title={detail.policy.maximum_investment_value}>{formatPrice(detail.policy.maximum_investment_value) ?? detail.policy.maximum_investment_value} {detail.policy.base_currency}</span> },
                    { label: "Largest single holding allowed", value: <span title={detail.policy.maximum_single_weight}>{formatShare(detail.policy.maximum_single_weight)}</span> },
                    { label: "Return so far", value: latest ? <Change fraction={latest.cumulative_return} /> : null },
                    { label: "Return recorded on", value: latest ? <When value={latest.observed_at} dateOnly /> : null },
                  ]} />
                </RecordSection>

                <RecordSection title="Holdings" description="Only recorded values are shown. Quantity and cost are not recorded for these portfolios.">
                  {detail.holdings.length > 0 ? (
                    <DataTable caption="Holdings" captionHidden className="mb-0">
                      <thead><tr><th scope="col">Instrument</th><th scope="col" className="text-right">Value ({detail.policy.base_currency})</th><th scope="col">Valued on</th><th scope="col">Source</th></tr></thead>
                      <tbody>
                        {detail.holdings.map((holding, index) => (
                          <tr key={`${holding.instrument_id}-${index}`}>
                            <td className="font-medium">{holding.instrument_id}</td>
                            <td className="num text-right" title={holding.market_value}>{formatPrice(holding.market_value) ?? holding.market_value}</td>
                            <td><When value={holding.observed_at} dateOnly /></td>
                            <td><code>{holding.source_reference}</code></td>
                          </tr>
                        ))}
                      </tbody>
                    </DataTable>
                  ) : <Missing>No holding is recorded.</Missing>}
                </RecordSection>

                <RecordSection title="Suggested changes" description="Notes for review. No action is attached.">
                  {detail.rebalance_decisions.length > 0 ? (
                    <ul className="ui m-0 flex list-none flex-col gap-2 p-0">
                      {detail.rebalance_decisions.map((decision) => (
                        <li key={decision.decision_id} className="ui">{decision.rationale} <span className="text-fg-muted">Reviewed by {decision.approved_by}.</span></li>
                      ))}
                    </ul>
                  ) : <Missing>No change is suggested.</Missing>}
                </RecordSection>
              </>
            )}
            <ProvenancePanel source="Investment Portfolio Authority" recordId={row.portfolio_id} asOf={row.as_of}
              limitations={[`Evidence class: ${row.evidence_classification}. A record without a synthetic marker is not proof of real data.`, "For review only; nothing can be carried out from here."]} />
          </RecordView>
        ) : (
          <StateNotice title={items.length > 0 ? "That portfolio is not on this page of results" : "Nothing to show"}>
            {items.length > 0 ? "Choose a portfolio from the list." : "Portfolios appear here once they are checked against written limits."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
