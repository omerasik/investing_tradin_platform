import React from "react";
import { FlaskConical, SlidersHorizontal, TriangleAlert } from "lucide-react";
import { stateText, utc } from "../lib/data-access";
import {
  INDICATOR_OPTIONS, INDICATOR_QUERY_KEYS, MAX_MULTIPLIER, MAX_PERIOD, MIN_PERIOD, indicatorReason, indicatorTitle,
  type ChartIndicators, type IndicatorSelection,
} from "../lib/chart-indicators";
import { cn } from "../lib/cn";
import type { EvidenceResult } from "../operator-contracts";

const INPUT = "ui num h-7 rounded-md border border-line bg-surface px-1.5 text-xs text-fg";

/** A plain GET form: the selection lives in the address, works without script and is fully keyboard operable. */
export function IndicatorForm({ href, selection }: { href: string; selection: IndicatorSelection }) {
  const [action, query] = href.split("?");
  const hidden = [...new URLSearchParams(query)].filter(([name]) => !INDICATOR_QUERY_KEYS.has(name));
  const count = selection.selected.length;
  return (
    <details className="disclosure border-b border-line-subtle" open={count > 0} data-testid="indicator-controls">
      <summary className="flex cursor-pointer items-center gap-1.5 px-3 py-2 text-xs font-medium text-fg-muted hover:text-fg">
        <SlidersHorizontal aria-hidden="true" className="size-3.5" />
        Indicators <span className="text-fg-subtle">{count ? `(${count} selected)` : "(none selected)"}</span>
      </summary>
      <form method="get" action={action} aria-label="Chart indicators" className="flex flex-col gap-3 px-3 pb-3">
        {hidden.map(([name, value], index) => <input key={`${name}-${index}`} type="hidden" name={name} value={value} />)}
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
          {INDICATOR_OPTIONS.map((option) => (
            <fieldset key={option.kind} className="ui m-0 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 rounded-md border border-line-subtle bg-surface-inset px-2.5 py-2">
              <legend className="sr-only">{option.full}</legend>
              <label className="ui m-0 inline-flex min-h-7 cursor-pointer items-center gap-1.5 text-xs font-semibold text-fg" title={option.full}>
                <input type="checkbox" name="ind" value={option.kind} defaultChecked={selection.selected.includes(option.kind)} className="m-0 size-4 accent-[var(--accent-solid)]" />
                {option.label}
              </label>
              {option.fields.map((field) => (
                <label key={field.name} className="ui m-0 inline-flex items-center gap-1 text-2xs text-fg-subtle">
                  {field.label}
                  <input
                    className={cn(INPUT, "w-14")} name={field.name} defaultValue={selection.fields[field.name]} required
                    type="number" inputMode={field.name === "bb_k" ? "decimal" : "numeric"}
                    min={field.name === "bb_k" ? 0.01 : MIN_PERIOD} max={field.name === "bb_k" ? MAX_MULTIPLIER : MAX_PERIOD} step={field.name === "bb_k" ? 0.01 : 1}
                  />
                </label>
              ))}
              {option.fields.length === 0 ? <span className="text-2xs text-fg-subtle">session: UTC day, intraday only</span> : null}
            </fieldset>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button type="submit" className="ui inline-flex h-8 cursor-pointer items-center rounded-md border border-transparent bg-accent-solid px-3 text-xs font-semibold text-white hover:bg-accent-solid-hover">
            Apply indicators
          </button>
          <p className="ui m-0 text-2xs text-fg-subtle">
            Periods are your display choice ({MIN_PERIOD} to {MAX_PERIOD} candles). The numbers shown are common presets. Indicators describe past prices and are not buy or sell signals.
          </p>
        </div>
      </form>
    </details>
  );
}

export function IndicatorNotices({ notices, result }: { notices: string[]; result: EvidenceResult<ChartIndicators> | undefined }) {
  const messages = [...notices, ...(result && result.state !== "AVAILABLE" ? [`Indicators not shown. ${stateText(result)}`] : [])];
  if (messages.length === 0) return null;
  return (
    <ul role="status" data-testid="indicator-notices" className="ui m-0 mb-3 flex list-none flex-col gap-1 rounded-md border border-warning/35 bg-warning-soft px-3 py-2 text-xs text-fg-muted">
      {messages.map((message) => (
        <li key={message} className="flex items-start gap-2"><TriangleAlert aria-hidden="true" className="mt-0.5 size-3.5 shrink-0 text-warning-fg" />{message}</li>
      ))}
    </ul>
  );
}

/** Coverage per line, and exactly which candles and which version the values came from. */
export function IndicatorEvidence({ view, synthetic, evidenceLabel }: { view: ChartIndicators; synthetic: boolean; evidenceLabel: string }) {
  const { calculation } = view;
  return (
    <section aria-label="Indicator evidence" data-testid="indicator-evidence" data-synthetic={String(synthetic)} className="ui mt-3 min-w-0 rounded-md border border-line-subtle text-xs">
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line-subtle px-3 py-2">
        <h3 className="ui m-0 text-xs font-semibold text-fg">Indicator values in this view</h3>
        <span className={cn("inline-flex items-center gap-1 text-2xs font-semibold", synthetic ? "text-warning-fg" : "text-fg-subtle")}>
          {synthetic ? <FlaskConical aria-hidden="true" className="size-3.5" /> : null}
          {synthetic ? "Calculated from SYNTHETIC bars, not market data" : `Calculated from recorded bars (${evidenceLabel})`}
        </span>
      </header>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Indicator coverage table">
        <table className="wt">
          <thead><tr><th scope="col">Line</th><th scope="col" className="r">Candles with a value</th><th scope="col">Unavailable</th></tr></thead>
          <tbody>
            {view.indicators.flatMap((indicator) => indicator.lines.map((line) => {
              const missing = new Map<string, number>();
              for (const range of line.unavailable) missing.set(range.reason, (missing.get(range.reason) ?? 0) + range.candles);
              const total = [...missing.values()].reduce((sum, count) => sum + count, 0);
              return (
                <tr key={`${indicator.key}-${line.name}`} data-line={`${indicator.kind}.${line.name}`}>
                  <th scope="row">{indicatorTitle(indicator)}{indicator.lines.length > 1 ? ` ${line.name}` : ""}</th>
                  <td className="r">{line.values.length - total === 0 ? <strong className="text-warning-fg">UNAVAILABLE</strong> : `${(line.values.length - total).toLocaleString("en-US")} of ${line.values.length.toLocaleString("en-US")}`}</td>
                  <td className="min-w-64">{total === 0 ? "None" : [...missing].map(([reason, count]) => `${indicatorReason(reason)} (${count.toLocaleString("en-US")})`).join("; ")}</td>
                </tr>
              );
            }))}
          </tbody>
        </table>
      </div>
      <details className="disclosure border-t border-line-subtle">
        <summary className="cursor-pointer px-3 py-2 font-medium text-fg-muted">How these values were calculated</summary>
        <dl className="ui m-0 grid gap-x-4 gap-y-1.5 border-t border-line-subtle px-3 py-2 sm:grid-cols-[max-content_minmax(0,1fr)] [&_dd]:m-0 [&_dd]:break-words [&_dt]:text-fg-subtle">
          <dt>Method</dt><dd>{view.indicator_version}, {view.value_scale} decimals, {view.rounding}</dd>
          <dt>Dataset</dt><dd><code className="break-all">{view.series.dataset_version_id}</code> (claim ceiling {view.series.tier_ceiling})</dd>
          <dt>Bar frame</dt><dd><code className="break-all">{view.series.manifest_hash}</code></dd>
          <dt>Candles used</dt>
          <dd>{calculation.candles.toLocaleString("en-US")} from {utc(calculation.first_candle_open_at)} to {utc(calculation.last_candle_open_at)}, {calculation.starts_at_series_start ? "from the start of the series" : "after a cut lead-in: running averages start at the first of these"}</dd>
          <dt>Candles SHA-256</dt><dd><code className="break-all">{calculation.candles_sha256}</code></dd>
          <dt>Missing or partial</dt><dd>{calculation.gaps} gap(s), each restarting every indicator; {calculation.partial_candles_used} partial candle(s) used as recorded</dd>
          <dt>Session</dt><dd>{calculation.session === "UTC_DAY" ? "UTC day (24/7 market)" : calculation.session ?? "Unknown, so no VWAP"}</dd>
        </dl>
        <ul className="ui m-0 border-t border-line-subtle px-3 py-2 pl-7 text-fg-muted">
          {view.limitations.map((item) => <li key={item}>{item}</li>)}
        </ul>
      </details>
    </section>
  );
}
