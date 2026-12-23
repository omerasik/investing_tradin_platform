import React from "react";
import Link from "next/link";
import { Missing, RecordSection } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import { unreadText, type StrategyLabEvidenceIdentity, type StrategyLabHeatmap, type StrategyLabHeatmapCell, type StrategyLabStudyDetail } from "../../lib/data-access";
import { codeWords } from "../../lib/status-language";
import { robustnessCounts, robustnessMarkersIntact, sameSignText, type StrategyLabParameterRobustness } from "../../lib/strategy-lab-robustness";
import type { EvidenceResult } from "../../operator-contracts";
import { crossViewMismatch, evidenceMismatch, type StudyOnScreen } from "./evidence-consistency";
import { MetricValue, metricLabel, metricText } from "./metric-value";
import { Reasons } from "./study-overview";
import { Carry, settingValue } from "./study-variants";
import { labHref, type Params } from "./study-address";

/**
 * The settings map and the stability table of one study. Signs, ranks and neighbour statistics are
 * computed on the server with Decimal; the browser only maps an integer rank onto a shade. Both are
 * withheld when the evidence they were computed from is not the study on screen.
 */
const SHADES = 10;

function shade(cell: StrategyLabHeatmapCell, distinct: number): number {
  if (cell.rank === null || distinct <= 1) return 0;
  return Math.round(((cell.rank - 1) * (SHADES - 1)) / (distinct - 1));
}

const CELL_TEXT: Record<string, string> = {
  METRIC_UNAVAILABLE: "No value", INADMISSIBLE_PARAMETERS: "Not allowed", FAILED: "Failed", CANCELLED: "Cancelled", PENDING: "Waiting", NO_TRIAL: "Not tested", AMBIGUOUS: "Several",
};

function MapCell({ cell, heatmap, params }: { cell: StrategyLabHeatmapCell; heatmap: StrategyLabHeatmap; params: Params }) {
  const trial = cell.trial_ids.length === 1 ? cell.trial_ids[0] : undefined;
  const text = cell.state === "VALUE" && cell.value !== null ? metricText(heatmap.metric ?? "", cell.value) : CELL_TEXT[cell.state] ?? codeWords(cell.state);
  const title = [
    cell.ordinal !== null ? `Variant ${cell.ordinal}` : null,
    cell.value !== null ? `stored value ${cell.value}` : cell.reason ?? cell.state,
    cell.rank !== null ? `rank ${cell.rank} of ${heatmap.distinct_values}, 1 is the lowest` : null,
    cell.frozen_rank !== null ? `chosen candidate ${cell.frozen_rank}` : null,
    cell.decimal_rerun_status ? `exact recalculation ${cell.decimal_rerun_status}` : null,
  ].filter(Boolean).join(", ");
  const body = <>{text}{cell.frozen_rank !== null ? <span aria-hidden="true"> ●</span> : null}</>;
  return (
    <td className={cell.state === "VALUE" ? `heatmap-cell heat-${shade(cell, heatmap.distinct_values)}` : "heatmap-cell heatmap-cell-none"}
      data-state={cell.state} data-x={cell.x} data-y={cell.y} title={title}>
      {trial ? <Link href={labHref(params, { view: "variants", trial })} aria-label={`${text}. ${title}. Open this variant`}>{body}</Link> : body}
    </td>
  );
}

function EvidenceIdentity({ evidence, notes }: { evidence: StrategyLabEvidenceIdentity; notes: readonly string[] }) {
  return (
    <TechnicalDetails summary="How this was calculated">
      <p className="ui m-0">
        From study <code className="break-all">{evidence.study_content_hash}</code>, manifest <code className="break-all">{evidence.manifest_hash ?? "none recorded"}</code>,{" "}
        {evidence.result_count} results of {evidence.trial_count} variants, results digest <code className="break-all">{evidence.results_digest}</code>.
      </p>
      {notes.length ? <ul className="ui m-0 mt-2 list-disc pl-4">{notes.map((line) => <li key={line}>{line}</li>)}</ul> : null}
    </TechnicalDetails>
  );
}
export { EvidenceIdentity };

