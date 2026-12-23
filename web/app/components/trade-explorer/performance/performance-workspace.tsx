import React from "react";
import { Facts, Missing, PointList, RecordSection } from "../../browse";
import { DataTable } from "../../data-table";
import { buttonClass } from "../../ui/button";
import { StatusPill } from "../../ui/badge";
import { StateNotice, TechnicalDetails } from "../../ui/panel";
import { Term } from "../../ui/tip";
import { formatRatio } from "../../../lib/format-decimal";
import {
  PERFORMANCE_PERIODS_PER_YEAR, PERFORMANCE_WINDOWS, reasonText, type Episode, type PerformanceAssumptions, type PerformanceView,
} from "../../../lib/performance-analytics";
import { codeWords } from "../../../lib/status-language";
import { ExactValue } from "../exact-value";
import { Timestamp } from "../timestamp";
import { BenchmarkSectionView } from "./benchmark-section";
import { BucketTable, CalendarHeatmap } from "./calendar-views";
import { RollingChart } from "./rolling-chart";

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);
const FIELD = "ui h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-sm text-fg";

/** The recovered UTC date of a bar, or its number when no date is recorded. Neither is ever inferred. */
function When({ date, index }: { date: string | null; index: number | null }) {
  if (date) return <Timestamp value={`${date}T00:00:00Z`} />;
  return index === null ? <Missing>None</Missing> : <>bar {index}</>;
}

