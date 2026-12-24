import React from "react";
import { DataTable } from "../data-table";
import { Panel, TechnicalDetails } from "../ui/panel";
import { Term } from "../ui/tip";
import { formatPercent, formatRatio, formatShare, readableTimestamp, signOf } from "../../lib/format-decimal";
import { riskWords, type PortfolioRisk } from "../../lib/portfolio-performance";

const day = (value: string | null) => (value ? readableTimestamp(`${value}T00:00:00Z`)?.text ?? value : "");

/** The share of the value next to the share of the movement: two bars on one scale, the numbers beside them. */
function Bars({ row, widest }: { row: PortfolioRisk["rows"][number]; widest: number }) {
  const width = (value: string) => Math.min(100, (Math.max(0, Number(value)) / widest) * 100);
  return (
    <svg aria-hidden="true" className="block h-4 w-full min-w-24" viewBox="0 0 100 16" preserveAspectRatio="none">
      <rect x="0" y="1" height="6" width={width(row.weight)} className="fill-fg-subtle" />
      <rect x="0" y="9" height="6" width={width(row.part)} className="fill-accent" />
    </svg>
  );
}

/** What moved the portfolio of today in the last year of recorded prices. */
export function PortfolioRiskPanel({ risk }: { risk: PortfolioRisk }) {
  const widest = Math.max(1, ...risk.rows.map((row) => Number(row.part)));
  return (
    <Panel title="What drives the ups and downs" description="The holdings of the last recorded day on their prices of the past year. It describes the past and is no advice." data-testid="risk" bodyClassName="grid grid-cols-[minmax(0,1fr)] gap-4">
      {risk.problem || risk.volatility === null ? <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted" data-testid="risk-problem" title={risk.problem?.code}>{riskWords(risk)}</p> : (
        <>
          <div className="flex flex-wrap items-end gap-x-10 gap-y-4">
            <div data-testid="risk-volatility">
              <p className="ui m-0 text-sm text-fg-muted"><Term id="volatility" align="start">Volatility a year</Term></p>
              <p className="ui num m-0 mt-1 text-lg font-semibold text-fg" title={risk.volatility}>{formatShare(risk.volatility)}</p>
            </div>
            <div data-testid="risk-worst">
              <p className="ui m-0 text-sm text-fg-muted">Worst day</p>
              <p className="ui num m-0 mt-1 text-lg font-semibold text-fg" title={risk.worst_return ?? undefined}>{signOf(risk.worst_return) === "negative"
                ? <>{formatPercent(risk.worst_return)} <span className="text-xs font-normal text-fg-muted">{day(risk.worst_day)}</span></> : "No losing day"}</p>
            </div>
            {risk.closest ? (
              <div data-testid="risk-closest">
                <p className="ui m-0 text-sm text-fg-muted">Moved together most (<Term id="correlation">correlation</Term>)</p>
                <p className="ui m-0 mt-1 text-lg font-semibold text-fg" title={risk.closest.correlation}>{risk.closest.symbols.join(" and ")} <span className="num text-sm font-normal text-fg-muted">{formatRatio(risk.closest.correlation)}</span></p>
              </div>
            ) : null}
          </div>
          <DataTable caption="Share of the value and part of the ups and downs of each holding" captionHidden testId="risk-table" className="mb-0">
            <thead><tr>
              <th scope="col">Holding</th><th scope="col" className="!text-right"><span className="mr-1.5 inline-block size-2 rounded-sm bg-fg-subtle" aria-hidden="true" />Share of the value</th>
              <th scope="col" className="!text-right"><span className="mr-1.5 inline-block size-2 rounded-sm bg-accent" aria-hidden="true" /><Term id="risk-part" align="end">Part of the ups and downs</Term></th>
              <th scope="col" className="w-1/4"><span className="sr-only">Compared</span></th><th scope="col" className="!text-right">Its own volatility a year</th>
            </tr></thead>
            <tbody>
              {risk.rows.map((row) => (
                <tr key={row.symbol ?? ""}>
                  <th scope="row" className="font-semibold">{row.symbol ?? "Cash"}</th>
                  <td className="num text-right" title={row.weight}>{formatShare(row.weight)}</td>
                  <td className="num text-right" title={row.part}>{formatShare(row.part)}</td>
                  <td><Bars row={row} widest={widest} /></td>
                  <td className="num text-right" title={row.volatility}>{formatShare(row.volatility)}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <TechnicalDetails summary="How this is worked out">
            <ul className="m-0 flex list-disc flex-col gap-1 pl-4">
              <li>{risk.sessions} daily returns from {day(risk.first)} to {day(risk.last)}, dividends included.{risk.left_out ? ` ${risk.left_out === 1 ? "One is" : `${risk.left_out} are`} left out, because a price is missing.` : ""}</li>
              <li>The shares are those of the last day, for the whole period. Your real portfolio was a different one, so this is not its past.</li>
              <li>The parts add up to the whole. They belong to these prices only: volatility and correlation change, and a year without a crisis looks calmer than the next one may be.</li>
            </ul>
          </TechnicalDetails>
        </>
      )}
    </Panel>
  );
}
