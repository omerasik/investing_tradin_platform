import React from "react";
import { cn } from "../../lib/cn";
import { formatPercent, formatPrice, formatRatio, formatShare } from "../../lib/format-decimal";
import type { MarketsTest } from "../../lib/market-strategies";
import { EXIT_WORDS, ruleWords } from "../../lib/strategy-builder";
import { DataTable } from "../data-table";
import { StateNotice, TechnicalDetails } from "../ui/panel";
import { AccountChart } from "./account-chart";
import { Comparison, day, tone } from "./test-result";

const SIMPLE = "Equal parts";

function Luck({ test }: { test: MarketsTest }) {
  const { luck, other_days: days } = test; const pair = test.kind === "pair";
  if (!luck) return null;
  const wrong = pair ? "in a random order" : "with wrong scores";
  return (
    <section className="grid gap-3 border-t border-line-subtle p-4" aria-label="Skill or luck" data-testid="markets-luck">
      <h3 className="ui m-0 text-sm font-semibold text-fg">{pair ? "Does the ratio come back?" : "Does the ranking help?"}</h3>
      <p className="ui m-0 text-sm text-fg">
        {pair ? `In ${luck.runs} runs the same price moves of both markets came in a random order.` : `In ${luck.runs} runs every market got the scores of another market.`}{" "}
        {luck.as_good} of them did at least as well as your rules. {pair ? "A ratio that never comes back" : "A ranking without any skill"} gets this far in about {formatShare(luck.chance, 0)} of cases.
      </p>
      <p className="ui m-0 text-xs text-fg-muted">
        Sharpe ratio: yours {formatRatio(luck.sharpe) ?? "not defined"}, usually {formatRatio(luck.typical_sharpe) ?? "not defined"} {wrong}. Usual result {wrong}: {formatPercent(luck.typical_net_return)}.
      </p>
      {days.length > 1 ? (
        <DataTable caption="If the first decision had been later" className="mb-0" testId="markets-days">
          <thead><tr><th scope="col">First decision</th><th scope="col" className="!text-right">Result</th></tr></thead>
          <tbody>{days.map((item) => (
            <tr key={item.offset_bars} className={cn(item.own && "bg-surface-2")}>
              <td>{item.own ? "As tested" : `${item.offset_bars} ${item.offset_bars === 1 ? "candle" : "candles"} later`}</td>
              <td className={cn("num text-right", tone(item.net_return))}>{formatPercent(item.net_return)}</td>
            </tr>))}
          </tbody>
        </DataTable>
      ) : null}
    </section>
  );
}

/** The answer in the order of its importance: what to doubt, both parts next to equal parts, the account, luck, markets, trades, limits. */
export function MarketsResult({ test, synthetic }: { test: MarketsTest; synthetic: boolean }) {
  const { data } = test;
  const gates = ([["Buys only while", test.words.long], ["Sells short only while", test.words.short]] as const).filter(([, words]) => words);
  const notes = [...new Set(test.markets.flatMap((item) => item.notes.map((note) => `${item.name}: ${note}`)))];
  return (
    <div data-testid="markets-result">
      <div className="grid gap-3 px-4 py-4">
        {synthetic ? <StateNotice tone="warning" title="Generated prices">At least one of these markets has made-up prices. The result shows how the tool works and says nothing about a market.</StateNotice> : null}
        {gates.length ? <dl className="ui m-0 grid gap-1 text-sm">{gates.map(([label, words]) => <div key={label} className="flex flex-wrap gap-x-2"><dt className="text-fg-subtle">{label}</dt><dd className="m-0 text-fg">{ruleWords(String(words), {})}</dd></div>)}</dl> : null}
        <p className="ui m-0 text-xs text-fg-muted">
          First part: {day(data.build_from)} to {day(data.build_to)}.{data.check_from ? ` Check part: ${day(data.check_from)} to ${day(data.check_to)}.` : " No check part was kept."}
        </p>
        {test.notes.length ? (
          <StateNotice tone="warning" title="Before you trust this">
            <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4" data-testid="markets-notes">{test.notes.map((note) => <li key={note}>{note}</li>)}</ul>
          </StateNotice>
        ) : null}
      </div>
      <Comparison test={{ build: test.build, build_hold: test.build_simple, check: test.check, check_hold: test.check_simple }} other={SIMPLE} />
      <div className="p-4"><AccountChart key={test.strategy_hash + data.build_from} points={test.curve} other={SIMPLE} /></div>
      <Luck test={test} />
      <DataTable caption="Markets, first part" className="mb-0 rounded-none border-x-0 border-b-0" testId="markets-table">
        <thead><tr><th scope="col">Market</th><th scope="col">Prices from (UTC)</th><th scope="col" className="!text-right">Trades</th><th scope="col" className="!text-right">Gain or loss</th></tr></thead>
        <tbody>{test.markets.map((item) => (
          <tr key={item.series}><th scope="row" className="font-normal">{item.name}</th><td className="num">{day(item.from)}</td><td className="num text-right">{item.trades}</td><td className={cn("num text-right", tone(item.net))}>{formatPrice(item.net)}</td></tr>))}
        </tbody>
      </DataTable>
      {test.trades.length ? (
        <details className="disclosure border-t border-line-subtle">
          <summary className="px-4 py-3 text-sm font-medium text-fg-muted hover:text-fg">
            {test.trades.length < Number(test.build.trades) ? `Last ${test.trades.length} of ${test.build.trades} trades` : `All ${test.build.trades} trades`} of the first part
          </summary>
          <DataTable ariaLabel="Trades" className="mb-0 max-h-96 overflow-y-auto rounded-none border-x-0 border-b-0" testId="markets-trades">
            <thead><tr><th scope="col">Opened (UTC)</th><th scope="col">Market</th><th scope="col">Direction</th><th scope="col" className="!text-right">Candles</th><th scope="col" className="!text-right">Gain or loss</th><th scope="col">Closed by</th></tr></thead>
            <tbody>{[...test.trades].reverse().map((trade) => (
              <tr key={trade.market + trade.opened_at + trade.closed_at}>
                <td className="num">{day(trade.opened_at)}</td><td>{trade.market}</td><td>{trade.direction === "LONG" ? "Long" : "Short"}</td><td className="num text-right">{trade.candles}</td>
                <td className={cn("num text-right", tone(trade.net))}>{formatPrice(trade.net)}</td><td>{trade.exit_reason === "SIGNAL" ? "Next decision" : EXIT_WORDS[trade.exit_reason] ?? trade.exit_reason}</td>
              </tr>))}
            </tbody>
          </DataTable>
        </details>
      ) : null}
      <div className="grid gap-3 border-t border-line-subtle p-4">
        <ul className="ui m-0 flex list-disc flex-col gap-1 pl-4 text-xs text-fg-muted" data-testid="markets-limits">{[...notes, ...test.limitations].map((limit) => <li key={limit}>{limit}</li>)}</ul>
        <TechnicalDetails>
          <dl className="ui m-0 grid gap-1 break-all text-xs">
            {[["Strategy", test.strategy_hash], ["Largest positions, against the account", test.highest_exposure], ...test.markets.map((item) => [item.name, `${item.series} (${item.tier_ceiling})`])].map(([label, value]) => <div key={label}><dt className="inline text-fg-subtle">{label}: </dt><dd className="m-0 inline font-mono">{value}</dd></div>)}
          </dl>
        </TechnicalDetails>
      </div>
    </div>
  );
}
