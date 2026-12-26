import Link from "next/link";
import { getExperimentDetail, getExperimentDiscovery, getStrategyDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, OriginBadge, RecordSection, RecordView, When, chosen, hrefWith } from "../../components/browse";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StateNotice } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { Term } from "../../components/ui/tip";
import { buttonClass } from "../../components/ui/button";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { formatMultiple, formatPercent, formatRatio, formatShare } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Backtests");
export const dynamic = "force-dynamic";

function parameterText(value: unknown): string {
  return typeof value === "string" || typeof value === "number" || typeof value === "boolean" ? String(value) : JSON.stringify(value);
}

export default async function BacktestsPage({ searchParams }: {
  searchParams?: Promise<{ strategy_id?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const strategyId = chosen(params?.strategy_id);
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const [discovery, strategies] = await Promise.all([
    getExperimentDiscovery(ctx, { strategy_id: strategyId, limit: 20, offset }),
    getStrategyDiscovery(ctx, { limit: 100 }),
  ]);
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  // Several versions can share one strategy; the filter works on the strategy, so each appears once.
  const options = new Map((strategies.state === "AVAILABLE" ? strategies.value.items : []).map((item) => [item.strategy_id, `${codeWords(item.family)}, ${item.version}`]));
  const selectedId = params?.selected || items[0]?.experiment_id;
  const item = items.find((entry) => entry.experiment_id === selectedId);
  const detailResult = selectedId ? await getExperimentDetail(ctx, { experimentId: selectedId }) : undefined;
  const detail = detailResult?.state === "AVAILABLE" ? detailResult.value : undefined;
  const report: Partial<Record<string, unknown>> = detail?.report ?? {};
  const recorded = (key: string) => (typeof report[key] === "string" ? report[key] : null);
  const parameters = Object.entries(detail?.parameters ?? {});
  const title = detail?.strategy_version ?? item?.strategy_version;
  const createdAt = detail?.created_at ?? item?.created_at;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Backtests" asOf={ctx.evidenceTime}
        subtitle={<>How a strategy would have done on past data. A good <Term id="backtest">backtest</Term> is a reason to keep testing. It is not a promise.</>} />

      <FilterBar resetHref="/backtests" ariaLabel="Backtest filters" groups={[
        { id: "filter-strategy-id", name: "strategy_id", label: "Strategy", defaultValue: strategyId ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...[...options].map(([value, label]) => ({ value, label })),
            ...(strategyId && !options.has(strategyId) ? [{ value: strategyId, label: "The chosen strategy" }] : [])] },
      ]} />

      <BrowseLayout list={
        <BrowseList title="Recorded tests" selectedId={selectedId}
          items={items.map((entry) => ({
            id: entry.experiment_id,
            href: hrefWith("/backtests", { strategy_id: strategyId, offset: offset > 0 ? String(offset) : undefined, selected: entry.experiment_id }),
            title: entry.strategy_version,
            note: <>{entry.dataset_version}, <When value={entry.created_at} dateOnly /></>,
            aside: <OriginBadge classification={entry.evidence_classification} />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (strategyId ? "No backtest is recorded for this strategy." : "No backtest is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/backtests" searchParams={{ strategy_id: strategyId ?? "" }} />
            </div>
          ) : null} />
      }>
        {selectedId && title ? (
          <RecordView label="Backtest details" title={title}
            note={<>Tested on {detail?.dataset_version ?? item?.dataset_version}, recorded <When value={createdAt} /></>}
            badges={<>
              {item ? <StatusPill status={item.status} /> : null}
              <OriginBadge classification={detail?.evidence_classification ?? item?.evidence_classification} />
            </>}
            actions={<Link href={`/backtests/${selectedId}/trades`} className={buttonClass({ size: "sm" })} data-testid="open-trade-explorer">Trades, equity and drawdown</Link>}>
            {detail ? (
              <>
                <RecordSection title="Result" description="Only what the test itself recorded. Nothing is recalculated on this page.">
                  <Facts items={[
                    { label: "Total return", value: formatPercent(recorded("total_return")) },
                    { label: "Return per year", value: formatPercent(recorded("annualized_return")) },
                    { label: "Largest fall from a peak", value: formatShare(recorded("max_drawdown")) },
                    { label: "Return for the risk taken (Sharpe)", value: formatRatio(recorded("sharpe")) },
                    { label: "Periods with a gain", value: formatShare(recorded("hit_rate")) },
                    { label: "Turnover", value: formatRatio(recorded("turnover")) },
                  ]} />
                  <p className="ui m-0 mt-2 text-xs text-fg-muted">Return per year and Sharpe count {recorded("periods_per_year") ?? "252"} periods as one year.</p>
                </RecordSection>

                <RecordSection title="Can it be trusted?">
                  <Facts items={[
                    { label: "Test on unseen periods", value: recorded("walk_forward_status") ? codeWords(recorded("walk_forward_status") as string) : null },
                    { label: "Second calculation agrees", value: recorded("independent_bar_engine_reconciled") === "1"
                      ? <StatusPill status="AVAILABLE" label="Yes" />
                      : recorded("independent_bar_engine_reconciled") === null ? null : <StatusPill status="BLOCKED" label="No" /> },
                    { label: "Cost model", value: detail.cost_model_version },
                    { label: "Stress test: costs multiplied by", value: formatMultiple(recorded("pessimistic_cost_multiplier")) },
                  ]} />
                </RecordSection>

                <RecordSection title="Settings used">
                  {parameters.length > 0
                    ? <Facts items={parameters.map(([key, value]) => ({ label: codeWords(key), value: parameterText(value) }))} />
                    : <p className="ui m-0 text-fg-muted">No setting is recorded.</p>}
                </RecordSection>
              </>
            ) : (
              <StateNotice title="The result could not be read" tone="warning">{detailResult ? unreadText(detailResult) : null}</StateNotice>
            )}

            <ProvenancePanel source="Research experiments (PostgreSQL)" recordId={selectedId}
              version={detail?.cost_model_version ?? item?.cost_model_version} datasetVersion={detail?.dataset_version ?? item?.dataset_version}
              asOf={createdAt} limitations={["A value the test did not record is shown as missing, never as zero.", "Research only. A backtest gives no authority to trade."]} />
          </RecordView>
        ) : (
          <StateNotice title={detailResult ? "This backtest could not be read" : "Nothing to show"}>
            {detailResult ? unreadText(detailResult) : strategyId ? "Change or reset the filter." : "Backtests appear here once a research run records one."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}
