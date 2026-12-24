"use client";

import React from "react";
import { cn } from "../../lib/cn";
import { formatCompactAmount, formatPercent, formatPrice, formatRatio, formatShare, readableTimestamp, signOf } from "../../lib/format-decimal";
import { EXIT_WORDS, ruleWords, type Measures, type StrategyTest } from "../../lib/strategy-builder";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { StateNotice, TechnicalDetails } from "../ui/panel";
import { AccountChart } from "./account-chart";

export const text = (value: string | number | null | undefined): string | null => (value === null || value === undefined ? null : String(value));
export const day = (value: string | null) => readableTimestamp(value)?.text ?? "";
export const tone = (value: string | null) => ({ positive: "text-positive-fg", negative: "text-negative-fg", zero: "" })[signOf(value) ?? "zero"];

const ROWS: readonly [string, string, (value: string | null) => string | null][] = [
  ["Result after costs", "net_return", formatPercent],
  ["Per year", "yearly_return", formatPercent],
  ["Deepest fall", "max_drawdown", formatShare],
  ["Sharpe ratio", "sharpe", formatRatio],
  ["Trades", "trades", (value) => value],
  ["Trades with a gain", "win_rate", formatShare],
  ["Gains against losses", "profit_factor", formatRatio],
  ["Paid in trading costs", "trading_cost", formatCompactAmount],
  ["Time in the market", "time_in_market", formatShare],
];

/** The rules of one version in words. */
export function RuleList({ words, chosen }: Pick<StrategyTest, "words" | "chosen">) {
  const rules = ([["Buy when", "long_entry"], ["Sell when", "long_exit"], ["Sell short when", "short_entry"], ["Buy back when", "short_exit"]] as const).filter(([, slot]) => words[slot] !== "never");
  return (
    <dl className="ui m-0 grid gap-1 text-sm">
      {rules.map(([label, slot]) => <div key={slot} className="flex flex-wrap gap-x-2"><dt className="text-fg-subtle">{label}</dt><dd className="m-0 text-fg">{ruleWords(words[slot], chosen)}</dd></div>)}
    </dl>
  );
}

