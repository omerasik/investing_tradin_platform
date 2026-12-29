import React from "react";
import { formatRatio, formatShare, readableTimestamp } from "../../lib/format-decimal";
import { POSITION_WORDS, marketName, type Tracking } from "../../lib/forward-tracking";
import { DataTable } from "../data-table";
import { AccountChart } from "../strategy-builder/account-chart";
import { Change } from "../ui/change";
import { Metric, Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { PilotPanel } from "./pilot-panel";

const day = (value: string): string => readableTimestamp(`${value}T00:00:00Z`)?.text.split(",")[0] ?? value;

function Status({ tracking }: { tracking: Tracking }) {
  const { connected, declaration, report } = tracking;
  if (!connected) return <StateNotice title="No tracking folder is connected">This server has no folder with the daily files, so nothing can be shown here. Your own terminal connects it by itself.</StateNotice>;
  if (!report?.through) return <StateNotice title={`Starts on ${day(declaration.first_day)}`}>The first days are only collected. The rule compares the price with the one 28 days earlier, so its first decision falls on {day(declaration.first_decision)}.</StateNotice>;
  if (report.state === "COLLECTING") return <StateNotice title={`Collecting prices up to ${day(report.through)}`}>The rule needs 28 days before it can decide. Its first decision falls on {day(declaration.first_decision)}, and results begin the day after.</StateNotice>;
  return null;
}

export function TrackingView({ tracking }: { tracking: Tracking }) {
  const { declaration, report } = tracking;
  const together = report?.together ?? null;
  const missing = report?.markets.filter((row) => row.missing_days.length > 0) ?? [];
  return (
    <div className="grid gap-4">
      <PilotPanel pilot={tracking.pilot} hosted={tracking.hosted} />
      <Status tracking={tracking} />
      {report && together ? (
        <>
          <Panel title="Result so far" description={`Virtual money, a third in each market, from ${day(declaration.first_decision)} to ${day(report.through ?? "")}.`}>
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4" data-testid="tracking-result">
              <Metric label="This rule, after costs" value={<Change fraction={together.net_return} />} hint={report.settled ? `Funding counted up to ${day(report.settled)}` : "Funding not counted yet"} />
              <Metric label="Buy and hold" value={<Change fraction={together.holding} />} hint="The same markets and days" />
              <Metric label="Deepest fall" value={formatShare(together.max_drawdown)} hint="From a high to a later low, at closes" />
              <Metric label="With double costs" value={<Change fraction={together.with_double_costs} />} hint="If trading is dearer than assumed" />
            </div>
          </Panel>
          <Panel title="The account day by day">
            <AccountChart own="This rule" note="The start is 1. Values at the end of each day; the last one includes the cost of closing."
              points={report.curve.map((point) => ({ at: `${point.day}T00:00:00Z`, strategy: formatRatio(point.rule, 4) ?? point.rule, hold: formatRatio(point.holding, 4) ?? point.holding }))} />
          </Panel>
          <DataTable caption="Each market" testId="tracking-markets">
            <thead><tr><th scope="col">Market</th><th scope="col">Position</th><th scope="col">Since</th><th scope="col">Next day</th><th scope="col" className="text-right">Result</th><th scope="col" className="text-right">Buy and hold</th><th scope="col" className="text-right">Deepest fall</th><th scope="col" className="text-right">Closed trades</th></tr></thead>
            <tbody>{report.markets.map((row) => (
              <tr key={row.symbol}>
                <th scope="row">{marketName(row.symbol)}</th>
                <td>{POSITION_WORDS[row.position ?? "FLAT"]}</td>
                <td className="whitespace-nowrap">{row.since ? day(row.since) : "None"}</td>
                <td>{row.next_position === row.position || row.next_position === "UNCHANGED" ? "No change" : POSITION_WORDS[row.next_position]}</td>
                <td className="num text-right"><Change fraction={row.net_return ?? null} /></td>
                <td className="num text-right"><Change fraction={row.holding ?? null} /></td>
                <td className="num text-right">{formatShare(row.max_drawdown)}</td>
                <td className="num text-right">{row.closed_trades}</td>
              </tr>))}</tbody>
          </DataTable>
        </>
      ) : null}
      {missing.length > 0 ? <StateNotice tone="warning" title="Some days were never published">{missing.map((row) => `${marketName(row.symbol)}: ${row.missing_days.map(day).join(", ")}`).join(". ")}. They stay empty, and the rule starts again after 28 new days.</StateNotice> : null}
      <Panel title="What is being followed">
        <ul className="ui m-0 grid max-w-[75ch] gap-2 pl-5 text-sm text-fg-muted">
          <li>If the price is higher than 28 days earlier, the rule is long and gains when the price rises. If it is lower, the rule is short and gains when the price falls. It decides once a day.</li>
          <li>In its test this rule earned money, but luck does as well in 18 of 100 cases. It was therefore rejected. Following it shows whether it goes on.</li>
          <li>In that test one market fell by up to 55% from its high.</li>
          <li>Everything was fixed on {day(declaration.declared_on)}, before the first day. It is judged once, after {day(declaration.judgement.after)}. Even if the rule stays as good as in its test, that shows it in only about 1 of 4 cases.</li>
          <li>No order is placed. Prices arrive after the day has ended, so the page looks back and is no signal to trade.</li>
        </ul>
        <TechnicalDetails className="mt-3">
          <p className="m-0 break-all text-xs">Declaration {declaration.hash}. Fee {declaration.costs.fee_percent}% and slippage {declaration.costs.slippage_percent}% per side. Days begin at 00:00 UTC. The days since the last monthly funding file are shown before funding.</p>
        </TechnicalDetails>
      </Panel>
    </div>
  );
}
