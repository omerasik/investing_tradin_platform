import React from "react";
import { exitText, inHundred, provenComplete, runWords, shortName, type AutoSearch, type Listed, type SearchReport, type SearchRun } from "../../lib/auto-search";
import { FollowPanel } from "./follow-panel";
import { formatShare, readableTimestamp } from "../../lib/format-decimal";
import { marketName } from "../../lib/forward-tracking";
import { DataTable } from "../data-table";
import { Change } from "../ui/change";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";

const whole = (value: number): string => value.toLocaleString("en-US");
const day = (value: string): string => readableTimestamp(value)?.text.split(",")[0] ?? value;
const RULE_WORDS: Record<string, string> = { long_entry: "Buy when", long_exit: "Close it when", short_entry: "Sell short when", short_exit: "Close it when" };

function Verdict({ report }: { report: SearchReport }) {
  const best = report.board[0];
  if (!best) return <StateNotice title="No strategy has passed yet">Every one that was made so far failed a check: for example, it lost money, traded too rarely or worked in one market only.</StateNotice>;
  if (best.chance_of_luck <= 0.05) return <StateNotice title="The best one deserves a test on new prices">In {inHundred(best.chance_of_luck)} cases, a search of this size finds one as good where nothing works. It was found on past prices that were searched before, so this is no proof. Only prices that do not exist yet can confirm it.</StateNotice>;
  return <StateNotice title="Nothing here is proven yet">In {inHundred(best.chance_of_luck)} cases, a search of this size finds one as good as the best where nothing works. Do not trade it with real money.</StateNotice>;
}

function LastRun({ run }: { run: SearchRun }) {
  const [title, text] = runWords(run);
  return <StateNotice tone={run.state === "FAILED" ? "warning" : "neutral"} title={title}><span>{text}</span> <span>{readableTimestamp(run.at)?.text ?? run.at}</span>{run.problem ? <span> ({run.problem})</span> : null}</StateNotice>;
}

function Evaluations({ row }: { row: Listed }) {
  if (row.evaluations.length === 0) return null;
  return (
    <DataTable caption={`Under the rules of ${row.evaluations[0]!.firm}, ${row.evaluations[0]!.days} days each`}>
      <thead><tr><th scope="col">Program</th><th scope="col" className="text-right">Starts tried</th><th scope="col" className="text-right">Target reached</th><th scope="col" className="text-right">Limit broken</th><th scope="col" className="text-right">Not decided</th></tr></thead>
      <tbody>{row.evaluations.map((item) => {
        const reached = item.counts.TARGET_REACHED ?? 0; const open = (item.counts.STILL_OPEN ?? 0) + (item.counts.UNRESOLVED ?? 0);
        return (
          <tr key={item.program}><th scope="row">{item.program.replace(/, \d+$/, "")}</th><td className="num text-right">{item.first_days}</td><td className="num text-right">{reached}</td>
            <td className="num text-right">{item.first_days - reached - open}</td><td className="num text-right">{open}</td></tr>);
      })}</tbody>
    </DataTable>
  );
}

function Details({ row }: { row: Listed }) {
  return (
    <details className="rounded-md border border-line-subtle px-4 py-3">
      <summary className="cursor-pointer font-semibold">{shortName(row.strategy_hash)}: rules and results</summary>
      <div className="mt-3 grid gap-4">
        <p className="ui m-0 max-w-[75ch] text-sm text-fg-muted">{row.reason_to_expect_it}</p>
        <dl className="ui m-0 grid gap-2 text-sm">
          {Object.entries(row.rules).map(([name, text]) => <div key={name}><dt className="font-semibold">{RULE_WORDS[name] ?? name}</dt><dd className="m-0 break-words">{text}</dd></div>)}
          <div><dt className="font-semibold">Also closes at</dt><dd className="m-0">{Object.entries(row.exits).map(([name, value]) => exitText(name, value)).join(". ")}</dd></div>
        </dl>
        {row.result ? (
          <>
            <DataTable caption="Each market">
              <thead><tr><th scope="col">Market</th><th scope="col" className="text-right">Result</th><th scope="col" className="text-right">Trades</th><th scope="col" className="text-right">Won</th></tr></thead>
              <tbody>{row.result.markets.map((item) => <tr key={item.market}><th scope="row">{marketName(item.market)}</th><td className="num text-right"><Change fraction={item.net_return} /></td><td className="num text-right">{item.trades}</td><td className="num text-right">{item.wins}</td></tr>)}</tbody>
            </DataTable>
            <DataTable caption="Each year">
              <thead><tr>{row.result.years.map((item) => <th scope="col" key={item.year} className="text-right">{item.year}</th>)}</tr></thead>
              <tbody><tr>{row.result.years.map((item) => <td key={item.year} className="num text-right"><Change fraction={item.net_return} /></td>)}</tr></tbody>
            </DataTable>
          </>
        ) : null}
        <Evaluations row={row} />
      </div>
    </details>
  );
}

