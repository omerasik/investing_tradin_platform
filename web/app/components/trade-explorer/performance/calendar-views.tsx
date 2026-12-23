import React from "react";
import { Missing } from "../../browse";
import { DataTable } from "../../data-table";
import { StatusPill } from "../../ui/badge";
import { ExactValue } from "../exact-value";
import { heatBin, MONTH_LABELS, reasonText, type Bucket } from "../../../lib/performance-analytics";

const STATUS_WORD: Record<Bucket["status"], string> = { COMPLETE: "Complete", PARTIAL: "Partial", UNAVAILABLE: "Unavailable" };

/** Year x month grid of the server's monthly buckets. Status is shown by text and outline as well as colour. */
export function CalendarHeatmap({ rows }: { rows: { year: number; cells: (Bucket | null)[] }[] }) {
  return (
    <div className="scroll-thin relative overflow-x-auto" tabIndex={0} role="region" aria-label="Monthly returns, scrollable">
      <table className="ui pa-heat" data-testid="calendar-heatmap">
        <caption className="sr-only">Monthly returns by year. Partial months are marked and unavailable months have no value.</caption>
        <thead>
          <tr><th scope="col">Year</th>{MONTH_LABELS.map((month) => <th scope="col" key={month}>{month}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.year}>
              <th scope="row">{row.year}</th>
              {row.cells.map((cell, index) => {
                if (cell === null) return <td key={index} className="pa-cell" data-status="OUTSIDE"><span className="sr-only">{MONTH_LABELS[index]} {row.year}: outside the test</span></td>;
                const sign = cell.value === null ? "none" : cell.value.startsWith("-") && !/^-0(\.0+)?$/.test(cell.value) ? "neg" : "pos";
                const why = cell.reasons.map(reasonText).join("; ");
                return (
                  <td key={index} className="pa-cell" data-status={cell.status} data-sign={sign} data-bin={heatBin(cell.value) ?? undefined}
                    data-testid={`heat-${row.year}-${index + 1}`}
                    title={`${cell.label}: ${STATUS_WORD[cell.status].toLowerCase()}${why ? ` (${why})` : ""}${cell.value ? `, exact ${cell.value}` : ""}`}>
                    {cell.value === null ? <Missing>No value</Missing> : <ExactValue exact={cell.value} kind="percent" label={`${cell.label} return`} signed />}
                    {cell.status === "PARTIAL" ? <span className="pa-flag">partial<span className="sr-only">: {why}</span></span> : null}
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
    <DataTable caption={title} ariaLabel={title} testId={testId} className="mb-0">
      <thead><tr><th scope="col">Period</th><th scope="col" className="r">Return</th><th scope="col" className="r">Days with data</th><th scope="col">Complete?</th></tr></thead>
      <tbody>
        {buckets.map((bucket) => (
          <tr key={`${bucket.kind}-${bucket.label}`} data-status={bucket.status}>
            <th scope="row">{bucket.label}</th>
            <td className="r num"><ExactValue exact={bucket.value} kind="percent" label={`${bucket.label} return`} signed /></td>
            <td className="r num">{bucket.observed_periods}{bucket.missing_periods > 0 ? `, ${bucket.missing_periods} missing` : ""}</td>
            <td>
              <StatusPill status={bucket.status} label={STATUS_WORD[bucket.status]} tone={bucket.status === "COMPLETE" ? "positive" : bucket.status === "PARTIAL" ? "warning" : "neutral"} />
              {bucket.reasons.length ? <span className="block text-xs text-fg-muted" title={bucket.reasons.join(", ")}>{bucket.reasons.map(reasonText).join("; ")}</span> : null}
            </td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}
