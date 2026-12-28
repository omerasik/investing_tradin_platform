import React from "react";
import Link from "next/link";
import {
  CLASS_LABELS, MISSING_LABELS, VERDICT_LABELS, figure, percent, resultHref, share, type ResultView, type Strategy,
} from "../../lib/research-results";
import { formatPrice, readableTimestamp } from "../../lib/format-decimal";
import { DataTable } from "../data-table";
import { AccountChart } from "../strategy-builder/account-chart";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { ResearchLimits } from "./limits";

const Missing = () => <span className="text-fg-subtle">Not recorded</span>;
const at = (value: string) => readableTimestamp(value)?.text ?? value;
const SHOWN_TRADES = 200;

function points(strategy: Strategy) {
  return strategy.curve.map((row) => {
    const other = row[row.length - 1];
    return { at: `${row[0]}T00:00:00Z`, strategy: Number(row[1]).toFixed(4), hold: row.length > 2 && other !== null ? Number(other).toFixed(4) : null };
  }) as unknown as Parameters<typeof AccountChart>[0]["points"];
}

function Figures({ strategy }: { strategy: Strategy }) {
  const m = strategy.metrics;
  const items: [string, string | number | null][] = [
    ["Total return", percent(m.net_return)], ["Yearly return", percent(m.yearly_return)], ["Deepest fall", share(m.max_drawdown)], ["Sharpe ratio", figure(m.sharpe)],
    ["Sortino ratio", figure(m.sortino)], ["Win rate", share(m.win_rate)], ["Trades", m.trades], ["Trading costs", figure(m.trading_cost, 4)],
    ["Funding paid", figure(m.funding, 4)], ["Liquidations", m.liquidations], ["Lowest margin ratio", figure(m.lowest_margin_ratio, 4)],
    ["With higher costs", percent(m.with_higher_costs)], ["Chance of luck", share(m.p_value)],
  ];
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4" data-testid="result-figures">
      {items.map(([label, value]) => <Metric key={label} label={label} value={value ?? <Missing />} hint={label === "Yearly return" && strategy.yearly_is_calculated ? "Calculated from the total return" : undefined} />)}
    </div>
  );
}

