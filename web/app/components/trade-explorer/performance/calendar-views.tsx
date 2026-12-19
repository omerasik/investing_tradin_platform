import React from "react";
import { ExactValue } from "../exact-value";
import { heatBin, MONTH_LABELS, reasonText, type Bucket } from "../../../lib/performance-analytics";

export function StatusChip({ status }: { status: Bucket["status"] | "AVAILABLE" | "UNAVAILABLE" | "VERIFIED" }) {
  const label = status === "COMPLETE" ? "Complete" : status === "PARTIAL" ? "Partial" : status === "VERIFIED" ? "Verified" : status === "AVAILABLE" ? "Available" : "Unavailable";
  return <span className="pa-status" data-status={status}>{label}</span>;
}

/** Year x month grid of the server's monthly buckets. Status is shown by text/shape as well as colour. */
export function CalendarHeatmap({ rows }: { rows: { year: number; cells: (Bucket | null)[] }[] }) {
  return (
    <div className="pa-heat-scroll" tabIndex={0} role="region" aria-label="Monthly returns heatmap, scrollable">
      <table className="pa-heat" data-testid="calendar-heatmap">
        <caption className="sr-only">Monthly returns by year. Partial months are marked and unavailable months have no value.</caption>
        <thead>
          <tr><th scope="col">Year</th>{MONTH_LABELS.map((month) => <th scope="col" key={month}>{month}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.year}>
              <th scope="row">{row.year}</th>
              {row.cells.map((cell, index) => {
                if (cell === null) return <td key={index} className="pa-cell" data-status="OUTSIDE" aria-label={`${MONTH_LABELS[index]} ${row.year}: outside the evidence`}><span aria-hidden="true">·</span></td>;
                const sign = cell.value === null ? "none" : cell.value.startsWith("-") && !/^-0(\.0+)?$/.test(cell.value) ? "neg" : "pos";
                const bin = heatBin(cell.value);
                const why = cell.reasons.map(reasonText).join("; ");
                return (
                  <td key={index} className="pa-cell" data-status={cell.status} data-sign={sign} data-bin={bin ?? undefined}
                    data-testid={`heat-${row.year}-${index + 1}`}
                    title={`${cell.label}: ${cell.status}${why ? ` — ${why}` : ""}${cell.value ? ` — exact ${cell.value}` : ""}`}>
                    {cell.value === null ? <span className="pa-na">n/a</span> : <ExactValue exact={cell.value} kind="percent" label={`${cell.label} return`} signed />}
                    {cell.status === "PARTIAL" ? <span className="pa-flag" aria-label={`partial: ${why}`}>◐ partial</span> : null}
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

/** Quarterly, annual or year-to-date rows: value, status and the reasons it is not complete. */
export function BucketTable({ title, buckets, testId }: { title: string; buckets: Bucket[]; testId: string }) {
  return (
    <div className="min-w-0">
      <h4 className="m-0 mb-1 text-xs font-semibold text-fg">{title}</h4>
      <div className="overflow-x-auto">
        <table className="data-table pa-table" data-testid={testId}>
          <caption className="sr-only">{title}</caption>
          <thead><tr><th scope="col">Period</th><th scope="col" className="text-right">Return</th><th scope="col">Status</th><th scope="col" className="text-right">Observed</th><th scope="col">Why not complete</th></tr></thead>
          <tbody>
            {buckets.map((bucket) => (
              <tr key={`${bucket.kind}-${bucket.label}`} data-status={bucket.status}>
                <th scope="row">{bucket.label}</th>
                <td className="num text-right">{bucket.value === null ? <span className="xv-missing">UNAVAILABLE</span> : <ExactValue exact={bucket.value} kind="percent" label={`${bucket.label} return`} signed />}</td>
                <td><StatusChip status={bucket.status} /></td>
                <td className="num text-right">{bucket.observed_periods}{bucket.missing_periods > 0 ? ` (+${bucket.missing_periods} missing)` : ""}</td>
                <td className="text-2xs text-fg-subtle">{bucket.reasons.length ? bucket.reasons.map(reasonText).join("; ") : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