export function SettingsView({ detail, study, metricKeys, params, fixed, heatmapResult, robustnessResult }: {
  detail: StrategyLabStudyDetail; study: StudyOnScreen; metricKeys: string[]; params: Params; fixed: [string, string][];
  heatmapResult: EvidenceResult<StrategyLabHeatmap> | undefined; robustnessResult: EvidenceResult<StrategyLabParameterRobustness> | undefined;
}) {
  const dimensions = detail.parameter_space.map((dimension) => ({ name: String(dimension.name), values: (dimension.values ?? []).map(String) }));
  const fixedByName = new Map(fixed);
  const heatmap = heatmapResult?.state === "AVAILABLE" ? heatmapResult.value : undefined;
  const robustness = robustnessResult?.state === "AVAILABLE" ? robustnessResult.value : undefined;
  const crossMismatch = crossViewMismatch(heatmap?.evidence, robustness?.evidence);
  const choose = { value: "", label: "Choose" };
  const settings = [choose, ...dimensions.map(({ name }) => ({ value: name, label: codeWords(name) }))];
  const metric = params.hm;
  return (
    <>
      <RecordSection title="Settings map" description={<>One good cell among poor ones is usually luck. A good area is a better sign. Looking for the best cell is how <Term id="overfitting">overfitting</Term> starts, so none is marked.</>}>
        {dimensions.length < 2 ? <StateNotice title="No map for this study">A map needs two settings. This study has {dimensions.length}.</StateNotice> : (
          <FilterBar ariaLabel="Settings map choices" submitLabel="Show"
            resetHref={labHref(params, { view: "settings", hx: undefined, hy: undefined, hm: undefined, hf: undefined, trial: undefined })}
            groups={[
              { id: "heatmap-metric", name: "hm", label: "Result", defaultValue: metric ?? "", options: [choose, ...metricKeys.map((key) => ({ value: key, label: metricLabel(key) }))] },
              { id: "heatmap-x", name: "hx", label: "Columns", defaultValue: params.hx ?? "", options: settings },
              { id: "heatmap-y", name: "hy", label: "Rows", defaultValue: params.hy ?? "", options: settings },
              ...(params.hx && params.hy ? dimensions.filter(({ name }) => name !== params.hx && name !== params.hy) : []).map(({ name, values }) => ({
                id: `heatmap-fixed-${name}`, name: "hf", label: `${codeWords(name)} fixed at`,
                defaultValue: fixedByName.has(name) ? `${name}:${fixedByName.get(name)}` : "",
                options: [choose, ...values.map((value) => ({ value: `${name}:${value}`, label: settingValue(value) }))],
              })),
            ]}>
            <Carry params={params} keys={["study", "view", "family", "instrument", "study_offset", "sort", "dir", "outcome", "frozen", "offset", "limit"]} />
          </FilterBar>
        )}
        {dimensions.length < 2 ? null : <HeatmapState heatmap={heatmap} result={heatmapResult} study={study} crossMismatch={crossMismatch} params={params} />}
      </RecordSection>
      <Stability metric={metric} result={robustnessResult} view={robustness} study={study} crossMismatch={crossMismatch} />
    </>
  );
}

function Mismatch({ kind, reason }: { kind: "MISMATCH" | "RESULTS_CHANGED"; reason: string }) {
  return (
    <div data-evidence={kind}>
      <StateNotice tone="warning" title={kind === "MISMATCH" ? "Not shown: it belongs to other data" : "Not shown: the results changed while this page was loading"}>
        {kind === "MISMATCH" ? `${reason.charAt(0).toUpperCase()}${reason.slice(1)}.` : "Reload the page."}
      </StateNotice>
    </div>
  );
}

function HeatmapState({ heatmap, result, study, crossMismatch, params }: {
  heatmap: StrategyLabHeatmap | undefined; result: EvidenceResult<StrategyLabHeatmap> | undefined; study: StudyOnScreen; crossMismatch: string | null; params: Params;
}) {
  if (!result) return <StateNotice title="Choose a result and two settings">Nothing is chosen for you. Any other setting then needs one fixed value.</StateNotice>;
  if (!heatmap) return <StateNotice title="The map could not be read" tone="warning">{unreadText(result)}</StateNotice>;
  const mismatch = evidenceMismatch(heatmap.evidence, study);
  if (mismatch) return <Mismatch kind="MISMATCH" reason={mismatch} />;
  if (crossMismatch) return <Mismatch kind="RESULTS_CHANGED" reason={crossMismatch} />;
  if (heatmap.state !== "AVAILABLE") {
    return <div data-heatmap-state={heatmap.state}><StateNotice title={heatmap.state === "SELECTION_REQUIRED" ? "One more choice is needed" : heatmap.state === "SELECTION_INVALID" ? "This choice does not work" : "No map is available"}><Reasons codes={heatmap.reasons} /></StateNotice></div>;
  }
  return (
    <>
      <DataTable caption={`${metricLabel(heatmap.metric ?? "")} by ${codeWords(heatmap.y ?? "").toLowerCase()} (rows) and ${codeWords(heatmap.x ?? "").toLowerCase()} (columns), before costs`} ariaLabel="Settings map">
        <thead>
          <tr>
            <th scope="col">{codeWords(heatmap.y ?? "")}</th>
            {heatmap.x_values.map((x) => <th key={x} scope="col" className="num text-center">{settingValue(x)}</th>)}
          </tr>
        </thead>
        <tbody>
          {heatmap.y_values.map((y) => (
            <tr key={y}>
              <th scope="row" className="num">{settingValue(y)}</th>
              {heatmap.cells.filter((cell) => cell.y === y).map((cell) => <MapCell key={`${cell.x}|${cell.y}`} cell={cell} heatmap={heatmap} params={params} />)}
            </tr>
          ))}
        </tbody>
      </DataTable>
      <p className="ui m-0 mb-3 text-xs text-fg-muted">A stronger colour is a higher value. That is an order, not a judgement: for the largest fall, higher is worse. ● marks a chosen candidate.</p>
      <EvidenceIdentity evidence={heatmap.evidence} notes={heatmap.selection} />
    </>
  );
}

