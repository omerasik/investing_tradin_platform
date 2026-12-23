import React from "react";
import { cn } from "../../lib/cn";
import { formatPercent, formatShare, signOf } from "../../lib/format-decimal";
import { ACTED, endReason, type IdeaGroup, type IdeaStatistics } from "../../lib/idea-log";
import { DataTable } from "../data-table";
import { day } from "../trade-journal/journal-figures";
import { Panel } from "../ui/panel";

/** A change in percent: the sign carries it, the colour repeats it, the exact value is in the tooltip. */
export function Move({ value, missing = "–" }: { value: string | null; missing?: string }) {
  const sign = signOf(value);
  if (value === null || sign === null) return <span className="text-fg-muted">{missing}</span>;
  return <span className={cn("num whitespace-nowrap", sign === "positive" ? "text-up" : sign === "negative" ? "text-down" : "text-fg")} title={value}>{formatPercent(value)}</span>;
}

function Groups({ title, first, groups, name }: { title: string; first: string; groups: IdeaGroup[]; name: (group: IdeaGroup) => string }) {
  return (
    <DataTable caption={title} className="mb-0">
      <thead><tr>
        <th scope="col">{first}</th><th scope="col" className="!text-right">Ideas</th><th scope="col" className="!text-right">Right</th>
        <th scope="col" className="!text-right">Average change</th><th scope="col" className="!text-right">Against comparison</th>
      </tr></thead>
      <tbody>{groups.map((group) => (
        <tr key={group.name ?? "none"}>
          <th scope="row" className="font-medium">{name(group)}</th>
          <td className="num text-right">{group.ideas}</td>
          <td className="num text-right">{group.right}</td>
          <td className="text-right"><Move value={group.average_move} /></td>
          <td className="text-right"><Move value={group.average_against_benchmark} missing="No comparison" /></td>
        </tr>
      ))}</tbody>
    </DataTable>
  );
}

/** How often the reader was right, and how much of it could be luck or a rising market. */
export function IdeaFigures({ block, overdue }: { block: IdeaStatistics; overdue: number }) {
  const one = block.ideas === 1; const unchanged = block.ideas - block.right - block.wrong;
  const facts: { label: string; value: React.ReactNode; hint?: string }[] = [
    { label: "Right and wrong", value: <span className="num">{block.right} and {block.wrong}</span>, hint: unchanged ? `${unchanged} without a change in price` : undefined },
    { label: "Average when right", value: <Move value={block.average_right} missing="Never right yet" /> },
    { label: "Average when wrong", value: <Move value={block.average_wrong} missing="Never wrong yet" /> },
    { label: "Better than the comparison", value: block.with_benchmark ? <span className="num">{block.better_than_benchmark} of {block.with_benchmark}</span> : <span className="text-fg-muted">No comparison</span>,
      hint: block.with_benchmark && block.with_benchmark < block.ideas ? `${block.ideas - block.with_benchmark} without a comparison` : undefined },
  ];
  const hindsight = [
    overdue ? `${overdue} more ${overdue === 1 ? "idea is" : "ideas are"} past the last day and missing here` : null,
    block.written_late ? `${block.written_late} of ${block.ideas} written down after the start` : null,
    block.changed_later ? `${block.changed_later} of ${block.ideas} changed later` : null,
  ].filter(Boolean);
  return (
    <Panel title="How your ideas turned out" description={`${block.ideas} ${one ? "idea" : "ideas"} with an outcome, ${day(block.first_end)}${block.first_end === block.last_end ? "" : ` to ${day(block.last_end)}`}`} bodyClassName="p-0" data-testid="idea-figures">
      <div className="flex flex-wrap gap-x-12 gap-y-4 px-5 pb-4 pt-5">
        <div className="max-w-md">
          <p className="ui m-0 text-sm text-fg-muted">You were right</p>
          <p className="ui num m-0 mt-1 text-2xl font-semibold text-fg" title={block.share_right} data-testid="idea-share">{formatShare(block.share_right, 0)}</p>
          <p className="ui m-0 mt-1 text-xs text-fg-muted" data-testid="idea-range" title="95 % Wilson score interval. It assumes independent ideas with the same chance of being right. Ideas that run at the same time tend to move together, so the true range is wider.">
            From {one ? "one idea" : `${block.ideas} ideas`} alone, your usual share could lie anywhere between {formatShare(block.share_right_low, 0)} and {formatShare(block.share_right_high, 0)}.
          </p>
        </div>
        <div>
          <p className="ui m-0 text-sm text-fg-muted">Average change in your direction</p>
          <p className="ui m-0 mt-1 text-lg font-semibold" data-testid="idea-average"><Move value={block.average_move} /></p>
          <p className="ui m-0 mt-1 text-xs text-fg-muted">Without dividends and fees</p>
        </div>
        <div>
          <p className="ui m-0 text-sm text-fg-muted">Average against the comparison</p>
          <p className="ui m-0 mt-1 text-lg font-semibold" data-testid="idea-lead"><Move value={block.average_against_benchmark} missing="No comparison" /></p>
          {block.with_benchmark ? <p className="ui m-0 mt-1 text-xs text-fg-muted">Difference in percentage points</p> : null}
        </div>
      </div>
      <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-4 border-t border-line-subtle px-5 py-4 md:grid-cols-4">
        {facts.map((fact) => (
          <div key={fact.label} className="min-w-0"><dt className="ui text-xs text-fg-muted">{fact.label}</dt><dd className="ui m-0 mt-0.5 text-sm font-medium text-fg">{fact.value}{fact.hint ? <span className="block text-2xs font-normal text-fg-muted">{fact.hint}</span> : null}</dd></div>
        ))}
      </dl>
      <div className="grid gap-4 border-t border-line-subtle p-4 xl:grid-cols-2">
        <Groups title="By what you did" first="Did you trade on it?" groups={block.by_acted} name={(group) => (group.name ? ACTED[group.name] ?? group.name : "Not answered")} />
        <Groups title="By how it ended" first="Why it ended" groups={block.by_end} name={(group) => endReason(group.name)} />
      </div>
      {hindsight.length ? <p className="ui m-0 border-t border-line-subtle px-5 py-2.5 text-xs text-fg-muted" data-testid="idea-hindsight">{hindsight.join("; ")}. A list without its failures looks better than it is.</p> : null}
    </Panel>
  );
}