export function Comparison({ test, other = "Buy and hold" }: { test: Pick<StrategyTest, "build" | "build_hold" | "check" | "check_hold">; other?: string }) {
  const columns: [string, Measures][] = [["Your rules", test.build], [other, test.build_hold]];
  if (test.check && test.check_hold) columns.push(["Your rules", test.check], [other, test.check_hold]);
  return (
    <DataTable ariaLabel={`Results next to ${other.toLowerCase()}`} className="mb-0 rounded-none border-x-0" testId="builder-comparison">
      <thead>
        <tr><td /><th scope="colgroup" colSpan={2} className="!text-right">First part</th>{test.check ? <th scope="colgroup" colSpan={2} className="!text-right">Check part</th> : null}</tr>
        <tr><th scope="col">After costs</th>{columns.map(([label], i) => <th key={i} scope="col" className="!text-right">{label}</th>)}</tr>
      </thead>
      <tbody>
        {ROWS.map(([label, key, format]) => (
          <tr key={key}>
            <th scope="row" className="font-normal">{label}</th>
            {columns.map(([, values], i) => <td key={i} className={cn("num text-right", key === "net_return" && tone(text(values[key])))}>{format(text(values[key])) ?? <span className="text-fg-subtle">Not defined</span>}</td>)}
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

function Versions({ test, words, busy, onChoose }: { test: StrategyTest; words: Record<string, string>; busy: boolean; onChoose: (point: Record<string, string>) => void }) {
  const names = Object.keys(test.versions[0].point);
  const chosen = JSON.stringify(test.chosen);
  return (
    <DataTable caption={`All ${test.versions.length} versions, first part`} className="mb-0 rounded-none border-x-0 border-b-0" testId="builder-versions">
      <thead><tr>{names.map((name) => <th key={name} scope="col">{words[name] ?? name}</th>)}{["Result", "Worst fall", "Sharpe", "Trades"].map((label) => <th key={label} scope="col" className="!text-right">{label}</th>)}<th scope="col"><span className="sr-only">Show</span></th></tr></thead>
      <tbody>
        {test.versions.map((row) => {
          const shown = JSON.stringify(row.point) === chosen;
          return (
            <tr key={JSON.stringify(row.point)} className={cn(shown && "bg-surface-2")}>
              {names.map((name) => <td key={name} className="num">{row.point[name]}</td>)}
              <td className={cn("num text-right", tone(row.net_return))}>{formatPercent(row.net_return)}</td>
              <td className="num text-right">{formatShare(row.max_drawdown)}</td>
              <td className="num text-right">{formatRatio(row.sharpe) ?? "Not defined"}</td>
              <td className="num text-right">{row.trades}</td>
              <td className="text-right">{shown ? <span className="text-xs text-fg-muted">Shown</span> : <Button size="xs" disabled={busy} onClick={() => onChoose(row.point)} aria-label={`Show ${names.map((name) => row.point[name]).join(", ")}`}>Show</Button>}</td>
            </tr>
          );
        })}
      </tbody>
    </DataTable>
  );
}

/** The answer in the order of its importance: what to doubt, both parts next to buy and hold, the account, versions, trades, limits. */
export function TestResult({ test, words, synthetic, busy, onChoose }: {
  test: StrategyTest; words: Record<string, string>; synthetic: boolean; busy: boolean; onChoose: (point: Record<string, string>) => void;
}) {
  const { data } = test;
  return (
    <div data-testid="builder-result">
      <div className="grid gap-3 px-4 py-4">
        {synthetic ? <StateNotice tone="warning" title="Generated prices">These prices are made up. The result shows how the tool works and says nothing about a market.</StateNotice> : null}
        <RuleList words={test.words} chosen={test.chosen} />
        <p className="ui m-0 text-xs text-fg-muted">
          First part: {day(data.build_from)} to {day(data.build_to)}.{data.check_from ? ` Check part: ${day(data.check_from)} to ${day(data.check_to)}.` : " No check part was kept."}
          {data.gaps > 0 ? ` ${data.gaps} ${data.gaps === 1 ? "gap" : "gaps"} in the data: positions are closed before a gap.` : ""}
        </p>
        {test.notes.length ? (
          <StateNotice tone="warning" title="Before you trust this">
            <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4" data-testid="builder-notes">{test.notes.map((note) => <li key={note}>{note}</li>)}</ul>
          </StateNotice>
        ) : null}
      </div>
      <Comparison test={test} />
      <div className="p-4"><AccountChart key={test.variant_hash + data.build_from} points={test.curve} /></div>
      {test.versions.length > 1 ? <Versions test={test} words={words} busy={busy} onChoose={onChoose} /> : null}
      {test.trades.length ? (
        <details className="disclosure border-t border-line-subtle">
          <summary className="px-4 py-3 text-sm font-medium text-fg-muted hover:text-fg">
            {test.trades.length < Number(test.build.trades) ? `Last ${test.trades.length} of ${test.build.trades} trades` : `All ${test.build.trades} trades`} of the first part
          </summary>
          <p className="ui m-0 px-4 pb-3 text-xs text-fg-muted">Closed by: {Object.entries(test.exits).map(([reason, count]) => `${EXIT_WORDS[reason] ?? reason} ${count}`).join(", ")}.</p>
          <DataTable ariaLabel="Trades" className="mb-0 max-h-96 overflow-y-auto rounded-none border-x-0 border-b-0" testId="builder-trades">
            <thead><tr><th scope="col">Opened (UTC)</th><th scope="col">Direction</th><th scope="col" className="!text-right">Price in</th><th scope="col" className="!text-right">Price out</th><th scope="col" className="!text-right">Candles</th><th scope="col" className="!text-right">Gain or loss</th><th scope="col">Closed by</th></tr></thead>
            <tbody>
              {[...test.trades].reverse().map((trade) => (
                <tr key={trade.opened_at + trade.closed_at}>
                  <td className="num">{day(trade.opened_at)}</td><td>{trade.direction === "LONG" ? "Long" : "Short"}</td>
                  <td className="num text-right">{formatPrice(trade.entry_price)}</td><td className="num text-right">{formatPrice(trade.exit_price)}</td>
                  <td className="num text-right">{trade.candles}</td><td className={cn("num text-right", tone(trade.net))}>{formatPrice(trade.net)}</td><td>{EXIT_WORDS[trade.exit_reason] ?? trade.exit_reason}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </details>
      ) : null}
      <div className="grid gap-3 border-t border-line-subtle p-4">
        <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 text-xs text-fg-muted">{test.limitations.map((limit) => <li key={limit}>{limit}</li>)}</ul>
        <TechnicalDetails>
          <dl className="ui m-0 grid gap-1 break-all text-xs">
            {[["Strategy", test.strategy_hash], ["Version", test.variant_hash], ["Candles", data.candles_sha256], ["Evidence ceiling", data.tier_ceiling]].map(([label, value]) => <div key={label}><dt className="inline text-fg-subtle">{label}: </dt><dd className="m-0 inline font-mono">{value}</dd></div>)}
          </dl>
        </TechnicalDetails>
      </div>
    </div>
  );
}