function StrategyView({ strategy, unit }: { strategy: Strategy; unit: string }) {
  const trades = strategy.trades;
  return (
    <div className="grid gap-4">
      <Panel title={<span translate="no">{strategy.name}</span>} description={strategy.explanation ?? "No explanation was recorded."}>
        <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Metric label="Markets" value={strategy.asset ?? <Missing />} />
          <Metric label="Candle length" value={strategy.timeframe ?? <Missing />} />
          <Metric label="Time" value={strategy.from && strategy.to ? <span translate="no">{strategy.from} – {strategy.to}</span> : <Missing />} />
          <Metric label="Verdict" value={strategy.verdict ? VERDICT_LABELS[strategy.verdict] ?? strategy.verdict : <Missing />} />
        </div>
        <Figures strategy={strategy} />
        {strategy.reasons.length ? <p className="ui m-0 mt-3 text-sm text-fg-muted" data-testid="result-reasons">Why it was rejected: {strategy.reasons.map((reason) => reason.replaceAll("_", " ").toLowerCase()).join(", ")}.</p> : null}
      </Panel>
      {strategy.curve.length > 1 ? (
        <Panel title="Account value" description={`Value for each unit of starting money, ${unit}.`}>
          <AccountChart points={points(strategy)} own="The strategy" other={strategy.benchmarks.some((item) => item.name === "The fund") ? "The fund" : "Buy and hold"} note="Value at the last close of each day. Falls inside a day are not visible." />
        </Panel>
      ) : <StateNotice title="No equity curve was recorded">The report holds no values over time, so none is drawn.</StateNotice>}
      {strategy.benchmarks.length ? (
        <Panel title="Compared with" bodyClassName="p-0">
          <DataTable caption="Comparisons" captionHidden testId="benchmarks" className="mb-0 rounded-none border-0">
            <thead><tr><th scope="col">Comparison</th><th scope="col">Market</th><th scope="col" className="!text-right">Total return</th><th scope="col" className="!text-right">Deepest fall</th></tr></thead>
            <tbody>{strategy.benchmarks.map((item) => <tr key={`${item.name}:${item.market}`}><th scope="row" className="whitespace-normal">{item.name}</th><td>{item.market ?? <span className="text-fg-subtle">All</span>}</td><td className="num text-right">{percent(item.net_return) ?? <Missing />}</td><td className="num text-right">{share(item.max_drawdown) ?? <Missing />}</td></tr>)}</tbody>
          </DataTable>
        </Panel>
      ) : null}
      {strategy.markets.length > 1 ? (
        <Panel title="Market by market" bodyClassName="p-0">
          <DataTable caption="Market by market" captionHidden testId="result-markets" className="mb-0 rounded-none border-0">
            <thead><tr><th scope="col">Market</th><th scope="col" className="!text-right">Total return</th><th scope="col" className="!text-right">Deepest fall</th><th scope="col" className="!text-right">Trades</th></tr></thead>
            <tbody>{strategy.markets.map((item) => <tr key={item.asset}><th scope="row">{item.asset}</th><td className="num text-right">{percent(item.net_return) ?? <Missing />}</td><td className="num text-right">{share(item.max_drawdown) ?? <Missing />}</td><td className="num text-right">{item.trades ?? <Missing />}</td></tr>)}</tbody>
          </DataTable>
        </Panel>
      ) : null}
      {strategy.monthly.length ? (
        <TechnicalDetails summary="Month by month">
          <DataTable caption="Month by month" captionHidden testId="monthly" className="mb-0">
            <thead><tr><th scope="col">Month</th><th scope="col" className="!text-right">Return</th></tr></thead>
            <tbody>{strategy.monthly.map(([month, value]) => <tr key={month}><th scope="row" translate="no">{month}</th><td className="num text-right">{value === null ? <Missing /> : percent(Number(value))}</td></tr>)}</tbody>
          </DataTable>
        </TechnicalDetails>
      ) : null}
      {trades === null ? <StateNotice title="Single trades were not recorded">The report gives totals only.</StateNotice> : (
        <TechnicalDetails summary={`Single trades (${trades.length})`}>
          {trades.length > SHOWN_TRADES ? <p className="ui m-0 mb-2 text-xs">The first {SHOWN_TRADES} are shown.</p> : null}
          <DataTable caption="Single trades" captionHidden testId="result-trades" className="mb-0">
            <thead><tr><th scope="col">Direction</th><th scope="col">Opened (UTC)</th><th scope="col">Closed (UTC)</th><th scope="col" className="!text-right">Entry</th><th scope="col" className="!text-right">Exit</th><th scope="col" className="!text-right">Result</th><th scope="col" className="!text-right">Funding</th><th scope="col">Why it closed</th></tr></thead>
            <tbody>{trades.slice(0, SHOWN_TRADES).map((trade) => <tr key={`${trade.opened_at}:${trade.direction}`}><th scope="row">{trade.direction === "LONG" ? "Long" : "Short"}</th><td className="whitespace-nowrap">{at(trade.opened_at)}</td><td className="whitespace-nowrap">{at(trade.closed_at)}</td><td className="num text-right">{formatPrice(trade.entry_price)}</td><td className="num text-right">{formatPrice(trade.exit_price)}</td><td className="num text-right">{formatPrice(trade.net)}</td><td className="num text-right">{formatPrice(trade.funding)}</td><td>{trade.exit_reason.replaceAll("_", " ").toLowerCase()}</td></tr>)}</tbody>
          </DataTable>
        </TechnicalDetails>
      )}
      <TechnicalDetails summary="Settings of the strategy">
        {strategy.parameters ? <pre className="ui m-0 overflow-x-auto text-2xs" translate="no">{JSON.stringify(strategy.parameters, null, 2)}</pre> : <Missing />}
      </TechnicalDetails>
    </div>
  );
}

type Decision = { decided_at: string; bought: string[] | null; sold: string[] | null; held: string[] | null };
type Count = { stage: string; market: string; found: number; of: number };

