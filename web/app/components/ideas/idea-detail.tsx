"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { formatPrice, readableTimestamp } from "../../lib/format-decimal";
import { endReason, ideaChange, ideaRefusal, wasRight, type IdeaRevision } from "../../lib/idea-log";
import { DataTable } from "../data-table";
import { RemoveItem } from "../revision-log";
import { day } from "../trade-journal/journal-figures";
import { Button } from "../ui/button";
import { Panel, StateNotice } from "../ui/panel";
import { IdeaFormView } from "./idea-form";
import { Move } from "./idea-figures";

const none = (text: string) => <span className="text-fg-muted">{text}</span>;
const VERDICT = { RIGHT: "You were right", WRONG: "You were wrong", UNCHANGED: "The price did not change" } as const;
const NOTES: [keyof IdeaRevision, string][] = [["thesis", "What you expect, and why"], ["evidence", "What it is based on"], ["risks", "What speaks against it"], ["invalidation", "What would prove it wrong"], ["lesson", "What you learned"]];

export function IdeaDetail({ revisions, today }: { revisions: IdeaRevision[]; today: string }) {
  const router = useRouter();
  const idea = revisions[revisions.length - 1];
  const [mode, setMode] = useState<"END" | "CHANGE" | "REMOVE" | null>(null);
  const overdue = idea.status === "OPEN" && idea.expires_on < today; const verdict = wasRight(idea);
  const price = (value: string, date: string | null) => <><span className="num" title={value}>{formatPrice(value)}</span>{date ? `, ${day(date)}` : ""}</>;
  const facts: [string, React.ReactNode][] = [
    ["You expect", idea.direction === "UP" ? "Price rises" : "Price falls"],
    ["Start", <>{price(idea.start_price, idea.start_date)} ({idea.currency})</>],
    ["Decide by", day(idea.expires_on)],
    ["Outcome", idea.end_price ? price(idea.end_price, idea.end_date) : none("Still running")],
    ["Why it ended", idea.end_reason ? endReason(idea.end_reason) : none("Still running")],
    ["Did you trade on it?", idea.acted === null ? none(idea.end_date ? "Not answered" : "Asked with the outcome") : idea.acted ? "Yes" : "No"],
    ["Compared with", idea.benchmark_name ?? none("Nothing")],
    ["Comparison, start and end", idea.benchmark_start ? <><span className="num">{formatPrice(idea.benchmark_start)}</span> and {idea.benchmark_end ? <span className="num">{formatPrice(idea.benchmark_end)}</span> : none("not known yet")}</> : none("Nothing")],
  ];
  const saved = () => { setMode(null); router.refresh(); };
  return (
    <div className="flex flex-col gap-5">
      {idea.status === "VOIDED" ? <StateNotice tone="warning" title="This idea was removed">{idea.void_reason} It does not count in your figures.</StateNotice> : null}
      {overdue && mode === null ? <StateNotice tone="warning" title="The day to decide has passed">Add what happened. Use the last price on or before {day(idea.expires_on)}.</StateNotice> : null}
      {mode === "END" || mode === "CHANGE" ? (
        <Panel title={mode === "END" ? "Add the outcome" : "Change this idea"} description={mode === "END" ? "The idea itself is below. Leave it as you wrote it." : "The earlier version stays in the history below. A change to the idea itself is marked."}>
          <IdeaFormView key={`${mode}-${idea.revision}`} idea={idea} startEnded={mode === "END"} today={today} onDone={saved} onCancel={() => setMode(null)} />
        </Panel>
      ) : mode === "REMOVE" ? (
        <Panel title="Remove this idea">
          <RemoveItem api="/api/personal-ideas" item={{ idea_id: idea.idea_id, expected_revision: idea.revision }} noun="idea" back="/investments/ideas" refusal={ideaRefusal} onCancel={() => setMode(null)}>
            The idea disappears from your list and your figures. Its history stays stored. Removing it cannot be undone. Remove an idea only if it was entered twice or by mistake, not because it was wrong.
          </RemoveItem>
        </Panel>
      ) : idea.status !== "VOIDED" ? (
        <div className="flex flex-wrap gap-2">
          {idea.status === "OPEN" ? <Button variant="primary" onClick={() => setMode("END")} data-testid="idea-end">Add the outcome</Button> : null}
          <Button onClick={() => setMode("CHANGE")} data-testid="idea-change">Change</Button>
          <Button variant="ghost" onClick={() => setMode("REMOVE")} data-testid="idea-remove">Remove</Button>
        </div>
      ) : null}
      <Panel title={verdict ? VERDICT[verdict] : "Running"} bodyClassName="p-0" data-testid="idea-facts">
        {idea.move !== null ? (
          <div className="flex flex-wrap gap-x-12 gap-y-3 px-5 pb-4 pt-5">
            <div><p className="ui m-0 text-sm text-fg-muted">Change in your direction</p><p className="ui m-0 mt-1 text-2xl font-semibold" data-testid="idea-move"><Move value={idea.move} /></p></div>
            <div><p className="ui m-0 text-sm text-fg-muted">Against the comparison</p><p className="ui m-0 mt-1 text-lg font-semibold" data-testid="idea-against"><Move value={idea.against_benchmark} missing="No comparison" /></p>{idea.against_benchmark === null ? null : <p className="ui m-0 mt-1 text-xs text-fg-muted">Difference in percentage points</p>}</div>
          </div>
        ) : null}
        <dl className={`ui m-0 grid grid-cols-2 gap-x-6 gap-y-4 px-5 py-4 md:grid-cols-4 ${idea.move !== null ? "border-t border-line-subtle" : ""}`}>
          {facts.map(([label, value]) => <div key={label} className="min-w-0"><dt className="ui text-xs text-fg-muted">{label}</dt><dd className="ui m-0 mt-0.5 break-words text-sm font-medium text-fg">{value}</dd></div>)}
        </dl>
        <div className="grid gap-x-8 gap-y-4 border-t border-line-subtle px-5 py-4 text-sm lg:grid-cols-2">
          {NOTES.filter(([field]) => idea[field]).map(([field, label]) => <div key={field}><h3 className="ui m-0 text-xs font-medium text-fg-muted">{label}</h3><p translate="no" className="ui m-0 mt-1 max-w-[80ch] whitespace-pre-wrap break-words text-fg">{String(idea[field])}</p></div>)}
        </div>
      </Panel>
      <Panel title="History" description="Every version is kept. None can be edited or deleted." bodyClassName="p-0">
        <DataTable caption="Versions of this idea" captionHidden testId="idea-history" className="mb-0 rounded-none border-0">
          <thead><tr><th scope="col">Saved</th><th scope="col">What happened</th><th scope="col">Decide by</th><th scope="col" className="!text-right">Change</th></tr></thead>
          <tbody>{revisions.map((row, index) => {
            const before = revisions[index - 1];
            return (
              <tr key={row.revision}>
                <th scope="row" className="whitespace-nowrap font-medium">{readableTimestamp(row.recorded_at)?.text ?? row.recorded_at}</th>
                <td className="whitespace-normal">{ideaChange(row, before)}{before ? NOTES.filter(([field]) => before[field] && row[field] !== before[field]).map(([field]) => <span key={field} className="block text-xs text-fg-muted">Before: <span translate="no">{String(before[field])}</span></span>) : null}</td>
                <td className="whitespace-nowrap">{day(row.expires_on)}</td>
                <td className="text-right"><Move value={row.move} /></td>
              </tr>
            );
          })}</tbody>
        </DataTable>
      </Panel>
    </div>
  );
}
