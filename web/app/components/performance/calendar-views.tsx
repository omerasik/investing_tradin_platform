import React from "react";
import { formatPercent } from "../../lib/format-decimal";
import { MONTHS, heatStep, reasonText, type Bucket, type CalendarSection } from "../../lib/performance-analytics";
import { DataTable } from "../data-table";
import { ExactValuesDetails } from "../trade-explorer/exact-value";
import { SectionBadge } from "./parts";

const cellText = (bucket: Bucket | null): string => (bucket === null ? "" : bucket.value === null ? "n/a" : formatPercent(bucket.value, 1) ?? "n/a");
const cellLabel = (bucket: Bucket): string =>
  `${bucket.label}: ${bucket.value === null ? "unavailable" : formatPercent(bucket.value, 2)}, ${bucket.status.toLowerCase()}, ${bucket.observed_periods} observed period(s), ${bucket.missing_periods} missing${bucket.reasons.length ? `, ${bucket.reasons.map(reasonText).join("; ")}` : ""}`;

/** Year × month grid of the monthly buckets. Colour is secondary: every cell carries its value, status and reasons as text. */
export function MonthlyHeatmap({ calendar }: { calendar: CalendarSection }) {
  const rows = calendar.heatmap ?? [];
  return (
    <div className="data-table-region table-scroll scroll-thin ui rounded-md border border-line bg-surface p-2" tabIndex={0} role="region" aria-label="Monthly return heat map" data-testid="monthly-heatmap">
      <table className="perf-heat">
        <caption className="sr-only">Monthly returns by year; dashed outline marks a partial month, n/a an unavailable month.</caption>
        <thead>
          <tr><th scope="col">Year</th>{MONTHS.map((m) => <th key={m} scope="col">{m}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.year}>
              <th scope="row" className="num">{row.year}</th>
              {row.cells.map((cell, index) => {
                const { sign, step } = heatStep(cell?.value ?? null);
                return (
                  <td key={index} data-status={cell?.status} data-sign={sign ?? undefined} data-step={step || undefined}
                    data-empty={cell === null ? "true" : undefined} data-exact={cell?.value ?? undefined}
                    title={cell ? `${cellLabel(cell)}${cell.value ? ` — exact ${cell.value}` : ""}` : "Outside the evidence's coverage"}
                    aria-label={cell ? cellLabel(cell) : `${MONTHS[index]} ${row.year}: outside coverage`}>
                    {cell === null ? "–" : cellText(cell)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One period table: label, return, status and the observation counts behind it. */
export function PeriodTable({ caption, buckets, kind }: { caption: string; buckets: Bucket[]; kind: string }) {
  return (
    <div data-testid={`period-table-${kind}`} className="min-w-0">
      <DataTable caption={caption} ariaLabel={caption}>
        <thead>
          <tr>
            <th scope="col">{kind === "ytd" ? "As of" : "Period"}</th>
            <th scope="col" className="r">Return</th>
            <th scope="col">Status</th>
            <th scope="col" className="r">Observed</th>
            <th scope="col" className="r">Missing</th>
            <th scope="col">Why not complete</th>
          </tr>
        </thead>
        <tbody>
          {buckets.map((b) => (
            <tr key={`${b.kind}-${b.label}`} data-status={b.status}>
              <th scope="row" className="num">{b.label}</th>
              <td className="r num" data-exact={b.value ?? undefined} title={b.value ? `Exact: ${b.value}` : undefined}>{b.value === null ? "n/a" : formatPercent(b.value)}</td>
              <td><SectionBadge state={b.status} /></td>
              <td className="r num">{b.observed_periods}</td>
              <td className="r num">{b.missing_periods}</td>
              <td>{b.reasons.length ? b.reasons.map(reasonText).join("; ") : ""}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <ExactValuesDetails summary={`Exact canonical values — ${caption.toLowerCase()}`}
        items={buckets.map((b) => ({ key: `${b.kind}-${b.label}`, label: b.label, exact: b.value }))} />
    </div>
  );
}
