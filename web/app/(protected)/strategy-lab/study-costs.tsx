import React from "react";
import { Facts, RecordSection } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { unreadText, type StrategyLabBreakEvenDistribution } from "../../lib/data-access";
import type { EvidenceResult } from "../../operator-contracts";
import { evidenceMismatch, type StudyOnScreen } from "./evidence-consistency";
import { metricText } from "./metric-value";
import { EvidenceIdentity } from "./study-settings";
import { Reasons } from "./study-overview";

const METRIC = "break_even_bps_per_side";
const SLOT = 22;
const GAP = 4;
const PLOT_HEIGHT = 160;
const LABEL_SPACE = 20;

/**
 * How much trading may cost before the result before costs is gone. Bins, signs and counts come from the
 * server's Decimal calculation; the browser only turns a count into a bar height.
 */
export function CostLimitView({ study, result }: { study: StudyOnScreen; result: EvidenceResult<StrategyLabBreakEvenDistribution> | undefined }) {
  const distribution = result?.state === "AVAILABLE" ? result.value : undefined;
  const mismatch = distribution ? evidenceMismatch(distribution.evidence, study) : null;
  return (
    <RecordSection title="Cost limit" description="The most that each buy or sell may cost before the result is gone, in basis points (1 bps is 0.01% of the amount traded). It is not an estimate of real costs. No verified fees exist here to compare it with.">
      {!distribution ? <StateNotice title="The cost limits could not be read" tone="warning">{result ? unreadText(result) : null}</StateNotice>
        : mismatch ? <div data-evidence="MISMATCH"><StateNotice tone="warning" title="Not shown: it belongs to other data">{mismatch.charAt(0).toUpperCase()}{mismatch.slice(1)}.</StateNotice></div>
          : distribution.state !== "AVAILABLE" ? <StateNotice title="No cost limit is available"><Reasons codes={distribution.reasons} /></StateNotice>
            : <Distribution distribution={distribution} />}
    </RecordSection>
  );
}

function Distribution({ distribution }: { distribution: StrategyLabBreakEvenDistribution }) {
  const negative = distribution.bins.filter((bin) => bin.side === "NEGATIVE");
  const positive = distribution.bins.filter((bin) => bin.side === "POSITIVE");
  const slots: { key: string; count: number; kind: "negative" | "zero" | "positive" }[] = [
    ...negative.map((bin) => ({ key: `n${bin.lower}`, count: bin.count, kind: "negative" as const })),
    { key: "zero", count: distribution.zero, kind: "zero" as const },
    ...positive.map((bin) => ({ key: `p${bin.upper}`, count: bin.count, kind: "positive" as const })),
  ];
  const most = Math.max(1, ...slots.map((slot) => slot.count));
  const width = slots.length * (SLOT + GAP) + GAP;
  const height = PLOT_HEIGHT + LABEL_SPACE;
  const zeroAt = GAP + negative.length * (SLOT + GAP) + SLOT / 2;
  const stats = distribution.order_statistics;
  const limit = (value: string | undefined) => value === undefined ? null : <span title={`Stored value: ${value}`}>{metricText(METRIC, value)}</span>;
  const summary = `Cost limits of ${distribution.eligible_count} tested variants: ${distribution.negative} below zero, ${distribution.zero} at zero, ${distribution.positive} above zero, ${distribution.unavailable} without a value.`;
  return (
    <>
      <Facts items={[
        { label: "Gain before costs", value: `${distribution.positive} of ${distribution.eligible_count} variants` },
        { label: "Lose even without costs", value: `${distribution.negative} of ${distribution.eligible_count} variants` },
        { label: "No value recorded", value: distribution.unavailable },
        { label: "Lowest limit", value: limit(stats.min) },
        { label: "Middle limit", value: limit(stats.median) },
        { label: "Highest limit", value: limit(stats.max) },
      ]} />
      <figure className="ui m-0 my-4">
        {/* Drawn at its own size and scrolled when it is wider than the page, so the labels stay readable on a phone. */}
        <div className="scroll-thin overflow-x-auto" tabIndex={0} role="region" aria-label="Cost limit chart">
        <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img" aria-label={summary} className="block max-w-none">
          {slots.map((slot, index) => {
            const bar = slot.count === 0 ? 0 : Math.max(2, Math.round((slot.count * (PLOT_HEIGHT - 14)) / most));
            const x = GAP + index * (SLOT + GAP);
            return (
              <g key={slot.key}>
                <rect x={x} y={PLOT_HEIGHT - bar} width={SLOT} height={bar} className={`break-even-${slot.kind}`} />
                {slot.count ? <text x={x + SLOT / 2} y={PLOT_HEIGHT - bar - 3} textAnchor="middle" className="break-even-count">{slot.count}</text> : null}
              </g>
            );
          })}
          <line x1={0} x2={width} y1={PLOT_HEIGHT} y2={PLOT_HEIGHT} className="break-even-axis" />
          {negative.length ? <text x={GAP} y={PLOT_HEIGHT + 14} className="break-even-label">{metricText(METRIC, negative[0].lower)}</text> : null}
          <text x={zeroAt} y={PLOT_HEIGHT + 14} textAnchor="middle" className="break-even-label">0</text>
          {positive.length ? <text x={width - GAP} y={PLOT_HEIGHT + 14} textAnchor="end" className="break-even-label">{metricText(METRIC, positive[positive.length - 1].upper)}</text> : null}
        </svg>
        </div>
        <figcaption className="ui mt-1 text-xs text-fg-muted">
          Number of variants by cost limit.{negative.length && positive.length ? " The bars left and right of zero cover ranges of different width, so compare their counts, not their positions." : ""}
        </figcaption>
      </figure>
      <TechnicalDetails summary="Exact ranges" className="mb-2">
        <DataTable caption="Cost limit ranges in bps per side" ariaLabel="Cost limit ranges" className="mb-0">
          <thead><tr><th scope="col">Range</th><th scope="col" className="r">Variants</th></tr></thead>
          <tbody>
            {negative.map((bin) => <tr key={`n${bin.lower}`} data-side="NEGATIVE"><td className="num">{bin.lower} up to, not including, {bin.upper}</td><td className="r num">{bin.count}</td></tr>)}
            <tr data-side="ZERO"><td className="num">Exactly 0</td><td className="r num">{distribution.zero}</td></tr>
            {positive.map((bin) => <tr key={`p${bin.upper}`} data-side="POSITIVE"><td className="num">Above {bin.lower}, up to {bin.upper}</td><td className="r num">{bin.count}</td></tr>)}
            <tr data-side="UNAVAILABLE"><td>No value recorded</td><td className="r num">{distribution.unavailable}</td></tr>
          </tbody>
        </DataTable>
      </TechnicalDetails>
      <EvidenceIdentity evidence={distribution.evidence} notes={distribution.selection} />
    </>
  );
}