function EpisodeTable({ episodes, dated }: { episodes: Episode[]; dated: boolean }) {
  if (episodes.length === 0) return <p className="ui m-0 text-fg-muted" data-testid="no-episodes">The value never fell below its peak.</p>;
  return (
    <DataTable caption="Every fall from a peak" captionHidden ariaLabel="Every fall from a peak" testId="episode-table" className="mb-0">
      <thead><tr>
        <th scope="col">Peak</th><th scope="col">Lowest point</th><th scope="col">Back at the peak</th>
        <th scope="col" className="r">Fall</th><th scope="col" className="r">Periods falling</th><th scope="col" className="r">Periods recovering</th><th scope="col" className="r">Periods below the peak</th>
      </tr></thead>
      <tbody>
        {episodes.map((episode, index) => (
          <tr key={episode.peak_index} data-testid="episode-row" data-recovered={episode.recovered}>
            <th scope="row"><When date={dated ? episode.peak_date : null} index={episode.peak_index} /></th>
            <td><When date={dated ? episode.trough_date : null} index={episode.trough_index} /></td>
            <td>{episode.recovered ? <When date={dated ? episode.recovery_date : null} index={episode.recovery_index} />
              : <StatusPill status="NOT_RECOVERED" label="Not yet" tone="warning" />}</td>
            <td className="r num"><ExactValue exact={episode.depth} kind="percent" label={`fall ${index + 1}`} signed /></td>
            <td className="r num">{episode.periods_peak_to_trough}</td>
            <td className="r num">{episode.periods_trough_to_recovery ?? <Missing>None</Missing>}</td>
            <td className="r num" title={episode.recovered ? undefined : "Still below the peak when the data ends, so the real number may be higher"}>{episode.recovered ? episode.periods_underwater : `at least ${episode.periods_underwater}`}</td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

function AssumptionsForm({ action, current }: { action: string; current: PerformanceAssumptions | null }) {
  return (
    <form method="get" action={action} className="ui mb-4" data-testid="rolling-form" aria-label="Moving window settings">
      <input type="hidden" name="view" value="time" />
      <div className="flex flex-wrap items-end gap-3">
        <label className="ui grid w-full gap-1 text-xs text-fg-muted sm:w-36">Window, in periods
          <select name="pa_window" defaultValue={String(current?.window ?? 30)} className={FIELD}>
            {[...new Set([...PERFORMANCE_WINDOWS, ...(current ? [current.window] : [])])].map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
        <label className="ui grid w-full gap-1 text-xs text-fg-muted sm:w-36">Periods in one year
          <select name="pa_ppy" defaultValue={String(current?.periodsPerYear ?? 365)} className={FIELD}>{PERFORMANCE_PERIODS_PER_YEAR.map((value) => <option key={value} value={value}>{value}</option>)}</select>
        </label>
        <label className="ui grid w-full gap-1 text-xs text-fg-muted sm:w-44">Risk-free rate per period
          <input name="pa_rf" inputMode="decimal" defaultValue={current?.riskFree ?? "0"} pattern="0(\.[0-9]{1,18})?" aria-describedby="pa-rf-help" className={FIELD} />
        </label>
        <button type="submit" className={buttonClass({ variant: current ? "secondary" : "primary" })} data-testid="rolling-apply">{current ? "Update" : "Calculate"}</button>
      </div>
      <p id="pa-rf-help" className="ui m-0 mt-1.5 max-w-[80ch] text-xs text-fg-muted">
        These are your assumptions, not recorded facts. A risk-free rate of 0 means that cash earns nothing. Markets open every day have 365 periods in one year, stock markets about 252.
      </p>
    </form>
  );
}

/**
 * How one backtest did over time. Every figure is the server's exact text from the pinned drawdown, rolling and
 * calendar modules; this component lays them out and never computes a financial value. Each section reports its
 * own evidence state, and a partial or missing result says so in words.
 */
export function PerformanceWorkspace({ view, assumptions, formAction }: {
  view: PerformanceView; assumptions: PerformanceAssumptions | null; formAction: string;
}) {
  const { drawdown, rolling, calendar, benchmark, time_mapping: mapping } = view;
  const summary = drawdown.summary ?? {};
  const windows = rolling.windows ?? [];
  const latest = windows.length ? windows[windows.length - 1] : null;
  const ytd = calendar.year_to_date;
  const dated = drawdown.dates === "RECOVERED_UTC_DATES";
  const ratio = (name: string) => {
    const reason = latest?.reasons[name];
    return formatRatio(latest?.metrics[name]) ?? <Missing><span title={reason}>{reason ? reasonText(reason) : "Unavailable"}</span></Missing>;
  };
  const assumptionText = rolling.assumptions
    ? `${rolling.assumptions.window_length} periods per window, ${rolling.assumptions.periods_per_year} periods in one year, risk-free rate ${rolling.assumptions.risk_free_per_period} per period: your assumptions.` : "";
  return (
    <div data-testid="performance-workspace" className="flex flex-col gap-8">
      {mapping.state !== "VERIFIED" ? (
        <StateNotice tone="warning" title="No calendar dates for this backtest" role="note">
          {reasonText(text(mapping.reason))}. Falls from a peak are counted in bars. Months and moving windows need dates, and no date is guessed.
        </StateNotice>
      ) : mapping.valuation_frequency ? null : (
        <StateNotice tone="warning" title="The bars are not proven to be daily" role="note">{reasonText(text(mapping.frequency_reason))}. Months and moving windows are not calculated.</StateNotice>
      )}

      <RecordSection level={2} id="falls" title={<>Falls from a peak (<Term id="drawdown">drawdown</Term>)</>} description="How deep the value fell after each high, and how long it took to come back.">
        {drawdown.state === "AVAILABLE" ? (
          <div className="flex flex-col gap-4">
            <div data-testid="drawdown-summary">
              <Facts items={[
                { label: "Largest fall", value: <ExactValue exact={text(summary.max_drawdown)} kind="percent" label="largest fall" signed /> },
                { label: "Below the peak at the end", value: <ExactValue exact={text(summary.current_drawdown)} kind="percent" label="fall at the end" signed /> },
                { label: "Longest time below a peak", value: summary.longest_underwater_periods === undefined ? null : `${summary.longest_underwater_periods} periods` },
                { label: "Share of time below a peak", value: <ExactValue exact={text(summary.time_underwater_fraction)} kind="share" label="share of time below a peak" /> },
                { label: "Average depth, large falls count more (ulcer index)", value: <ExactValue exact={text(summary.ulcer_index)} kind="share" label="ulcer index" /> },
                { label: "Number of falls", value: summary.episode_count === undefined ? null : String(summary.episode_count) },
              ]} />
            </div>
            <EpisodeTable episodes={drawdown.episodes ?? []} dated={dated} />
            <p className="ui m-0 text-xs text-fg-muted">{dated ? "Dates are the UTC dates of the sealed price bars." : "Counted in bars, because no date is recorded for them."}</p>
          </div>
        ) : <StateNotice tone="warning" title="Falls from a peak are not available" role="note">{reasonText(drawdown.reason)}</StateNotice>}
      </RecordSection>

      <RecordSection level={2} id="months" title="Months, quarters and years" description="Each return compounds the daily returns inside the period. A partial period covers only the days with data.">
        {calendar.state === "AVAILABLE" ? (
          <div className="flex flex-col gap-4">
            <CalendarHeatmap rows={calendar.heatmap ?? []} />
            <p className="ui m-0 text-xs text-fg-muted">
              The data runs from <Timestamp value={calendar.coverage_start ? `${calendar.coverage_start}T00:00:00Z` : null} /> to <Timestamp value={calendar.coverage_end ? `${calendar.coverage_end}T00:00:00Z` : null} />. A dashed outline marks a partial month.
            </p>
            <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
              <BucketTable title="Quarters" buckets={calendar.quarterly ?? []} testId="quarterly-table" />
              <BucketTable title="Years" testId="annual-table"
                buckets={[...(calendar.annual ?? []), ...(ytd ? [{ ...ytd, label: `${ytd.label.slice(0, 4)}, up to the last day` }] : [])]} />
            </div>
          </div>
        ) : <StateNotice title="No monthly returns" role="note"><span data-testid="calendar-reason" title={calendar.reason}>{reasonText(calendar.reason)}</span></StateNotice>}
      </RecordSection>

      <RecordSection level={2} id="performance-rolling" title="Moving windows" description="The same figures over a window that moves through the test. It shows whether a good result came from one lucky stretch.">
        <AssumptionsForm action={formAction} current={assumptions} />
        {rolling.state === "AVAILABLE" && windows.length > 0 && latest ? (
          <div className="flex flex-col gap-5">
            <div data-testid="rolling-latest">
              <h3 className="ui m-0 mb-2 text-sm font-medium text-fg">Last window, ending <Timestamp value={`${latest.end_date}T00:00:00Z`} /></h3>
              <Facts items={[
                { label: "Return for the risk taken (Sharpe)", value: ratio("sharpe") },
                { label: "Return for the losses taken (Sortino)", value: ratio("sortino") },
                { label: "Volatility per year", value: <ExactValue exact={latest.metrics.annualized_volatility} kind="share" label="volatility of the last window" /> },
                { label: "Return in the window", value: <ExactValue exact={latest.metrics.total_return} kind="percent" label="return of the last window" signed /> },
                { label: "Largest fall in the window", value: <ExactValue exact={latest.metrics.max_drawdown} kind="percent" label="largest fall in the last window" signed /> },
              ]} />
            </div>
            <RollingChart windows={windows} assumptionsText={assumptionText} />
          </div>
        ) : <StateNotice title={assumptions ? "Moving windows could not be calculated" : "Choose the settings first"} role="note"><span data-testid="rolling-reason" title={rolling.reason ?? undefined}>{reasonText(rolling.reason)}</span></StateNotice>}
      </RecordSection>

      <RecordSection level={2} id="performance-benchmark" title="Against a benchmark" description="Whether the strategy did better than simply holding something else.">
        <BenchmarkSectionView benchmark={benchmark} />
      </RecordSection>

      <TechnicalDetails summary="Assumptions, definitions and checks">
        <div className="flex flex-col gap-4">
          <div data-testid="performance-assumptions"><PointList items={view.assumptions} empty="No assumption is recorded." /></div>
          <dl className="ui m-0 grid gap-2" data-testid="performance-definitions">
            {Object.entries(view.definitions).map(([id, definition]) => (
              <div key={id} data-testid={`def-${id}`}><dt className="ui font-medium text-fg">{codeWords(id)}</dt><dd className="ui m-0">{definition}</dd></div>
            ))}
          </dl>
          <PointList items={view.limitations} empty="No limit is recorded." />
          <Facts items={[
            { label: "Difference to the value chart", value: drawdown.reconciliation ? `${text(drawdown.reconciliation.difference) ?? "not recorded"}, allowed ${text(drawdown.reconciliation.tolerance) ?? "not recorded"}` : null },
            { label: "How dates were found", value: text(mapping.method) ? codeWords(text(mapping.method) as string) : null },
            { label: "Largest rounding of an input", value: text(view.evidence.max_input_quantization_error) },
            { label: "Calculation versions", value: [drawdown.calculation_version, rolling.calculation_version, calendar.calculation_version].filter(Boolean).join(", ") || null },
            { label: "Content hash", value: view.content_hash },
            { label: "Date mapping hash", value: text(mapping.mapping_hash) },
          ]} />
        </div>
      </TechnicalDetails>
    </div>
  );
}
