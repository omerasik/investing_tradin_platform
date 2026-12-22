import React from "react";
import Link from "next/link";
import {
  authorityUrl,
  getChartSeriesCatalog,
  getStrategyLabBreakEvenDistribution,
  getStrategyLabHeatmap,
  getStrategyLabStudies,
  getStrategyLabStudy,
  getStrategyLabTrial,
  getStrategyLabTrials,
  getWorkspaceContext,
  stateText,
  type ChartSeriesRef,
  type StrategyLabDatasetRef,
  type StrategyLabStudySummary,
  type StrategyLabTrialQuery,
} from "../../lib/data-access";
import { readEvidence } from "../../operator-contracts";
import { robustnessPath, type StrategyLabParameterRobustness } from "../../lib/strategy-lab-robustness";
import { codeWords } from "../../lib/status-language";
import { BrowseLayout, BrowseList, RecordTabs, RecordView } from "../../components/browse";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { buttonClass } from "../../components/ui/button";
import { StateNotice } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { isSyntheticTerminalFixture } from "../../dashboard-config";
import { researchChart, researchChartHref, terminalContext, terminalQuery, type CompareSelection } from "../terminal/compare-section";
import { terminalSymbol } from "../terminal/symbol-navigation";
import type { StudyOnScreen } from "./evidence-consistency";
import { boundedInt, fixedPairs, labHref, pick, viewOf, VIEWS, type Params, type RawParams, type View } from "./study-address";
import { CostLimitView } from "./study-costs";
import { CandidatesSection, EconomicsSection, LimitsSection, periodText, StudyBadges, TestedSection } from "./study-overview";
import { SettingsView } from "./study-settings";
import { Carry, DESCRIPTIVE_KEYS, PAGE_SIZES, VariantDetail, VariantsSection } from "./study-variants";

export const dynamic = "force-dynamic";

/**
 * The strategy lab: recorded studies, each a strategy tested with many settings. Read-only.
 *
 * Sorting, filtering, paging and every statistic are computed on the server. Numbers are the stored text
 * in readable form, with the exact text in the tooltip and in the variant's details. Search results are
 * before costs and decide nothing; an exact recalculation confirms a choice, never a profit. Verified
 * costs and net profitability are not available and are never shown as zero.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const FAMILY = /^[a-z][a-z0-9_]*$/;
const SYMBOL = /^[A-Z0-9]{1,32}$/;
const SORT = /^(ordinal|[a-z][a-z0-9_]{0,63})$/;
const NAME = /^[a-z][a-z0-9_]{0,63}$/;
const OUTCOMES: readonly string[] = ["ALL", "EVALUATED", "INADMISSIBLE_PARAMETERS", "PENDING"];
const DEFAULT_PAGE_SIZE = 25;
const VIEW_TEXT: Record<View, string> = { overview: "Overview", variants: "Variants", settings: "Settings", costs: "Cost limit" };

function studyWindow(study: StrategyLabStudySummary): StrategyLabDatasetRef | undefined {
  return study.datasets.find((ref) => ref.resolution === "RESEARCH_WINDOW_CATALOGUE");
}

function dayCount(ref: StrategyLabDatasetRef): string {
  if (!ref.first_utc_day || !ref.last_utc_day) return "";
  const days = Math.round((Date.parse(ref.last_utc_day) - Date.parse(ref.first_utc_day)) / 86_400_000) + 1;
  return ` (${days} ${days === 1 ? "day" : "days"})`;
}

/** The study's own bars on the chart. A dataset that matches no single catalogued window is named, never swapped for another. */
function DataLinks({ datasets, charts, selection, synthetic }: {
  datasets: StrategyLabDatasetRef[]; charts: ChartSeriesRef[] | undefined; selection: CompareSelection; synthetic: boolean;
}) {
  return (
    <ul className="ui m-0 flex list-none flex-col gap-1 p-0" aria-label="Study data">
      {datasets.map((ref) => {
        const { series, reason } = researchChart(charts, ref.symbol ?? undefined, undefined, ref);
        const name = ref.symbol ?? "Unknown instrument";
        return (
          <li key={ref.dataset_version_id} className="ui">
            {ref.resolution === "RESEARCH_WINDOW_CATALOGUE" ? `${name}, ${periodText(ref)}, ${ref.bars?.toLocaleString("en-US") ?? "unknown number of"} ${synthetic ? "generated" : "historical"} bars. ` : "The data of this study is not in the catalogue. "}
            {series ? <Link href={researchChartHref(series, selection)}>See these bars on the chart</Link> : <span className="text-fg-muted">{reason}</span>}
          </li>
        );
      })}
    </ul>
  );
}

