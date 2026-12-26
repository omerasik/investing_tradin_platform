import React from "react";
import Link from "next/link";
import {
  type ChartSeriesRef,
  type ComparisonMetric,
  type ComparisonRow,
  type StrategyLabPageInfo,
  type StrategyLabStudySummary,
  type TerminalComparison,
  type TerminalRerun,
  type TerminalWalkForward,
} from "../../lib/data-access";
import { formatRatio } from "../../lib/format-decimal";
import { codeWords } from "../../lib/status-language";
import { Facts, Missing, RecordSection, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Button, buttonClass } from "../../components/ui/button";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import { MetricValue, metricLabel, RESULT_CHOICES } from "../strategy-lab/metric-value";
import { settingsText } from "../strategy-lab/study-variants";
import { delayText, ReasonList, ShortId, State } from "./evidence-words";
import { netCostability, returnFigure } from "./paper-economics";
import {
  candidateHref, MAX_STUDY_OFFSET, researchChart, researchChartHref, strategyLabHref, TERMINAL_SYMBOLS,
  type CompareSelection, type TerminalSymbol,
} from "./terminal-address";

/**
 * Compare: the chosen candidates of several studies side by side, from recorded evidence only. The reader
 * picks the studies, the result and any order; nothing is ranked by default and there is no overall score.
 * Each kind of evidence keeps its own row, because none of them is a validation.
 */
const FORM = "terminal-comparison-selection";
const SELECT = "ui h-8 min-w-0 max-w-full rounded-md border border-line bg-surface px-2.5 text-sm text-fg";

/** Every result the compared candidates carry, after the common ones, so a choice never needs typing. */
export function resultKeys(rows: ComparisonRow[], chosen: string | undefined): string[] {
  const recorded = rows.flatMap((row) => [...row.search.metrics, ...(row.decimal_rerun.baseline?.metrics ?? [])].map((item) => item.key)).sort();
  return [...new Set([...RESULT_CHOICES, ...recorded, ...(chosen ? [chosen] : [])])];
}

export function MarketFilter({ symbol, view }: { symbol?: TerminalSymbol; view: "compare" | "paper" }) {
  return (
    <FilterBar ariaLabel="Market filter" resetHref={`/terminal?view=${view}`} groups={[{
      id: "review-market", name: "symbol", label: "Instrument", defaultValue: symbol ?? "",
      options: [{ value: "", label: "All instruments" }, ...TERMINAL_SYMBOLS.map((item) => ({ value: item, label: item }))],
    }]}>
      <input type="hidden" name="view" value={view} />
    </FilterBar>
  );
}

/** Where to see the bars behind a chosen instrument. When no single price history matches, it says so. */
export function ChartHint({ charts, symbol, selection }: { charts: ChartSeriesRef[] | undefined; symbol?: TerminalSymbol; selection: CompareSelection }) {
  if (!symbol && !selection.series) return null;
  const { series, reason } = researchChart(charts, symbol, selection.series);
  return (
    <p className="ui m-0 text-sm text-fg-muted">
      {series ? <>See the past prices behind these studies: <Link href={researchChartHref(series, selection)}>{series.instrument} research chart</Link>. They are not live prices.</> : reason}
    </p>
  );
}

