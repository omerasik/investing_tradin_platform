import type { Metadata } from "next";
import Link from "next/link";
import { getInvestmentThesis, getInvestmentThesisDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, OriginBadge, PointList, RecordSection, RecordView, When, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StatusPill } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { StateNotice } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { formatCompactAmount, formatPercent, formatPrice, formatRatio, formatShare } from "../../lib/format-decimal";

export const metadata: Metadata = { title: "Theses" };
export const dynamic = "force-dynamic";

const REVIEW_STATES = [{ value: "REVIEW_REQUIRED", label: "Needs review" }, { value: "BLOCKED", label: "Blocked" }];

export default async function InvestmentsPage({ searchParams }: {
  searchParams?: Promise<{ instrument?: string; status?: string; review_state?: string; synthetic_demo?: string; thesis?: string; thesis_offset?: string }>;
}) {
  const params = await searchParams;
  const pick = (value: string | undefined) => (value && value.trim() !== "ALL" ? value.trim() || undefined : undefined);
  const synthetic = pick(params?.synthetic_demo);
  const filters = { instrument: pick(params?.instrument), status: pick(params?.status), review_state: pick(params?.review_state), synthetic_demo: synthetic };
  const offset = Number(params?.thesis_offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getInvestmentThesisDiscovery(ctx, {
    ...filters, synthetic_demo: synthetic === "true" ? true : synthetic === "false" ? false : undefined, limit: 20, offset,
  });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.thesis || items[0]?.thesis_id;
  const row = items.find((item) => item.thesis_id === selectedId);
  const result = selectedId ? await getInvestmentThesis(ctx, { thesisId: selectedId }) : undefined;
  const thesis = result?.state === "AVAILABLE" ? result.value : undefined;
  const research = thesis?.company_research.at(-1);
  const figures = thesis?.analytics.at(-1);
  const valuation = thesis?.valuations.at(-1);
  const review = thesis?.reviews.at(-1);
  const nextReview = thesis?.review_schedule?.next_review_at ?? review?.next_review_at;
  // Compares two recorded instants; no review rule is assumed.
  const reviewPassed = Boolean(nextReview && ctx.evidenceTime && Date.parse(nextReview) < Date.parse(ctx.evidenceTime));
  const filtered = Object.values(filters).some(Boolean);
  const name = row ? row.canonical_symbol ?? row.instrument_id : undefined;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Theses" asOf={ctx.evidenceTime}
        subtitle="Written cases for owning something: why, what could happen and what would prove it wrong. For review only. Nothing here is a recommendation to buy or sell." />

      <FilterBar resetHref="/investments" ariaLabel="Thesis filters" groups={[
        { id: "filter-thesis-review-state", name: "review_state", label: "Last review", defaultValue: filters.review_state ?? "ALL", options: [{ label: "All", value: "ALL" }, ...REVIEW_STATES] },
        { id: "filter-thesis-synthetic-demo", name: "synthetic_demo", label: "Evidence", defaultValue: synthetic ?? "ALL",
          options: [{ label: "All", value: "ALL" }, { label: "Generated examples", value: "true" }, { label: "Without examples", value: "false" }] },
      ]}>
        <SearchField id="filter-thesis-instrument" name="instrument" defaultValue={filters.instrument ?? ""} placeholder="Exact symbol or ID" label="Instrument" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Theses" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.thesis_id,
            href: hrefWith("/investments", { ...filters, thesis_offset: offset > 0 ? String(offset) : undefined, thesis: item.thesis_id }),
            title: item.canonical_symbol ?? item.instrument_id,
            label: `Show the thesis on ${item.canonical_symbol ?? item.instrument_id}, version ${item.thesis_version}`,
            note: <>Version {item.thesis_version.replace(/^v/i, "")}, <When value={item.as_of} dateOnly /></>,
            aside: <span className="flex flex-col items-end gap-1"><StatusPill status={item.status} className="text-xs" /><OriginBadge classification={item.evidence_classification} syntheticFlag={item.synthetic_demo} /></span>,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No thesis matches these filters." : "No thesis has been written yet.") : unreadText(discovery)}
          footer={page && items.length > 0 && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more}
                basePath="/investments" searchParams={filters} offsetParam="thesis_offset" limitParam="thesis_limit" />
            </div>
          ) : null} />
      }>
        {row ? (
          <RecordView label="Thesis details" title={name}
            badges={<>
              <StatusPill status={row.status} />
              <OriginBadge classification={row.evidence_classification} syntheticFlag={row.synthetic_demo} />
              <span className="text-sm text-fg-muted">Written <When value={thesis?.thesis.created_at ?? row.as_of} dateOnly /></span>
              {thesis ? <span className="text-sm text-fg-muted">Horizon {thesis.thesis.horizon_days} days</span> : null}
            </>}
            actions={<>
              <Link href={hrefWith("/instruments", { selected: row.instrument_id })} className={buttonClass()}>Instrument</Link>
              <Link href={hrefWith("/news", { instrument: row.instrument_id })} className={buttonClass()}>News</Link>
            </>}>
            {!thesis ? <StateNotice title="The text of this thesis could not be read">{result ? unreadText(result) : null}</StateNotice> : (
              <>
                <p className="ui m-0 max-w-[72ch] text-base text-fg">{thesis.thesis.statement}</p>

                <RecordSection title="What could happen" description="Three written scenarios. None is a forecast, and no likelihood is attached.">
                  {research ? (
                    <div className="grid gap-x-8 gap-y-4 md:grid-cols-3">
                      {([["Bear case", research.bear_case], ["Base case", research.base_case], ["Bull case", research.bull_case]] as const).map(([label, text]) => (
                        <div key={label}><h4 className="ui m-0 text-sm font-semibold text-fg">{label}</h4><p className="ui m-0 mt-1 text-fg-muted">{text}</p></div>
                      ))}
                    </div>
                  ) : <Missing>No scenario is recorded for this thesis.</Missing>}
                </RecordSection>

                <div className="rounded-md bg-warning-soft px-4 py-3.5">
                  <RecordSection title="What would prove it wrong">
                    <PointList items={research?.invalidation_conditions ?? []} empty="No condition is recorded. Without one, this thesis cannot be proved wrong." />
                  </RecordSection>
                </div>

                <div className="grid gap-x-8 gap-y-6 md:grid-cols-2">
                  <RecordSection title="What could move it"><PointList items={research?.catalysts.length ? research.catalysts : thesis.thesis.catalysts} empty="No catalyst is recorded." /></RecordSection>
                  <RecordSection title="Risks"><PointList items={thesis.thesis.risks} empty="No risk is recorded." /></RecordSection>
                </div>

                <RecordSection title="Estimated value" description="What the recorded model says one share is worth. It is not compared with a market price here.">
                  {valuation ? (
                    <Facts items={[
                      { label: "Value per share", value: <span title={valuation.intrinsic_value_per_share}>{formatPrice(valuation.intrinsic_value_per_share) ?? valuation.intrinsic_value_per_share} {valuation.currency}</span> },
                      { label: "Model", value: <code>{valuation.model_version}</code> },
                      { label: "Calculated for", value: <When value={valuation.as_of} dateOnly /> },
                    ]} />
                  ) : <Missing>No valuation is recorded.</Missing>}
                </RecordSection>

                <RecordSection title="Company figures" description={figures ? <>Calculated from recorded facts as of <When value={figures.as_of} dateOnly />.</> : undefined}>
                  {figures ? (
                    <Facts items={[
                      { label: "Revenue growth", value: <span title={figures.revenue_growth}>{formatPercent(figures.revenue_growth)}</span> },
                      { label: "Net margin", value: <span title={figures.net_margin}>{formatShare(figures.net_margin)}</span> },
                      { label: "Free cash flow margin", value: <span title={figures.free_cash_flow_margin}>{formatShare(figures.free_cash_flow_margin)}</span> },
                      { label: "Debt to equity", value: <span title={figures.debt_to_equity}>{formatRatio(figures.debt_to_equity)}</span> },
                      { label: "Net debt", value: <span title={figures.net_debt}>{formatCompactAmount(figures.net_debt)} {figures.unit}</span> },
                    ]} />
                  ) : <Missing>No figures are recorded for this thesis.</Missing>}
                </RecordSection>

                <RecordSection title="Reviews">
                  {nextReview ? (
                    <p className="ui m-0 mb-2.5" data-review-passed={reviewPassed}>
                      Next review: <When value={nextReview} dateOnly />
                      {reviewPassed ? <span className="badge badge-warning ml-2">Date has passed</span> : null}
                    </p>
                  ) : null}
                  {thesis.reviews.length > 0 ? (
                    <DataTable caption="Reviews" captionHidden className="mb-0">
                      <thead><tr><th scope="col">Reviewed</th><th scope="col">Outcome</th><th scope="col">Why</th></tr></thead>
                      <tbody>
                        {thesis.reviews.map((entry) => (
                          <tr key={entry.review_id}>
                            <td><When value={entry.reviewed_at} dateOnly /></td>
                            <td title={entry.outcome}>{codeWords(entry.outcome)}</td>
                            <td className="!whitespace-normal">{entry.rationale}</td>
                          </tr>
                        ))}
                      </tbody>
                    </DataTable>
                  ) : <Missing>Not reviewed yet.</Missing>}
                </RecordSection>

                {research ? (
                  <RecordSection title="Position size and alternatives">
                    <p className="ui m-0 max-w-[80ch]">{research.position_sizing_rationale}</p>
                    {research.replacement_candidates.length > 0 ? <p className="ui m-0 mt-1.5 text-fg-muted">Could be replaced by: {research.replacement_candidates.join(", ")}</p> : null}
                  </RecordSection>
                ) : null}
              </>
            )}
            <ProvenancePanel source="Investment Research Authority" recordId={row.thesis_id} version={row.thesis_version} asOf={row.as_of}
              limitations={[
                `Evidence class: ${row.evidence_classification}.`,
                ...(research && research.evidence_ids.length > 0 ? [`Evidence: ${research.evidence_ids.join(", ")}.`] : []),
                ...(thesis && thesis.company_research.length > 1 ? [`${thesis.company_research.length - 1} earlier research revision(s) are on record; the latest is shown.`] : []),
                "This platform gives no investment advice.",
              ]} />
          </RecordView>
        ) : (
          <StateNotice title={items.length > 0 ? "That thesis is not on this page of results" : "Nothing to show"}>
            {items.length > 0 ? "Choose a thesis from the list." : <>A good thesis says why you would own something and what would change your mind. <Term id="thesis">What a thesis is</Term></>}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