export default async function StrategyLabPage({ searchParams }: { searchParams?: Promise<RawParams> }) {
  const synthetic = isSyntheticTerminalFixture();
  const raw = (await searchParams) ?? {};
  const context = terminalContext(raw.terminal_context);
  const view = viewOf(raw);
  const family = pick(raw.family, FAMILY);
  const instrument = pick(raw.instrument, SYMBOL);
  const studyOffset = boundedInt(raw.study_offset, 10_000);
  const limitValue = Number(raw.limit);
  const query: StrategyLabTrialQuery = {
    limit: (PAGE_SIZES as readonly number[]).includes(limitValue) ? limitValue : DEFAULT_PAGE_SIZE,
    offset: boundedInt(raw.offset, 100_000),
    sort: pick(raw.sort, SORT) ?? "ordinal",
    direction: raw.dir === "desc" ? "desc" : "asc",
    outcome: OUTCOMES.includes(raw.outcome ?? "") ? raw.outcome as StrategyLabTrialQuery["outcome"] : "ALL",
    frozenOnly: raw.frozen === "1",
  };
  const trialId = pick(raw.trial, UUID);
  const x = pick(raw.hx, NAME);
  const y = pick(raw.hy, NAME);
  const metric = pick(raw.hm, NAME);
  const fixed = fixedPairs(raw.hf, [x, y]);
  const ctx = await getWorkspaceContext();
  const studiesResult = await getStrategyLabStudies(ctx, { strategyFamily: family, instrument, limit: 50, offset: studyOffset });
  const studies = studiesResult.state === "AVAILABLE" ? studiesResult.value : undefined;
  const studyId = pick(raw.study, UUID) ?? studies?.items[0]?.study_id;

  // Only what the open part shows is read. The map needs all three choices; fixed values are the server's to check.
  const [detailResult, chartsResult, trialsResult, trialResult, heatmapResult, robustnessResult, costResult] = studyId ? await Promise.all([
    getStrategyLabStudy(ctx, studyId),
    getChartSeriesCatalog(ctx),
    view === "variants" ? getStrategyLabTrials(ctx, studyId, query)
      : view === "settings" ? getStrategyLabTrials(ctx, studyId, { limit: 10, offset: 0, sort: "ordinal", direction: "asc", outcome: "ALL", frozenOnly: false }) : undefined,
    view === "variants" && trialId ? getStrategyLabTrial(ctx, studyId, trialId) : undefined,
    view === "settings" && x && y && metric ? getStrategyLabHeatmap(ctx, studyId, { x, y, metric, fixed }) : undefined,
    view === "settings" && metric ? readEvidence<StrategyLabParameterRobustness>(
      authorityUrl(ctx.origin, robustnessPath(studyId, metric)), ctx.protectedApi, "The comparison is unavailable.") : undefined,
    view === "costs" ? getStrategyLabBreakEvenDistribution(ctx, studyId) : undefined,
  ]) : [];
  const detail = detailResult?.state === "AVAILABLE" ? detailResult.value : undefined;
  const summary = detail?.summary;
  const charts = chartsResult?.state === "AVAILABLE" ? chartsResult.value.items : undefined;
  const metricKeys = (trialsResult?.state === "AVAILABLE" ? trialsResult.value.metric_keys : []).filter((key) => !DESCRIPTIVE_KEYS.has(key));
  const studyOnScreen: StudyOnScreen = {
    studyId: studyId ?? "", contentHash: summary?.content_hash,
    latestManifestHash: detail ? (detail.manifests.at(-1)?.manifest_hash ?? null) : undefined, resultCount: summary?.result_count,
  };

  // An all-markets comparison must not become a one-market filter merely by viewing a study.
  const symbol = summary?.instrument_source === "RESEARCH_WINDOW_CATALOGUE" ? terminalSymbol(summary.instrument) : undefined;
  const bindings = summary?.datasets.filter((ref) => ref.resolution === "RESEARCH_WINDOW_CATALOGUE") ?? [];
  const chart = bindings.length === 1 ? researchChart(charts, symbol, undefined, bindings[0]).series : undefined;
  const selection: CompareSelection = raw.terminal_context !== undefined ? context
    : { ...context, symbol, series: chart?.manifest_hash, studies: summary ? [summary.study_id] : [] };
  const selected = trialId && summary ? { ...selection, paperStudy: summary.study_id, paperTrial: trialId } : selection;

  // Links keep the page state that is valid; anything malformed is dropped, not echoed.
  const params: Params = {
    terminal_context: terminalQuery(selection).toString() || undefined,
    study: studyId, view: view === "overview" ? undefined : view, family, instrument, study_offset: studyOffset ? String(studyOffset) : undefined,
    sort: query.sort === "ordinal" ? undefined : query.sort, dir: query.direction === "desc" ? "desc" : undefined,
    outcome: query.outcome === "ALL" ? undefined : query.outcome, frozen: query.frozenOnly ? "1" : undefined,
    offset: query.offset ? String(query.offset) : undefined,
    limit: query.limit === DEFAULT_PAGE_SIZE ? undefined : String(query.limit), trial: trialId,
    hx: x, hy: y, hm: metric, hf: fixed.length ? fixed.map(([name, value]) => `${name}:${value}`).join(",") : undefined,
  };
  const listState = { terminal_context: params.terminal_context, family, instrument, study_offset: params.study_offset };
  const catalogued = studies?.facets.instrument_catalogue ?? false;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Strategy lab"
        subtitle="Each study tests one strategy with many settings on past prices. Use it to see which ideas are worth a stricter test. Nothing here runs a search, opens the holdout or trades."
        status={studies ? undefined : studiesResult.state} asOf={ctx.evidenceTime} />
      <FilterBar ariaLabel="Study filters" resetHref={labHref({ terminal_context: params.terminal_context })} groups={[
        { id: "study-family", name: "family", label: "Strategy", defaultValue: family ?? "", options: [{ value: "", label: "All strategies" }, ...(studies?.facets.strategy_families ?? []).map((name) => ({ value: name, label: codeWords(name) }))] },
        ...(catalogued ? [{ id: "study-instrument", name: "instrument", label: "Instrument", defaultValue: instrument ?? "", options: [{ value: "", label: "All instruments" }, ...(studies?.facets.instruments ?? []).map((name) => ({ value: name, label: name }))] }] : []),
      ]}>
        <Carry params={params} keys={[]} />
      </FilterBar>
      {studies && !catalogued ? <p className="ui m-0 mb-4 text-sm text-fg-muted">No data catalogue is configured, so studies cannot be matched to an instrument.</p> : null}
      <BrowseLayout list={
        <BrowseList title="Studies" selectedId={studyId}
          items={(studies?.items ?? []).map((study) => {
            const window = studyWindow(study);
            return {
              id: study.study_id, href: labHref(listState, { study: study.study_id, view: params.view }), title: study.label,
              note: `${codeWords(study.strategy_family)}${window ? `, ${periodText(window)}` : ""}`,
              aside: <>{study.instrument ?? "Unknown instrument"}<br />{study.result_count} of {study.planned_trial_count}</>,
            };
          })}
          empty={!studies ? stateText(studiesResult) : family || instrument ? "No study matches these filters." : "No study is recorded yet."}
          footer={studies && (studies.page.has_more || studies.page.offset > 0) ? (
            <div className="border-t border-line-subtle px-4 py-2">
              <Pagination limit={studies.page.limit} offset={studies.page.offset} returned={studies.page.returned} hasMore={studies.page.has_more}
                basePath="/strategy-lab" searchParams={{ family, instrument, terminal_context: params.terminal_context }} offsetParam="study_offset" limitParam="study_limit" />
            </div>
          ) : null} />
      }>
        {!studyId ? (
          <StateNotice title={studies ? "No study to show" : "The studies could not be read"}>
            {studies ? "When a study is recorded, its settings and results appear here." : stateText(studiesResult)}
          </StateNotice>
        ) : !detail || !summary ? (
          <RecordView label="Study" title="Study not shown">
            <StateNotice title="This study could not be read" tone="warning">{detailResult ? stateText(detailResult) : null}</StateNotice>
          </RecordView>
        ) : (
          <RecordView label="Study" title={summary.label} badges={<StudyBadges reasons={summary.authority.reasons} />}
            note="Results leave out every cost and come from a fast search. They show what to test further, not what earns money."
            actions={<Link href={`/terminal?${terminalQuery(selected)}#compare`} className={buttonClass({ size: "sm" })}>Compare candidates</Link>}>
            <RecordTabs label="Parts of this study" items={VIEWS.map((item) => ({
              text: VIEW_TEXT[item], active: item === view, href: labHref(params, { view: item, trial: item === "variants" ? trialId : undefined }),
            }))} />
            {process.env.TRADE_PLATFORM_LITE === "1" ? (
              <div role="note" aria-label="Lite research limitations">
                <StateNotice tone="warning" title={synthetic ? "Generated prices, for development only" : "A short sample of past prices, for development only"}>
                  {bindings.map((ref) => `${ref.symbol}, ${periodText(ref)}${dayCount(ref)}. `)}Costs are unverified and profit is not validated. Holdout, paper and live execution stay disabled.
                </StateNotice>
              </div>
            ) : null}
            {view === "overview" ? (
              <>
                <TestedSection detail={detail} dataLinks={<DataLinks datasets={summary.datasets} charts={charts} selection={selection} synthetic={synthetic} />} />
                <CandidatesSection detail={detail} params={params} />
                <EconomicsSection economics={detail.economics} />
                <LimitsSection reasons={summary.authority.reasons} />
                <ProvenancePanel
                  source={`strategy_lab_read_model_v1: ${synthetic ? "synthetic fixture " : ""}study ${summary.study_id}`}
                  recordId={summary.study_id}
                  version={String(detail.strategy.execution_convention ?? "strategy-lab-study-v1")}
                  datasetVersion={summary.datasets.map((ref) => `${ref.role} ${ref.dataset_version_id} (${ref.evidence_tier})`).join("; ") || undefined}
                  contentHash={summary.content_hash} asOf={ctx.evidenceTime}
                  limitations={[
                    ...summary.datasets.map((ref) => ref.resolution === "RESEARCH_WINDOW_CATALOGUE"
                      ? `${ref.symbol} ${ref.first_utc_day} to ${ref.last_utc_day}, ${ref.continuous ? "no missing day" : "with missing days"}; days not published: ${ref.not_published_days.join(", ") || "none"}; days rejected: ${ref.rejected_days.join(", ") || "none"}; window ${ref.content_hash}; known before ${ref.knowledge_upper_bound_exclusive ?? "not recorded"}.`
                      : `Dataset ${ref.dataset_version_id} (${ref.content_hash}) is not in the research window catalogue.`),
                    `Numeric policy ${detail.numeric_policy_slot}; cost policy ${detail.cost_policy_slot}.`,
                    `Implementation ${String(detail.strategy.implementation_sha256 ?? "not recorded")}.`,
                    ...(detail.holdout ? [`Holdout cycle ${detail.holdout.cycle_id}, from ${detail.holdout.boundary}.`] : []),
                  ]}
                />
              </>
            ) : view === "variants" ? (
              <>
                {trialId && trialResult ? <VariantDetail studyId={studyId} trialId={trialId} result={trialResult} params={params} /> : null}
                <VariantsSection result={trialsResult} query={query} params={params} metricKeys={metricKeys}
                  same={new Set(detail.parameter_space.filter((dimension) => (dimension.values ?? []).length === 1).map((dimension) => dimension.name))} />
              </>
            ) : view === "settings" ? (
              <SettingsView detail={detail} study={studyOnScreen} metricKeys={metricKeys} params={params} fixed={fixed} heatmapResult={heatmapResult} robustnessResult={robustnessResult} />
            ) : <CostLimitView study={studyOnScreen} result={costResult} />}
          </RecordView>
        )}
      </BrowseLayout>
    </div>
  );
}
