"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { formatPrice } from "../../lib/format-decimal";
import { endReason, ideaNotes, type IdeaLog } from "../../lib/idea-log";
import { DataTable } from "../data-table";
import { day } from "../trade-journal/journal-figures";
import { Button, buttonClass } from "../ui/button";
import { Panel, StateNotice } from "../ui/panel";
import { IdeaFormView } from "./idea-form";
import { IdeaFigures, Move } from "./idea-figures";

function Ideas({ log }: { log: IdeaLog }) {
  const last = Math.min(log.offset + log.ideas.length, log.total);
  const at = (offset: number) => (offset > 0 ? `/investments/ideas?from=${offset}` : "/investments/ideas");
  return (
    <Panel title="Ideas" description={`${log.open} running, ${log.total - log.open} with an outcome. The next one to decide comes first.`} bodyClassName="p-0">
      <DataTable caption="Ideas" captionHidden testId="idea-table" className="mb-0 rounded-none border-0">
        <thead><tr>
          <th scope="col">About</th><th scope="col">You expect</th><th scope="col">Start</th><th scope="col">Decide by</th><th scope="col">Outcome</th>
          <th scope="col" className="!text-right">Change</th><th scope="col" className="!text-right">Against comparison</th>
        </tr></thead>
        <tbody>{log.ideas.map((idea) => (
          <tr key={idea.idea_id} data-testid={`idea-${idea.instrument_name}`}>
            <th scope="row"><Link href={`/investments/ideas/${idea.idea_id}`} className="font-semibold" translate="no">{idea.instrument_name}</Link>{ideaNotes(idea).map((note) => <span key={note} className="block whitespace-normal text-2xs font-normal text-fg-muted">{note}</span>)}</th>
            <td>{idea.direction === "UP" ? "Price rises" : "Price falls"}</td>
            <td className="whitespace-nowrap"><span className="num" title={idea.start_price}>{formatPrice(idea.start_price)}</span><span className="block text-xs text-fg-muted">{day(idea.start_date)}</span></td>
            <td className="whitespace-nowrap">{day(idea.expires_on)}{idea.overdue ? <span className="block text-xs font-medium text-warning-fg">Outcome missing</span> : null}</td>
            <td className="whitespace-nowrap">{idea.end_price === null ? <span className="text-fg-muted">Running</span> : <><span className="num" title={idea.end_price}>{formatPrice(idea.end_price)}</span><span className="block text-xs text-fg-muted">{day(idea.end_date)}. {endReason(idea.end_reason)}</span></>}</td>
            <td className="text-right"><Move value={idea.move} /></td>
            <td className="text-right"><Move value={idea.against_benchmark} /></td>
          </tr>
        ))}</tbody>
      </DataTable>
      {log.total > log.limit ? (
        <nav aria-label="Pages of ideas" className="flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle px-4 py-2.5 text-sm text-fg-muted">
          <span>{log.ideas.length ? `${log.offset + 1} to ${last}` : "None"} of {log.total}</span>
          <span className="flex gap-2">
            {log.offset > 0 ? <Link className={buttonClass()} href={at(Math.max(0, log.offset - log.limit))}>Previous</Link> : null}
            {last < log.total ? <Link className={buttonClass()} href={at(log.offset + log.limit)}>Next</Link> : null}
          </span>
        </nav>
      ) : null}
    </Panel>
  );
}

export function IdeasWorkspace({ log, today }: { log: IdeaLog; today: string }) {
  const router = useRouter();
  const empty = log.total === 0;
  const [writing, setWriting] = useState(false); const [saved, setSaved] = useState(false);
  const start = <Button variant="primary" onClick={() => { setSaved(false); setWriting(true); }} data-testid="idea-new"><Plus aria-hidden="true" />Write down an idea</Button>;
  return (
    <div className="flex flex-col gap-5">
      {writing ? (
        <Panel title="Write down an idea"><IdeaFormView today={today} onCancel={() => setWriting(false)} onDone={() => { setWriting(false); setSaved(true); router.refresh(); }} /></Panel>
      ) : empty ? (
        <Panel title="Your first idea">
          <p className="ui m-0 mb-3 max-w-[70ch] text-sm text-fg-muted">Write an idea down before you know how it ends: what you expect, why, what speaks against it and by when you will decide. After some ideas you see how often you are right, also with those you never traded.</p>
          {start}
        </Panel>
      ) : <div className="flex flex-wrap items-center gap-3">{start}{saved ? <p role="status" className="ui m-0 text-sm text-fg">Idea saved.</p> : null}</div>}
      {log.overdue ? <StateNotice tone="warning" title={log.overdue === 1 ? "One idea needs its outcome" : `${log.overdue} ideas need their outcome`}><span data-testid="ideas-overdue">The day to decide has passed. Open {log.overdue === 1 ? "it" : "each one"} and add what happened, also if you were wrong.</span></StateNotice> : null}
      {empty ? null : <Ideas log={log} />}
      {log.statistics ? <IdeaFigures block={log.statistics} overdue={log.overdue} /> : empty ? null : <Panel title="How your ideas turned out"><p className="ui m-0 text-sm text-fg-muted">Figures appear here once an idea has an outcome.</p></Panel>}
      {empty ? null : <p className="ui m-0 text-xs text-fg-muted" data-testid="ideas-source">You typed these ideas and prices; they are not checked against a price source. An idea is not a recommendation and creates no order.</p>}
    </div>
  );
}