export function ResultDetail({ view, selected }: { view: ResultView; selected: string | null }) {
  const strategy = view.strategies.find((item) => item.key === selected) ?? view.strategies[0] ?? null;
  const decisions = (view.details.decisions ?? []) as Decision[];
  const counts = (view.details.counts ?? []) as Count[];
  return (
    <div className="grid gap-4">
      <p className="ui m-0 flex flex-wrap gap-2 text-xs" data-testid="result-classes">
        {view.classes.map((item) => <span key={item} className="rounded-sm border border-line bg-surface-2 px-1.5 py-0.5">{CLASS_LABELS[item] ?? item}</span>)}
      </p>
      <ResearchLimits items={view.limitations} />
      {view.missing.length ? <p className="ui m-0 text-sm text-fg-muted" data-testid="result-missing">Not recorded in this report: {view.missing.map((item) => MISSING_LABELS[item] ?? item).join(", ")}.</p> : null}
      {view.strategies.length > 1 ? (
        <nav aria-label="Strategies of this result" className="flex flex-wrap gap-2">
          {view.strategies.map((item) => <Link key={item.key} href={resultHref(view.id, item.key)} aria-current={item.key === strategy?.key ? "page" : undefined} className="ui rounded-md border border-line px-2 py-1 text-xs no-underline aria-[current=page]:border-accent aria-[current=page]:bg-accent-soft" translate="no">{item.name}{item.asset && view.kind === "historical-backtest-v1" ? ` · ${item.asset}` : ""}</Link>)}
        </nav>
      ) : null}
      {strategy ? <StrategyView strategy={strategy} unit="1.0 at the start" /> : null}
      {counts.length ? (
        <Panel title="What the calibration found" description="Invented markets only. Findings at a level of 5 percent." bodyClassName="p-0">
          <DataTable caption="Calibration counts" captionHidden testId="calibration" className="mb-0 rounded-none border-0">
            <thead><tr><th scope="col">Stage</th><th scope="col">Invented market</th><th scope="col" className="!text-right">Findings</th><th scope="col" className="!text-right">Runs</th></tr></thead>
            <tbody>{counts.map((row) => <tr key={`${row.stage}:${row.market}`}><th scope="row" translate="no">{row.stage}</th><td translate="no">{row.market}</td><td className="num text-right">{row.found}</td><td className="num text-right">{row.of}</td></tr>)}</tbody>
          </DataTable>
        </Panel>
      ) : null}
      {decisions.length ? (
        <TechnicalDetails summary={`Decisions (${decisions.length})`}>
          <DataTable caption="Decisions" captionHidden testId="decisions" className="mb-0">
            <thead><tr><th scope="col">Decided (UTC)</th><th scope="col">Bought</th><th scope="col">Sold</th><th scope="col">Held</th></tr></thead>
            <tbody>{decisions.map((item) => <tr key={item.decided_at}><th scope="row" className="whitespace-nowrap">{at(item.decided_at)}</th><td translate="no">{item.bought?.join(", ") || "–"}</td><td translate="no">{item.sold?.join(", ") || "–"}</td><td translate="no">{item.held?.join(", ") || "–"}</td></tr>)}</tbody>
          </DataTable>
        </TechnicalDetails>
      ) : null}
      <TechnicalDetails summary="Identity, costs and how it was made">
        <dl className="ui m-0 grid gap-1">
          <div><dt className="inline font-semibold">Experiment: </dt><dd className="inline break-all" translate="no">{view.experiment ?? "–"}</dd></div>
          <div><dt className="inline font-semibold">Content hash: </dt><dd className="inline break-all" translate="no">{view.content_hash ?? "–"}</dd></div>
          <div><dt className="inline font-semibold">Stored file: </dt><dd className="inline break-all" translate="no">{view.id}</dd></div>
          <div><dt className="inline font-semibold">Where the file came from: </dt><dd className="inline">{view.provenance === "SYNTHETIC_TEST" ? "Made on invented prices" : "The file as the engine wrote it"}</dd></div>
        </dl>
        <p className="ui m-0 mt-2 font-semibold">Costs</p>
        {view.costs ? <pre className="ui m-0 overflow-x-auto text-2xs" translate="no">{JSON.stringify(view.costs, null, 2)}</pre> : <Missing />}
        <p className="ui m-0 mt-2 font-semibold">Data quality and other details</p>
        <pre className="ui m-0 max-h-96 overflow-auto text-2xs" translate="no">{JSON.stringify({ ...view.details, decisions: undefined, counts: undefined }, null, 2)}</pre>
      </TechnicalDetails>
    </div>
  );
}