export function SearchView({ search }: { search: AutoSearch }) {
  const { report } = search;
  if (!search.connected) return <StateNotice title="The search does not run on this server">It runs on your own computer: your own terminal starts it by itself.</StateNotice>;
  const run = search.run ? <LastRun run={search.run} /> : null;
  if (!report) return <div className="grid gap-4">{run}<StateNotice title="The first round is not finished">The search first fetches the hourly prices of its markets. That can take half an hour. Then a round takes a few minutes.</StateNotice></div>;
  const [from, to] = report.plan.window;
  const dropped = Object.entries(report.outcomes).filter(([name]) => name !== "LISTED").sort((a, b) => b[1] - a[1]);
  return (
    <div className="grid gap-4">
      {report.data === "SYNTHETIC" ? <StateNotice tone="warning" title="Invented prices">These results come from invented prices and say nothing about a real market.</StateNotice> : null}
      <Verdict report={report} />
      {run}
      {provenComplete(report) ? <StateNotice title="Every combination of the parts was tried">All were gone through one by one and none is left. Each got a sample of its settings, not all of them.</StateNotice> : null}
      <Panel title="Work so far" description={report.since ? `Since ${readableTimestamp(report.since)?.text ?? report.since}. Last round: ${readableTimestamp(report.made_at)?.text ?? report.made_at}.` : undefined}>
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4" data-testid="search-work">
          <Metric label="Strategies made" value={whole(report.strategies)} />
          <Metric label="Settings tested" value={whole(report.settings)} hint={report.uncounted_settings ? `${whole(report.uncounted_settings)} more in searches with other terms are not counted for luck` : "Every one with enough trades counts when luck is judged"} />
          <Metric label="Rounds" value={whole(report.rounds)} />
          <Metric label="On the list" value={whole(report.board.length)} hint="At most 20 stay" />
        </div>
      </Panel>
      {report.board.length > 0 ? (
        <>
          <DataTable caption="The best strategies" testId="search-list">
            <thead><tr><th scope="col" className="text-right">Rank</th><th scope="col">Strategy</th><th scope="col" className="text-right">As good by luck</th><th scope="col" className="text-right">Result after costs</th><th scope="col" className="text-right">With double costs</th><th scope="col" className="text-right">Deepest fall</th><th scope="col" className="text-right">Trades</th></tr></thead>
            <tbody>{report.board.map((row, index) => (
              <tr key={row.strategy_hash}>
                <td className="num text-right">{index + 1}</td><th scope="row">{shortName(row.strategy_hash)}</th><td className="num whitespace-nowrap text-right">{inHundred(row.chance_of_luck)}</td>
                {row.result ? <><td className="num text-right"><Change fraction={row.result.net_return} /></td><td className="num text-right"><Change fraction={row.result.with_higher_costs} /></td><td className="num text-right">{formatShare(row.result.max_drawdown)}</td><td className="num text-right">{row.result.trades}</td></>
                  : <td colSpan={4} className="text-fg-muted">Calculated in a later round</td>}
              </tr>))}</tbody>
          </DataTable>
          <FollowPanel follow={search.follow} />
          <Panel title="Rules and results"><div className="grid gap-2" data-testid="search-details">{report.board.map((row) => <Details key={row.strategy_hash} row={row} />)}</div></Panel>
        </>
      ) : <FollowPanel follow={search.follow} />}
      <Panel title="How to read this">
        <ul className="ui m-0 grid max-w-[75ch] gap-2 pl-5 text-sm text-fg-muted">
          <li>The order and the p-value follow how steadily a strategy did better than the market, with equal weight for each market. They do not judge the account result in the table, which also contains the rise or fall of the market.</li>
          <li>The column on luck is a p-value: how often a search of this size finds one at least as good where nothing works. It is not the chance that a strategy is luck, and not the chance that it earns money. It is too small, because the search learns from its own results and earlier searches of the same prices are not in it.</li>
          <li>The money is split once, equally between {report.plan.markets.map(([name]) => marketName(name)).join(", ")}. A stop costs about {report.plan.risk_percent}% of the account at the start, less when it is very near. The parts are not evened out later and can all be open at once, so one bad day can cost more.</li>
          <li>All results are from past prices, {day(from)} to {day(to)}. The search has seen them many times, so a high place is no proof.</li>
          <li>The search cannot change its own limits, and it cannot place an order.</li>
        </ul>
        {dropped.length > 0 ? (
          <TechnicalDetails className="mt-3">
            <ul className="m-0 grid gap-1 pl-5 text-xs">{dropped.map(([name, number]) => <li key={name}>{whole(number)}: {search.reasons[name] ?? name}</li>)}</ul>
          </TechnicalDetails>
        ) : null}
      </Panel>
    </div>
  );
}
