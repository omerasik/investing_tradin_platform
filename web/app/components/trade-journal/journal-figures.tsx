import React from "react";
import { cn } from "../../lib/cn";
import { formatRatio, formatShare, readableTimestamp, signOf } from "../../lib/format-decimal";
import { PLAN_ANSWERS, type JournalGroup, type JournalStatistics } from "../../lib/trade-journal";
import { DataTable } from "../data-table";
import { Panel } from "../ui/panel";
import { Term } from "../ui/tip";

export const day = (value: string | null) => (value ? readableTimestamp(`${value}T00:00:00Z`)?.text ?? value : "");

/** Money won or lost: the sign carries it, the colour repeats it, the exact value is in the tooltip. */
export function Result({ value, unit, missing = "–" }: { value: string | null; unit?: string; missing?: string }) {
  const sign = signOf(value);
  if (value === null || sign === null) return <span className="text-fg-muted">{missing}</span>;
  return (
    <span className={cn("num whitespace-nowrap", sign === "positive" ? "text-up" : sign === "negative" ? "text-down" : "text-fg")} title={value}>
      {sign === "positive" ? "+" : ""}{formatRatio(value)}{unit}
    </span>
  );
}

function Groups({ title, first, groups, name }: { title: string; first: string; groups: JournalGroup[]; name: (group: JournalGroup) => string }) {
  return (
    <DataTable caption={title} className="mb-0">
      <thead><tr>
        <th scope="col">{first}</th><th scope="col" className="!text-right">Trades</th><th scope="col" className="!text-right">Winners</th>
        <th scope="col" className="!text-right">Result</th><th scope="col" className="!text-right">Average</th><th scope="col" className="!text-right">Average R</th>
      </tr></thead>
      <tbody>{groups.map((group) => (
        <tr key={group.name ?? "none"}>
          <th scope="row" className="font-medium">{name(group)}</th>
          <td className="num text-right">{group.trades}</td>
          <td className="num text-right">{group.winners}</td>
          <td className="text-right"><Result value={group.net_result} /></td>
          <td className="text-right"><Result value={group.average_result} /></td>
          <td className="text-right"><Result value={group.average_r} missing="No stop" /></td>
        </tr>
      ))}</tbody>
    </DataTable>
  );
}

/** What the closed trades of one currency say, and how much of it could be luck. */
export function JournalFigures({ block }: { block: JournalStatistics }) {
  const one = block.trades === 1;
  const facts: { label: React.ReactNode; value: React.ReactNode; hint?: string }[] = [
    { label: "Winners and losers", value: <span className="num">{block.winners} and {block.losers}</span>, hint: block.trades - block.winners - block.losers ? `${block.trades - block.winners - block.losers} without gain or loss` : undefined },
    { label: "Average winner", value: <Result value={block.average_win} missing="No winner" /> },
    { label: "Average loser", value: <Result value={block.average_loss} missing="No loser" /> },
    { label: "Largest loss", value: <Result value={block.largest_loss} missing="No loser" /> },
    { label: <Term id="profit-factor">Profit factor</Term>, value: block.profit_factor === null ? <span className="text-fg-muted">No loser yet</span> : <span className="num" title={block.profit_factor}>{formatRatio(block.profit_factor)}</span> },
    { label: <Term id="r-multiple">Average R</Term>, value: <Result value={block.average_r} missing="No trade with a stop" />, hint: block.trades_with_stop && block.trades_with_stop < block.trades ? `From ${block.trades_with_stop} of ${block.trades} trades: the others had no stop` : undefined },
    { label: <Term id="drawdown">Largest drawdown</Term>, value: <span className="num" title={block.drawdown}>{formatRatio(block.drawdown)}</span>, hint: "Closed trades only" },
    { label: "Fees paid", value: <span className="num" title={block.fees}>{formatRatio(block.fees)}</span>, hint: "Already taken off every result" },
  ];
  return (
    <Panel title={`Results in ${block.currency}`} description={`${block.trades} closed ${one ? "trade" : "trades"}, ${day(block.first_exit)}${block.first_exit === block.last_exit ? "" : ` to ${day(block.last_exit)}`}`} bodyClassName="p-0" data-testid={`figures-${block.currency}`}>
      <div className="flex flex-wrap gap-x-12 gap-y-4 px-5 pb-4 pt-5">
        <div>
          <p className="ui m-0 text-sm text-fg-muted">Result after fees</p>
          <p className="ui m-0 mt-1 text-2xl font-semibold" data-testid="journal-net"><Result value={block.net_result} /></p>
        </div>
        <div>
          <p className="ui m-0 text-sm text-fg-muted">Average trade</p>
          <p className="ui m-0 mt-1 text-lg font-semibold"><Result value={block.average_result} /></p>
        </div>
        <div className="max-w-md">
          <p className="ui m-0 text-sm text-fg-muted">Trades won</p>
          <p className="ui num m-0 mt-1 text-lg font-semibold text-fg" title={block.win_rate}>{formatShare(block.win_rate, 0)}</p>
          <p className="ui m-0 mt-1 text-xs text-fg-muted" data-testid="win-range" title="95 % Wilson score interval. It assumes independent trades with the same chance of winning.">
            From {one ? "one trade" : `${block.trades} trades`} alone, your usual rate could lie anywhere between {formatShare(block.win_rate_low, 0)} and {formatShare(block.win_rate_high, 0)}.
          </p>
        </div>
      </div>
      <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-4 border-t border-line-subtle px-5 py-4 md:grid-cols-4">
        {facts.map((fact, index) => (
          <div key={index} className="min-w-0"><dt className="ui text-xs text-fg-muted">{fact.label}</dt><dd className="ui m-0 mt-0.5 text-sm font-medium text-fg">{fact.value}{fact.hint ? <span className="block text-2xs font-normal text-fg-muted">{fact.hint}</span> : null}</dd></div>
        ))}
      </dl>
      <div className="grid gap-4 border-t border-line-subtle p-4 xl:grid-cols-2">
        <Groups title="By setup" first="Setup" groups={block.by_setup} name={(group) => group.name ?? "No setup named"} />
        <Groups title="By plan" first="Did you follow your plan?" groups={block.by_plan} name={(group) => (group.name ? PLAN_ANSWERS[group.name] ?? group.name : "Not answered")} />
      </div>
      {block.plan_changed || block.entered_after_the_end ? (
        <p className="ui m-0 border-t border-line-subtle px-5 py-2.5 text-xs text-fg-muted" data-testid="hindsight">
          {[block.entered_after_the_end ? `${block.entered_after_the_end} of ${block.trades} entered after the trade had ended` : null, block.plan_changed ? `${block.plan_changed} of ${block.trades} with a stop, setup or reason changed later` : null].filter(Boolean).join("; ")}.
          {" "}Notes written with hindsight look better than the decision was.
        </p>
      ) : null}
    </Panel>
  );
}