function StudyTable({ studies, selection }: { studies: StrategyLabStudySummary[]; selection: CompareSelection }) {
  return (
    <DataTable caption="Studies to compare" captionHidden ariaLabel="Studies to compare" pinFirstColumn={false} className="mb-0">
      <thead><tr><th scope="col"><span className="sr-only">Compare</span></th><th scope="col">Study</th><th scope="col">Strategy</th><th scope="col">Instrument</th><th scope="col" className="r">Variants tested</th></tr></thead>
      <tbody>
        {studies.map((study) => (
          <tr key={study.study_id}>
            <td className="w-8">
              <input type="checkbox" name="compare_study" value={study.study_id} aria-label={`Compare ${study.label}`}
                defaultChecked={selection.studies.includes(study.study_id)} className="ui m-0 size-4 accent-accent-solid" />
            </td>
            <th scope="row"><Link href={strategyLabHref(study.study_id, undefined, selection)}>{study.label}</Link></th>
            <td>{codeWords(study.strategy_family)}</td>
            <td>{study.instrument ?? <Missing>Unknown</Missing>}</td>
            <td className="r num">{study.result_count} of {study.planned_trial_count}</td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

function Choice({ label, name, value, options }: { label: string; name: string; value: string; options: [string, string][] }) {
  return (
    <label className="ui flex min-w-0 flex-col gap-1 text-xs text-fg-muted">
      {label}
      <select name={name} defaultValue={value} className={SELECT}>
        {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
    </label>
  );
}

/** One plain GET form: nothing is written and nothing runs. Paging keeps the choices already made. */
export function CompareForm({ studies, page, selection, metrics, empty }: {
  studies: StrategyLabStudySummary[]; page?: StrategyLabPageInfo; selection: CompareSelection; metrics: string[]; empty: React.ReactNode;
}) {
  const next = page ? page.offset + page.limit : 0;
  return (
    <form id={FORM} method="get" action="/terminal#compare" aria-label="Candidate comparison selection" className="flex flex-col gap-4">
      <input type="hidden" name="view" value="compare" />
      {selection.studies.filter((id) => !studies.some((study) => study.study_id === id)).map((id) => <input key={id} type="hidden" name="compare_study" value={id} />)}
      {selection.symbol ? <input type="hidden" name="symbol" value={selection.symbol} /> : null}
      {selection.series ? <input type="hidden" name="series" value={selection.series} /> : null}
      {selection.paperStudy && selection.paperTrial ? (
        <>
          <input type="hidden" name="paper_study" value={selection.paperStudy} />
          <input type="hidden" name="paper_trial" value={selection.paperTrial} />
        </>
      ) : null}
      {studies.length ? <StudyTable studies={studies} selection={selection} /> : empty}
      {page && (page.offset > 0 || page.has_more) ? (
        <div role="group" aria-label="Study pages" className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
          {page.returned ? <span>Studies {page.offset + 1} to {page.offset + page.returned}</span> : null}
          {page.offset > 0 ? <Button type="submit" size="xs" name="study_offset" value={Math.max(0, page.offset - page.limit)}>Previous studies</Button> : null}
          {page.has_more && next <= MAX_STUDY_OFFSET ? <Button type="submit" size="xs" name="study_offset" value={next}>Next studies</Button> : null}
          {page.has_more && next > MAX_STUDY_OFFSET ? <span>No later page can be shown. Choose one instrument to shorten the list.</span> : null}
        </div>
      ) : null}
      <div className="flex flex-wrap items-end gap-3">
        <Choice label="Result to show" name="compare_metric" value={selection.metric ?? ""}
          options={[["", "Only the ranking result"], ...metrics.map((key): [string, string] => [key, metricLabel(key)])]} />
        <Choice label="Order by" name="compare_dimension" value={selection.sort?.dimension ?? ""}
          options={[["", "No order"], ["SEARCH", "This result in the search"], ["DECIMAL_BASELINE", "This result recalculated exactly"]]} />
        <Choice label="Direction" name="compare_direction" value={selection.sort?.direction ?? ""}
          options={[["", "Choose"], ["DESC", "Highest first"], ["ASC", "Lowest first"]]} />
        <Button type="submit" variant="primary" name="study_offset" value={selection.studyOffset ?? 0}>Compare</Button>
      </div>
      <p className="ui m-0 text-xs text-fg-muted">There is no overall score. An order needs a result and a direction.</p>
    </form>
  );
}

function Recorded({ metrics, name }: { metrics: ComparisonMetric[] | undefined; name: string }) {
  return <MetricValue name={name} value={metrics?.find((item) => item.key === name && item.state === "RECORDED")?.value} />;
}

function RetestCell({ row, metric }: { row: ComparisonRow; metric: string | undefined }) {
  if (!row.walk_forward.reports.length) return <State code={row.walk_forward.claim} />;
  return (
    <>
      <State code={row.walk_forward.claim} />
      {row.walk_forward.reports.map((report) => {
        const spread = metric ? report.dispersion.find((item) => item.metric === metric) : undefined;
        return (
          <div key={report.report_hash} className="mt-1 text-xs text-fg-muted" title={report.report_hash}>
            Chosen in {report.folds_selected_this_candidate.length} of {report.fold_count} periods
            {metric && spread ? <>; {metricLabel(metric).toLowerCase()} middle <MetricValue name={metric} value={spread.median_nearest_rank} />, from <MetricValue name={metric} value={spread.min} /> to <MetricValue name={metric} value={spread.max} /></> : null}
          </div>
        );
      })}
    </>
  );
}

/** The most each buy or sell may cost, as the server assessed it from the exact recalculation. */
export function CostRoomCell({ row }: { row: ComparisonRow }) {
  const assessment = row.cost_fragility;
  if (!assessment) return <Missing>Not available</Missing>;
  return (
    <div data-cost-fragility={row.identity.trial_id}>
      <State code={assessment.status} />
      {assessment.threshold_bps_per_side !== null ? (
        <div className="num mt-1 text-xs text-fg-muted" title={`Stored value: ${assessment.threshold_bps_per_side}`}>
          up to {formatRatio(assessment.threshold_bps_per_side) ?? assessment.threshold_bps_per_side} bps per buy or sell
        </div>
      ) : null}
    </div>
  );
}

/** The exact figures behind the cost limit. Every remainder is the server's; no fee or slippage is assumed here. */
export function CostRoomDetail({ row }: { row: ComparisonRow }) {
  const assessment = row.cost_fragility;
  if (!assessment) return null;
  const fees = assessment.account_fee_evidence;
  const bps = (value: string | null | undefined) => value === null || value === undefined ? undefined : `${value} bps`;
  const none = <Missing>Not available</Missing>;
  return (
    <TechnicalDetails summary={`Room for costs: ${candidateName(row)}`}>
      <div className="flex flex-col gap-3" data-cost-detail={row.identity.trial_id}>
        <Facts items={[
          { label: "Limit from the exact recalculation", value: bps(assessment.threshold_bps_per_side) ?? none },
          { label: "Limit from the fast search", value: bps(assessment.search_threshold_bps_per_side) ?? none },
          { label: "Order delay assumed", value: assessment.lag_micros === null ? none : delayText(assessment.lag_micros) },
          { label: "Tested until (exclusive)", value: row.provenance.evaluation_upper_bound_exclusive ?? none },
          { label: "Unseen data starts", value: row.provenance.holdout_boundary ?? none },
          { label: "Recalculation", value: <ShortId value={row.decimal_rerun.rerun_hash} /> },
        ]} />
        <p className="ui m-0">
          The limit is the sum of the step returns divided by turnover. It leaves out fees, observed spread and funding, and it proves no profit.
        </p>
        {assessment.scenarios.length ? (
          <DataTable caption="What is left after an assumed slippage, in bps per buy or sell" ariaLabel={`Slippage cases ${row.identity.trial_id.slice(0, 8)}`} className="mb-0">
            <thead><tr><th scope="col">Case</th><th scope="col" className="r">Slippage</th><th scope="col" className="r">Left after slippage</th><th scope="col" className="r">Left after the verified fee too</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {assessment.scenarios.map((scenario, index) => (
                <tr key={`${scenario.source}/${scenario.name}/${index}`}>
                  <th scope="row" title={`${scenario.name}. ${scenario.rationale ?? ""} Source: ${scenario.source}`}>{codeWords(scenario.name)}</th>
                  <td className="r num">{scenario.cost_bps_per_side}</td>
                  <td className="r num">{scenario.remaining_bps_per_side ?? none}</td>
                  <td className="r num">{scenario.remaining_after_verified_fee_and_scenario_bps_per_side ?? none}</td>
                  <td><State code={scenario.status} /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : null}
        <div data-account-fee-evidence className="flex flex-col gap-2">
          <Facts items={[
            { label: "Verified taker fee", value: bps(fees?.taker_fee_bps_per_side) ?? none },
            { label: "Left after that fee", value: bps(fees?.remaining_after_fee_bps_per_side) ?? none },
            { label: "Account and fee level", value: fees?.context ? `${fees.context.account_id}, ${fees.context.venue} ${fees.context.product}, ${fees.context.tier}` : none },
            { label: "Checked by", value: fees?.evidence ? `${fees.evidence.fee_schedule?.verified_by}, ${fees.evidence.fee_schedule?.verified_on}` : none },
            { label: "Source", value: fees?.evidence ? `${codeWords(fees.evidence.verification_source)}, ${fees.evidence.fee_schedule?.source_reference}` : none },
            { label: "Fee valid", value: fees?.evidence ? `${fees.evidence.valid_from} to ${fees.evidence.valid_until_exclusive} (exclusive)` : none },
          ]} />
          {fees?.evidence_hash ? <p className="ui m-0 break-all text-xs">Fee record {fees.evidence_hash}</p> : null}
          <p className="ui m-0">A verified fee is not an approval by the owner, and slippage stays an assumption.</p>
          {fees?.reasons.length ? <ReasonList codes={fees.reasons} /> : null}
        </div>
        {assessment.reasons.length ? <ReasonList codes={assessment.reasons} /> : null}
      </div>
    </TechnicalDetails>
  );
}

export function candidateName(row: ComparisonRow): string {
  return `${row.identity.study_label}, candidate ${row.identity.frozen_rank}`;
}

function Order({ row }: { row: ComparisonRow }) {
  if (row.sort_state !== "VALUE") return <Missing>{row.sort_state === "UNSORTED" ? "No order" : "No usable value"}</Missing>;
  return <span className="num">{row.sort_position}{row.tied_with ? ` (tied with ${row.tied_with})` : ""}</span>;
}

/** Kinds of price data, and what a result on them can show. */
const DATA_TIERS: Record<string, string> = {
  T0_SYNTHETIC: "Generated prices",
  T1_RETROSPECTIVE: "Past prices, without their arrival time",
  T2_EVENT_TIME: "Public archive, arrival time assumed",
  T3_PUBLICATION_TIME: "Published with its arrival time",
  T4_FIRST_PARTY_CAPTURE: "Recorded live by this platform",
};

export function ComparisonTable({ comparison, selection }: { comparison: TerminalComparison; selection: CompareSelection }) {
  const { rows, sort } = comparison.comparison;
  const metric = selection.metric;
  const paper = new Map(comparison.paper_evidence.map((item) => [`${item.study_id}/${item.trial_id}`, item]));
  const paperOf = (row: ComparisonRow) => paper.get(`${row.identity.study_id}/${row.identity.trial_id}`);
  const lines: { key: string; label: React.ReactNode; note?: string; cell: (row: ComparisonRow) => React.ReactNode }[] = [
    ...(sort ? [{ key: "ORDER", label: "Place in your order", cell: (row: ComparisonRow) => <Order row={row} /> }] : []),
    { key: "SETTINGS", label: "Settings", cell: (row) => settingsText(row.identity.parameters) },
    {
      key: "SEARCH", label: "Fast search", note: "Ranks variants, decides nothing",
      cell: (row) => (
        <>
          <div>{metricLabel(row.search.frozen_metric)} <MetricValue name={row.search.frozen_metric} value={row.search.frozen_metric_value} /></div>
          {metric && metric !== row.search.frozen_metric ? <div>{metricLabel(metric)} <Recorded metrics={row.search.metrics} name={metric} /></div> : null}
          <div className="text-xs text-fg-muted">Best {row.identity.frozen_rank} of {row.search.multiple_testing_trial_count} tries{row.search.cutoff_tie ? ", tied at the cut" : ""}</div>
        </>
      ),
    },
    {
      key: "DECIMAL_RERUN", label: "Exact recalculation", note: "Confirms the numbers, before costs",
      cell: (row) => (
        <>
          <State code={row.decimal_rerun.claim} />
          {row.decimal_rerun.in_decimal_selection !== null ? <div className="text-xs text-fg-muted">{row.decimal_rerun.in_decimal_selection ? `Still chosen, place ${row.decimal_rerun.decimal_rank}` : "No longer chosen"}</div> : null}
          {metric ? <div>{metricLabel(metric)} <Recorded metrics={row.decimal_rerun.baseline?.metrics} name={metric} /></div> : null}
          {row.decimal_rerun.sweep_lags_missing.length ? <div className="text-xs text-fg-muted">Order delays not tested: {row.decimal_rerun.sweep_lags_missing.map(delayText).join(", ")}</div> : null}
        </>
      ),
    },
    { key: "WALK_FORWARD", label: "Retest on later periods", note: "Before the unseen data, not a validation", cell: (row) => <RetestCell row={row} metric={metric} /> },
    { key: "COST_FRAGILITY", label: "Room for costs", note: "Not an estimate of real costs", cell: (row) => <CostRoomCell row={row} /> },
    {
      key: "VALIDATION", label: <Term id="holdout">Unseen data</Term>, note: "The one real test",
      cell: (row) => row.candidate_state ? <State code={row.candidate_state.state} /> : <Missing>{comparison.cycle.holdout_state === "UNOPENED" ? "Not opened yet" : "No result recorded"}</Missing>,
    },
    { key: "ECONOMICS", label: "Costs", cell: (row) => <State code={row.economics.completeness} /> },
    {
      key: "DATA", label: "Prices used",
      cell: (row) => row.provenance.datasets.length
        ? [...new Set(row.provenance.datasets.map((item) => item.evidence_tier))].map((tier) => <div key={tier} title={tier}>{DATA_TIERS[tier] ?? codeWords(tier)}</div>) : <Missing />,
    },
    {
      key: "PAPER", label: "Paper result", note: "Return per unit traded, not money",
      cell: (row) => {
        const item = paperOf(row);
        if (!item) return <State code="NOT_LOADED" />;
        return <><State code={netCostability(item.economics)} />{item.economics.gross_realized ? <div className="text-xs text-fg-muted">Before costs {returnFigure(item.economics.gross_realized.value)}</div> : null}</>;
      },
    },
    { key: "PARITY", label: "Paper trades against a replay", cell: (row) => <State code={paperOf(row)?.parity.status ?? "NOT_LOADED"} /> },
    { key: "FUNDING", label: "Funding records", cell: (row) => <State code={paperOf(row)?.funding.status ?? "NOT_LOADED"} /> },
    { key: "RISK", label: "Paper risk", cell: (row) => <State code={paperOf(row)?.risk.status ?? "NOT_LOADED"} /> },
  ];
  return (
    <DataTable caption={`${rows.length} ${rows.length === 1 ? "candidate" : "candidates"}, before costs${sort ? `, ordered by ${metricLabel(sort.metric)}, ${sort.direction === "DESC" ? "highest" : "lowest"} first` : ", in no order"}`} ariaLabel="Candidate comparison table">
      <thead>
        <tr>
          <th scope="col">Evidence</th>
          {rows.map((row) => (
            <th scope="col" key={row.identity.trial_id} data-compare-candidate={row.identity.trial_id} className="min-w-44">
              <Link href={strategyLabHref(row.identity.study_id, row.identity.trial_id, selection)}>{candidateName(row)}</Link>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {lines.map((line) => (
          <tr key={line.key} data-stage-row={line.key} className="align-top">
            <th scope="row" className="min-w-36">{line.label}{line.note ? <span className="block text-xs font-normal text-fg-muted">{line.note}</span> : null}</th>
            {rows.map((row) => <td key={row.identity.trial_id}>{line.cell(row)}</td>)}
          </tr>
        ))}
        <tr>
          <th scope="row"><span className="sr-only">Review</span></th>
          {rows.map((row) => (
            <td key={row.identity.trial_id}>
              <Link href={candidateHref(row.identity.study_id, row.identity.trial_id, selection)} aria-label={`Review ${candidateName(row)}`} className={buttonClass({ size: "xs" })}>Review</Link>
            </td>
          ))}
        </tr>
      </tbody>
    </DataTable>
  );
}

/** How the comparison itself was made: what each kind of evidence can claim and where the studies differ. */
function ComparisonNotes({ comparison, studies }: { comparison: TerminalComparison; studies: StrategyLabStudySummary[] }) {
  const { studies_without_frozen_set: without, cross_study: cross, sort, tie_break: tie, output_hash: hash } = comparison.comparison;
  const nameOf = (id: string) => studies.find((study) => study.study_id === id)?.label;
  return (
    <>
      {cross.differences.length ? (
        <StateNotice tone="warning" title="These studies are not like for like">They differ in: {cross.differences.map((item) => codeWords(item).toLowerCase()).join(", ")}.</StateNotice>
      ) : null}
      {without.length ? (
        <StateNotice title={without.length === 1 ? "One study has no chosen candidates" : `${without.length} studies have no chosen candidates`}>
          Choosing them is step 2 of <Link href="/terminal?view=steps">Next steps</Link>. Until then there is nothing to compare for {without.map((id, index) => <React.Fragment key={id}>{index ? ", " : null}{nameOf(id) ?? <ShortId value={id} />}</React.Fragment>)}.
        </StateNotice>
      ) : null}
      <TechnicalDetails summary="What each kind of evidence can show">
        <dl className="ui m-0 flex flex-col gap-2">
          {comparison.evidence_stages.map((stage) => (
            <div key={stage.stage} data-stage={stage.stage}>
              <dt className="ui font-medium text-fg">{stage.label} <code className="text-2xs text-fg-subtle">{stage.claim}</code></dt>
              <dd className="ui m-0">{stage.meaning}</dd>
            </div>
          ))}
        </dl>
        <p className="ui m-0 mt-3">
          Claim <code>{comparison.claim}</code>. Overall score: {comparison.composite_score.toLowerCase()}. Unseen data: {codeWords(comparison.holdout).toLowerCase()}.
          {sort ? ` Ties: ${tie}.` : null} Record <ShortId value={hash} />.
        </p>
      </TechnicalDetails>
    </>
  );
}

export function ComparisonResult({ comparison, unavailable, selection, studies = [] }: { studies?: StrategyLabStudySummary[]; comparison?: TerminalComparison; unavailable?: string; selection: CompareSelection }) {
  if (!selection.studies.length) return <StateNotice title="Choose at least one study">Tick a study above and press Compare. Its chosen candidates then appear here side by side.</StateNotice>;
  if (!comparison) return <StateNotice title="The comparison could not be read" tone="warning">{unavailable}</StateNotice>;
  const { rows } = comparison.comparison;
  return (
    <div className="flex flex-col gap-3">
      {rows.length ? <ComparisonTable comparison={comparison} selection={selection} /> : null}
      {rows.map((row) => <CostRoomDetail key={row.identity.trial_id} row={row} />)}
      <ComparisonNotes comparison={comparison} studies={studies} />
    </div>
  );
}

/** Every recorded exact recalculation: the chosen set of one study, computed again in exact decimal arithmetic. */
export function RerunSection({ reruns, unavailable, selection }: { reruns?: TerminalRerun[]; unavailable: string; selection: CompareSelection }) {
  return (
    <RecordSection level={2} title="Exact recalculations" description="The chosen variants computed again in exact decimal arithmetic. This confirms the numbers. They stay before costs.">
      {!reruns ? <p className="ui m-0 text-fg-muted">{unavailable}</p> : !reruns.length ? <p className="ui m-0 text-fg-muted">No recalculation is recorded yet.</p> : (
        <DataTable caption="Exact recalculations" captionHidden ariaLabel="Exact recalculations" className="mb-0">
          <thead><tr><th scope="col">Study</th><th scope="col">State</th><th scope="col">Candidates it chose</th><th scope="col">Recorded</th></tr></thead>
          <tbody>
            {reruns.map((rerun) => (
              <tr key={rerun.rerun_hash} title={rerun.rerun_hash}>
                <th scope="row"><Link href={strategyLabHref(rerun.study_id, undefined, selection)}>{rerun.study_label}</Link></th>
                <td><State code={rerun.claim} /></td>
                <td>
                  {rerun.selected.length ? rerun.selected.map((item) => (
                    <div key={item.trial_id}>
                      <Link href={candidateHref(rerun.study_id, item.trial_id, selection)}>Candidate {item.rank}</Link>, {metricLabel(rerun.metric).toLowerCase()} <MetricValue name={rerun.metric} value={item.metric_value} />
                    </div>
                  )) : <Missing>None</Missing>}
                </td>
                <td><When value={rerun.recorded_at} dateOnly /></td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
    </RecordSection>
  );
}

/** Recorded retests: a study's choice repeated on several later periods, before the unseen data. */
export function RetestSection({ reports, unavailable }: { reports?: TerminalWalkForward[]; unavailable: string }) {
  return (
    <RecordSection level={2} title="Retests on later periods" description="The choice is made on one period and checked on the next, several times. It helps development and is not a validation.">
      {!reports ? <p className="ui m-0 text-fg-muted">{unavailable}</p> : !reports.length ? <p className="ui m-0 text-fg-muted">No retest is recorded yet.</p> : (
        <DataTable caption="Retests on later periods" captionHidden ariaLabel="Retests on later periods" className="mb-0">
          <thead><tr><th scope="col">Study</th><th scope="col" className="r">Periods</th><th scope="col" className="r">With a choice</th><th scope="col" className="r">Variants tried</th><th scope="col">Data ends before</th></tr></thead>
          <tbody>
            {reports.map((report) => (
              <tr key={report.report_hash} data-walk-forward={report.report_hash} title={report.report_hash}>
                <th scope="row"><Link href={strategyLabHref(report.study_id)}>{report.study_label}</Link></th>
                <td className="r num">{report.folds.length}</td>
                <td className="r num">{report.folds.filter((fold) => fold.selected_trial_id).length}</td>
                <td className="r num">{report.multiple_testing_trial_count}</td>
                <td><When value={report.evaluation_end_exclusive} /></td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
    </RecordSection>
  );
}

