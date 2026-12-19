import React from "react";
import Link from "next/link";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../../ui/panel";
import { formatRatio } from "../../../lib/format-decimal";
import {
  PERFORMANCE_PERIODS_PER_YEAR, PERFORMANCE_WINDOWS, reasonText, type Episode, type PerformanceAssumptions, type PerformanceView,
} from "../../../lib/performance-analytics";
import { ExactValue } from "../exact-value";
import { BucketTable, CalendarHeatmap, StatusChip } from "./calendar-views";
import { RollingChart } from "./rolling-chart";

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);

function Definition({ id, term, children }: { id: string; term: string; children: string }) {
  return <details className="pa-def" data-testid={`def-${id}`}><summary>{term}</summary><p className="m-0 text-2xs text-fg-muted">{children}</p></details>;
}

function when(date: string | null, index: number | null): string {
  return date ?? (index === null ? "—" : `bar ${index}`);
}

function EpisodeTable({ episodes, dated }: { episodes: Episode[]; dated: boolean }) {
  if (episodes.length === 0) return <p className="empty-notice" data-testid="no-episodes">No drawdown episode: equity never fell below its running peak.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="data-table pa-table" data-testid="episode-table">
        <caption className="sr-only">Drawdown episodes with depth, duration and recovery</caption>
        <thead><tr>
          <th scope="col">#</th><th scope="col">Peak</th><th scope="col">Trough</th><th scope="col">Recovery</th>
          <th scope="col" className="text-right">Depth</th><th scope="col" className="text-right">Peak→trough</th>
          <th scope="col" className="text-right">Trough→recovery</th><th scope="col" className="text-right">Underwater</th><th scope="col">Status</th>
        </tr></thead>
        <tbody>
          {episodes.map((episode, index) => (
            <tr key={episode.peak_index} data-testid="episode-row" data-recovered={episode.recovered}>
              <th scope="row">{index + 1}</th>
              <td className="num">{when(dated ? episode.peak_date : null, episode.peak_index)}</td>
              <td className="num">{when(dated ? episode.trough_date : null, episode.trough_index)}</td>
              <td className="num">{episode.recovered ? when(dated ? episode.recovery_date : null, episode.recovery_index) : "—"}</td>
              <td className="num text-right"><ExactValue exact={episode.depth} kind="percent" label={`episode ${index + 1} depth`} signed /></td>
              <td className="num text-right">{episode.periods_peak_to_trough}</td>
              <td className="num text-right">{episode.periods_trough_to_recovery ?? "—"}</td>
              <td className="num text-right">{episode.recovered ? episode.periods_underwater : `≥ ${episode.periods_underwater}`}</td>
              <td>{episode.recovered ? <span className="pa-status" data-status="COMPLETE">Recovered</span> : <span className="pa-status" data-status="PARTIAL" title="Still underwater at the end of the data; the duration is a lower bound">Open</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AssumptionsForm({ action, hidden, current }: { action: string; hidden: Record<string, string>; current: PerformanceAssumptions | null }) {
  return (
    <form method="get" action={action} className="pa-form" data-testid="rolling-form" aria-label="Rolling analytics assumptions">
      {Object.entries(hidden).map(([name, value]) => <input key={name} type="hidden" name={name} value={value} />)}
      <label>Window (periods)
        <select name="pa_window" defaultValue={String(current?.window ?? 30)}>{PERFORMANCE_WINDOWS.map((value) => <option key={value} value={value}>{value}</option>)}</select>
      </label>
      <label>Periods per year
        <select name="pa_ppy" defaultValue={String(current?.periodsPerYear ?? 365)}>{PERFORMANCE_PERIODS_PER_YEAR.map((value) => <option key={value} value={value}>{value}</option>)}</select>
      </label>
      <label>Risk-free rate per period
        <input name="pa_rf" inputMode="decimal" defaultValue={current?.riskFree ?? "0"} pattern="0(\.[0-9]{1,18})?" aria-describedby="pa-rf-help" />
      </label>
      <button type="submit" className="pa-apply" data-testid="rolling-apply">{current ? "Update rolling analytics" : "Compute rolling analytics"}</button>
      <p id="pa-rf-help" className="m-0 w-full text-2xs text-fg-subtle">
        These are your assumptions, not evidence: nothing is pre-selected on the server. A rate of 0 means no risk-free return is assumed.
      </p>
    </form>
  );
}

/**
 * The Performance Analytics workspace. Every figure is the server's exact text from the pinned drawdown, rolling and
 * calendar modules; this component lays them out and never computes a financial value. Sections report their own
 * evidence state, and partial and unavailable results are visually distinct.
 */
export function PerformanceWorkspace({ view, assumptions, formAction, formHidden }: {
  view: PerformanceView; assumptions: PerformanceAssumptions | null; formAction: string; formHidden: Record<string, string>;
}) {
  const { drawdown, rolling, calendar, benchmark, time_mapping: mapping } = view;
  const summary = drawdown.summary ?? {};
  const windows = rolling.windows ?? [];
  const latest = windows.length ? windows[windows.length - 1] : null;
  const ytd = calendar.year_to_date;
  const assumptionText = rolling.assumptions
    ? `Window ${rolling.assumptions.window_length} periods, ${rolling.assumptions.periods_per_year} periods per year, risk-free ${rolling.assumptions.risk_free_per_period} per period (reader-supplied assumptions).` : "";
  return (
    <div data-testid="performance-workspace" className="grid gap-4">
      <div className="pa-status-row" data-testid="performance-status" role="group" aria-label="Analytics section states">
        <span>Time mapping <StatusChip status={mapping.state === "VERIFIED" ? "VERIFIED" : "UNAVAILABLE"} /></span>
        <span>Drawdown <StatusChip status={drawdown.state} /></span>
        <span>Rolling <StatusChip status={rolling.state} /></span>
        <span>Calendar <StatusChip status={calendar.state} /></span>
        <span>Benchmark <StatusChip status={benchmark.state} /></span>
      </div>
      {mapping.state !== "VERIFIED" ? (
        <StateNotice tone="warning" title="Calendar dates are not available for this experiment" role="note">
          {reasonText(text(mapping.reason))}. Bar-index drawdown analytics remain available; calendar and rolling analytics are not computed and no date is inferred.
        </StateNotice>
      ) : mapping.valuation_frequency ? null : (
        <StateNotice tone="warning" title="Bars are not proven to be a daily grid" role="note">{reasonText(text(mapping.frequency_reason))}. Calendar and rolling analytics are not computed.</StateNotice>
      )}

      {drawdown.state === "AVAILABLE" ? (
        <section aria-label="Drawdown episodes" className="grid gap-3" id="performance-drawdown">
          <h3 className="m-0 text-sm font-semibold text-fg">Drawdown episodes</h3>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" data-testid="drawdown-summary">
            <Metric label="Max drawdown" value={<ExactValue exact={text(summary.max_drawdown)} kind="percent" label="max drawdown" signed />} />
            <Metric label="Current drawdown" value={<ExactValue exact={text(summary.current_drawdown)} kind="percent" label="current drawdown" signed />} />
            <Metric label="Longest underwater" value={`${summary.longest_underwater_periods ?? "?"} periods`} />
            <Metric label="Time underwater" value={<ExactValue exact={text(summary.time_underwater_fraction)} kind="percent" label="time underwater" />} />
            <Metric label="Ulcer index" value={<ExactValue exact={text(summary.ulcer_index)} kind="percent" label="ulcer index" />} />
            <Metric label="Episodes" value={String(summary.episode_count ?? "?")} />
          </div>
          <EpisodeTable episodes={drawdown.episodes ?? []} dated={drawdown.dates === "RECOVERED_UTC_DATES"} />
          <p className="m-0 text-2xs text-fg-subtle">
            {drawdown.dates === "RECOVERED_UTC_DATES" ? "Dates are the recovered UTC dates of the sealed bars." : "Bar index only: no calendar date is recorded for this experiment's bars."}
            {" "}Reconciled to the equity view above within {text(drawdown.reconciliation?.tolerance) ?? "?"} (difference {text(drawdown.reconciliation?.difference) ?? "?"}).
          </p>
        </section>
      ) : (
        <StateNotice tone="warning" title="Drawdown analytics unavailable" role="note">{reasonText(drawdown.reason)}</StateNotice>
      )}

      <section aria-label="Rolling performance" className="grid gap-3" id="performance-rolling">
        <h3 className="m-0 text-sm font-semibold text-fg">Rolling performance</h3>
        <AssumptionsForm action={formAction} hidden={formHidden} current={assumptions} />
        {rolling.state === "AVAILABLE" && windows.length > 0 ? (
          <>
            <RollingChart windows={windows} assumptionsText={assumptionText} />
            {latest ? (
              <div className="grid grid-cols-2 gap-3 md:grid-cols-5" data-testid="rolling-latest">
                <Metric label="Sharpe (latest)" value={formatRatio(latest.metrics.sharpe) ?? "UNAVAILABLE"} hint={latest.reasons.sharpe ? reasonText(latest.reasons.sharpe) : undefined} />
                <Metric label="Sortino (latest)" value={formatRatio(latest.metrics.sortino) ?? "UNAVAILABLE"} hint={latest.reasons.sortino ? reasonText(latest.reasons.sortino) : undefined} />
                <Metric label="Volatility (ann.)" value={<ExactValue exact={latest.metrics.annualized_volatility} kind="percent" label="latest volatility" />} />
                <Metric label="Window return" value={<ExactValue exact={latest.metrics.total_return} kind="percent" label="latest window return" signed />} />
                <Metric label="Window drawdown" value={<ExactValue exact={latest.metrics.max_drawdown} kind="percent" label="latest window drawdown" signed />} />
              </div>
            ) : null}
          </>
        ) : (
          <StateNotice tone="neutral" title="Rolling analytics not computed" role="note" className="pa-unavailable">
            <span data-testid="rolling-reason">{reasonText(rolling.reason)}</span>
          </StateNotice>
        )}
      </section>

      <section aria-label="Calendar performance" className="grid gap-3" id="performance-calendar">
        <h3 className="m-0 text-sm font-semibold text-fg">Calendar performance</h3>
        {calendar.state === "AVAILABLE" ? (
          <>
            <CalendarHeatmap rows={calendar.heatmap ?? []} />
            <p className="m-0 text-2xs text-fg-subtle" data-testid="calendar-legend">
              <span className="pa-status" data-status="COMPLETE">Complete</span> every expected observation inside the evidence ·{" "}
              <span className="pa-status" data-status="PARTIAL">Partial</span> value of the observed periods only, reason shown ·{" "}
              <span className="pa-status" data-status="UNAVAILABLE">Unavailable</span> no value. Evidence covers {calendar.coverage_start} to {calendar.coverage_end}.
            </p>
            <div className="grid gap-4 lg:grid-cols-2">
              <BucketTable title="Quarterly" buckets={calendar.quarterly ?? []} testId="quarterly-table" />
              <BucketTable title="Annual and year to date" buckets={[...(calendar.annual ?? []), ...(ytd ? [{ ...ytd, label: ytd.label.startsWith("YTD") ? ytd.label : `YTD ${ytd.label}` }] : [])]} testId="annual-table" />
            </div>
          </>
        ) : (
          <StateNotice tone="neutral" title="Calendar analytics unavailable" role="note" className="pa-unavailable">
            <span data-testid="calendar-reason">{reasonText(calendar.reason)}</span>
          </StateNotice>
        )}
      </section>

      <section aria-label="Benchmark-relative metrics" className="grid gap-2" id="performance-benchmark">
        <h3 className="m-0 text-sm font-semibold text-fg">Benchmark-relative</h3>
        <StateNotice tone="neutral" title="Not available" role="note" className="pa-unavailable">
          <span data-testid="benchmark-reason">{reasonText(benchmark.reason)}. Alpha, beta, tracking error and capture ratios are not computed without aligned persisted benchmark observations.</span>
        </StateNotice>
      </section>

      <TechnicalDetails summary="Assumptions, definitions and evidence">
        <div className="grid gap-3">
          <ul className="m-0 list-disc pl-4 text-xs" data-testid="performance-assumptions">{view.assumptions.map((item) => <li key={item}>{item}</li>)}</ul>
          <div className="grid gap-1" data-testid="performance-definitions">
            {Object.entries(view.definitions).map(([id, definition]) => <Definition key={id} id={id} term={id.replaceAll("_", " ")}>{definition}</Definition>)}
          </div>
          <ul className="m-0 list-disc pl-4 text-xs">{view.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
          <dl className="num m-0 grid gap-1 text-2xs text-fg-subtle">
            <div>Evidence content hash {view.content_hash ?? "unavailable"}</div>
            <div>Time mapping hash {text(mapping.mapping_hash) ?? "unavailable"} ({text(mapping.method)})</div>
            <div>Calculation versions {[drawdown.calculation_version, rolling.calculation_version, calendar.calculation_version].filter(Boolean).join(" · ") || "unavailable"}</div>
            <div>Input quantum {text(view.evidence.input_quantum) ?? "?"}, largest quantization error {text(view.evidence.max_input_quantization_error) ?? "?"}</div>
          </dl>
          <p className="m-0 text-2xs"><Link href="#performance" className="text-accent-fg hover:underline">Back to the top of Performance analytics</Link></p>
        </div>
      </TechnicalDetails>
    </div>
  );
}
