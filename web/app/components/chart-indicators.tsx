import React from "react";
import { TriangleAlert } from "lucide-react";
import { unreadText, utc } from "../lib/data-access";
import {
  INDICATOR_OPTIONS, INDICATOR_QUERY_KEYS, MAX_MULTIPLIER, MAX_PERIOD, MIN_PERIOD, indicatorReason, indicatorTitle,
  type ChartIndicators, type IndicatorSelection,
} from "../lib/chart-indicators";
import { buttonClass } from "./ui/button";
import { Panel, TechnicalDetails } from "./ui/panel";
import type { EvidenceResult } from "../operator-contracts";

const INPUT = "ui num h-8 w-16 rounded-md border border-line bg-surface-inset px-2 text-sm text-fg";

/** A plain GET form: the selection lives in the address, works without script and is fully keyboard operable. */
export function IndicatorForm({ href, selection }: { href: string; selection: IndicatorSelection }) {
  const [action, query] = href.split("?");
  const hidden = [...new URLSearchParams(query)].filter(([name]) => !INDICATOR_QUERY_KEYS.has(name));
  return (
    <form method="get" action={action} aria-label="Chart indicators" className="ui m-0">
      {hidden.map(([name, value], index) => <input key={`${name}-${index}`} type="hidden" name={name} value={value} />)}
      <div>
        {INDICATOR_OPTIONS.map((option) => (
          <fieldset key={option.kind} className="ui m-0 flex min-w-0 flex-wrap items-center gap-x-4 gap-y-1.5 border-0 border-b border-solid border-line-subtle px-3 py-2 last:border-b-0">
            <legend className="sr-only">{option.full}</legend>
            <label className="ui m-0 flex min-w-0 flex-1 basis-64 cursor-pointer items-start gap-2.5">
              <input type="checkbox" name="ind" value={option.kind} aria-label={option.label} defaultChecked={selection.selected.includes(option.kind)} className="ui m-0 mt-0.5 size-4 shrink-0 accent-accent-solid" />
              <span className="min-w-0">
                <span className="block text-sm font-medium text-fg">{option.label}</span>
                <span className="block text-xs text-fg-subtle">{option.hint}</span>
              </span>
            </label>
            {option.fields.length ? (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 max-sm:pl-6">
                {option.fields.map((field) => (
                  <label key={field.name} className="ui m-0 inline-flex items-center gap-1.5 text-xs text-fg-muted">
                    {field.label}
                    <input
                      className={INPUT} name={field.name} defaultValue={selection.fields[field.name]} required
                      type="number" inputMode={field.name === "bb_k" ? "decimal" : "numeric"}
                      min={field.name === "bb_k" ? 0.01 : MIN_PERIOD} max={field.name === "bb_k" ? MAX_MULTIPLIER : MAX_PERIOD} step={field.name === "bb_k" ? 0.01 : 1}
                    />
                  </label>
                ))}
              </div>
            ) : null}
          </fieldset>
        ))}
      </div>
      <div className="sticky bottom-0 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line bg-surface px-3 py-2.5">
        <button type="submit" className={buttonClass({ variant: "primary" })}>Apply indicators</button>
        <p className="ui m-0 min-w-0 flex-1 basis-64 text-xs text-fg-subtle">
          Periods are counted in candles, {MIN_PERIOD} to {MAX_PERIOD}. Indicators describe past prices. They are not buy or sell signals.
        </p>
      </div>
    </form>
  );
}

export function IndicatorNotices({ notices, result }: { notices: string[]; result: EvidenceResult<ChartIndicators> | undefined }) {
  const messages = [...notices, ...(result && result.state !== "AVAILABLE" ? [`Indicators not shown. ${unreadText(result)}`] : [])];
  if (messages.length === 0) return null;
  return (
    <ul role="status" data-testid="indicator-notices" className="ui m-3 flex list-none flex-col gap-1 rounded-md bg-warning-soft px-3 py-2 text-sm text-fg-muted">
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
    <Panel title="Indicator values in this view" aria-label="Indicator evidence" data-testid="indicator-evidence" data-synthetic={String(synthetic)}
      description={synthetic ? "Calculated from SYNTHETIC bars, not market data." : `Calculated from recorded bars (${evidenceLabel}).`} bodyClassName="grid gap-2 p-3">
      <TechnicalDetails summary="Candles without a value">
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Indicator coverage table">
          <table className="wt">
            <thead><tr><th scope="col">Line</th><th scope="col" className="r">Candles with a value</th><th scope="col">Why others have none</th></tr></thead>
            <tbody>
              {view.indicators.flatMap((indicator) => indicator.lines.map((line) => {
                const missing = new Map<string, number>();
                for (const range of line.unavailable) missing.set(range.reason, (missing.get(range.reason) ?? 0) + range.candles);
                const total = [...missing.values()].reduce((sum, count) => sum + count, 0);
                return (
                  <tr key={`${indicator.key}-${line.name}`} data-line={`${indicator.kind}.${line.name}`}>
                    <th scope="row">{indicatorTitle(indicator)}{indicator.lines.length > 1 ? ` ${line.name}` : ""}</th>
                    <td className="r">{line.values.length - total === 0 ? <strong className="text-warning-fg">None</strong> : `${(line.values.length - total).toLocaleString("en-US")} of ${line.values.length.toLocaleString("en-US")}`}</td>
                    <td className="min-w-64">{total === 0 ? "Every candle has a value" : [...missing].map(([reason, count]) => `${indicatorReason(reason)} (${count.toLocaleString("en-US")})`).join("; ")}</td>
                  </tr>
                );
              }))}
            </tbody>
          </table>
        </div>
      </TechnicalDetails>
      <TechnicalDetails summary="How these values were calculated">
        <dl className="ui m-0 grid gap-x-4 gap-y-1.5 sm:grid-cols-[max-content_minmax(0,1fr)] [&_dd]:m-0 [&_dd]:break-words [&_dt]:text-fg-subtle">
          <dt>Method</dt><dd>{view.indicator_version}, {view.value_scale} decimals, {view.rounding}</dd>
          <dt>Dataset</dt><dd><code className="break-all">{view.series.dataset_version_id}</code> (claim ceiling {view.series.tier_ceiling})</dd>
          <dt>Bar frame</dt><dd><code className="break-all">{view.series.manifest_hash}</code></dd>
          <dt>Candles used</dt>
          <dd>{calculation.candles.toLocaleString("en-US")} from {utc(calculation.first_candle_open_at)} to {utc(calculation.last_candle_open_at)}, {calculation.starts_at_series_start ? "from the start of the series" : "after a cut lead-in: running averages start at the first of these"}</dd>
          <dt>Candles SHA-256</dt><dd><code className="break-all">{calculation.candles_sha256}</code></dd>
          <dt>Missing or partial</dt><dd>{calculation.gaps} gap(s), each restarting every indicator; {calculation.partial_candles_used} partial candle(s) used as recorded</dd>
          <dt>Session</dt><dd>{calculation.session === "UTC_DAY" ? "UTC day (24/7 market)" : calculation.session ?? "Unknown, so no VWAP"}</dd>
        </dl>
        <ul className="ui m-0 mt-3 grid list-disc gap-1 pl-4">
          {view.limitations.map((item) => <li key={item}>{item}</li>)}
        </ul>
      </TechnicalDetails>
    </Panel>
  );
}