function Stability({ metric, result, view, study, crossMismatch }: {
  metric: string | undefined; result: EvidenceResult<StrategyLabParameterRobustness> | undefined; view: StrategyLabParameterRobustness | undefined;
  study: StudyOnScreen; crossMismatch: string | null;
}) {
  return (
    <RecordSection title="Does a small change ruin it?" description="Each variant beside the variants one step away. A result that survives small changes is less likely to be luck. No pass mark is approved, so there is no verdict.">
      <StabilityState metric={metric} result={result} view={view} study={study} crossMismatch={crossMismatch} />
    </RecordSection>
  );
}

function StabilityState({ metric, result, view, study, crossMismatch }: Parameters<typeof Stability>[0]) {
  if (!metric || !result) return <StateNotice title="Choose a result above">The comparison uses the same result as the map.</StateNotice>;
  if (!view) return <StateNotice title="The comparison could not be read" tone="warning">{unreadText(result)}</StateNotice>;
  const mismatch = evidenceMismatch(view.evidence, study);
  if (mismatch) return <Mismatch kind="MISMATCH" reason={mismatch} />;
  if (crossMismatch) return <Mismatch kind="RESULTS_CHANGED" reason={crossMismatch} />;
  if (!robustnessMarkersIntact(view)) {
    return <div data-robustness-state="MARKERS_MISSING"><StateNotice title="Not shown" tone="warning">The answer does not say that it is before costs, without a verdict and without reading the holdout.</StateNotice></div>;
  }
  if (view.state !== "AVAILABLE") return <div data-robustness-state="UNAVAILABLE"><StateNotice title="No comparison is available"><Reasons codes={view.reasons} /></StateNotice></div>;
  if (view.points.length === 0) return <div data-robustness-state="EMPTY"><StateNotice title="No variant has this result">Nothing is filled in for a missing value.</StateNotice></div>;
  const totals = robustnessCounts(view.points);
  // A setting with one value tells no two variants apart.
  const names = Object.keys(view.points[0].parameters).filter((name) => new Set(view.points.map((point) => point.parameters[name])).size > 1);
  const cell = (value: string | null) => <td className="r"><MetricValue name={metric} value={value} /></td>;
  return (
    <>
      <p className="ui m-0 mb-3" data-robustness-counts>
        {totals.points} of {view.planned_point_count} variants have this result.{" "}
        {totals.incomplete ? `${totals.incomplete} of them miss a neighbour, which is shown and never filled in.` : "Each has all its neighbours."}
        {view.unassessed_axes.length ? ` Not compared: ${view.unassessed_axes.map((name) => codeWords(name).toLowerCase()).join(", ")}.` : ""}
      </p>
      <DataTable caption={`${metricLabel(metric)} of each variant and its neighbours, before costs`} ariaLabel="Stability">
        <thead>
          <tr>
            {names.map((name) => <th key={name} scope="col">{codeWords(name)}</th>)}
            <th scope="col" className="r">{metricLabel(metric)}</th><th scope="col" className="r">Lowest neighbour</th><th scope="col" className="r">Middle</th><th scope="col" className="r">Highest</th>
            <th scope="col" className="r">Same sign</th><th scope="col" className="r">Missing</th>
          </tr>
        </thead>
        <tbody>
          {view.points.map((point) => (
            <tr key={point.space_index} data-complete={point.complete ? "yes" : "no"}>
              {names.map((name) => <td key={name} className="num">{point.parameters[name] === undefined ? <Missing>Not available</Missing> : settingValue(point.parameters[name])}</td>)}
              {cell(point.metric)}{cell(point.neighbour_min)}{cell(point.neighbour_median)}{cell(point.neighbour_max)}
              <td className="r num">{sameSignText(point)}</td>
              <td className="r num" data-missing={point.missing_neighbour_count}>{point.missing_neighbour_count || "None"}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <EvidenceIdentity evidence={view.evidence} notes={[...view.selection, `Comparison hash ${view.robustness_hash ?? "not recorded"}.`]} />
    </>
  );
}
