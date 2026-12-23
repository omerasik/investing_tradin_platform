"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { formatPrice, trimDecimal } from "../../lib/format-decimal";
import { hindsightNotes, type Journal, type PlannedTrade } from "../../lib/trade-journal";
import { DataTable } from "../data-table";
import { Button, buttonClass } from "../ui/button";
import { Panel } from "../ui/panel";
import { Term } from "../ui/tip";
import { day, JournalFigures, Result } from "./journal-figures";
import { JournalFormView } from "./journal-form";

function Trades({ journal }: { journal: Journal }) {
  const last = Math.min(journal.offset + journal.trades.length, journal.total);
  const at = (offset: number) => (offset > 0 ? `/trade-journal?from=${offset}` : "/trade-journal");
  return (
    <Panel title="Trades" description={`${journal.open} open, ${journal.total - journal.open} closed. Open trades come first.`} bodyClassName="p-0">
      <DataTable caption="Trades" captionHidden testId="journal-table" className="mb-0 rounded-none border-0">
        <thead><tr>
          <th scope="col">Traded</th><th scope="col">Direction</th><th scope="col">Setup</th><th scope="col">Entry</th><th scope="col">Exit</th>
          <th scope="col" className="!text-right">Quantity</th><th scope="col" className="!text-right">Result</th><th scope="col" className="!text-right"><Term id="r-multiple" align="end">R</Term></th>
        </tr></thead>
        <tbody>{journal.trades.map((trade) => {
          const notes = hindsightNotes(trade);
          return (
            <tr key={trade.trade_id} data-testid={`trade-${trade.instrument_name}`}>
              <th scope="row"><Link href={`/trade-journal/${trade.trade_id}`} className="font-semibold">{trade.instrument_name}</Link>{notes.map((note) => <span key={note} className="block whitespace-normal text-2xs font-normal text-fg-muted">{note}</span>)}</th>
              <td>{trade.direction === "LONG" ? "Bought first" : "Sold first"}</td>
              <td>{trade.setup ?? <span className="text-fg-muted">–</span>}</td>
              <td className="whitespace-nowrap"><span className="num" title={trade.entry_price}>{formatPrice(trade.entry_price)}</span><span className="block text-xs text-fg-muted">{day(trade.entry_date)}</span></td>
              <td className="whitespace-nowrap">{trade.exit_price === null ? <span className="font-medium text-fg">Open</span> : <><span className="num" title={trade.exit_price}>{formatPrice(trade.exit_price)}</span><span className="block text-xs text-fg-muted">{day(trade.exit_date)}</span></>}</td>
              <td className="num text-right">{trimDecimal(trade.quantity)}</td>
              <td className="text-right"><Result value={trade.net_result} unit={` ${trade.currency}`} /></td>
              <td className="text-right"><Result value={trade.r_multiple} missing={trade.exit_date === null ? "–" : "No stop"} /></td>
            </tr>
          );
        })}</tbody>
      </DataTable>
      {journal.total > journal.limit ? (
        <nav aria-label="Pages of trades" className="flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle px-4 py-2.5 text-sm text-fg-muted">
          <span>{journal.trades.length ? `${journal.offset + 1} to ${last}` : "None"} of {journal.total}</span>
          <span className="flex gap-2">
            {journal.offset > 0 ? <Link className={buttonClass()} href={at(Math.max(0, journal.offset - journal.limit))}>Newer</Link> : null}
            {last < journal.total ? <Link className={buttonClass()} href={at(journal.offset + journal.limit)}>Older</Link> : null}
          </span>
        </nav>
      ) : null}
    </Panel>
  );
}

export function JournalWorkspace({ journal, today, planned = null }: { journal: Journal; today: string; planned?: PlannedTrade | null }) {
  const router = useRouter();
  const empty = journal.total === 0;
  const [plan, setPlan] = useState(planned);
  const [writing, setWriting] = useState(planned !== null); const [saved, setSaved] = useState(false);
  const setups = [...new Set([...journal.trades.map((trade) => trade.setup), ...journal.statistics.flatMap((block) => block.by_setup.map((group) => group.name))])].filter((name): name is string => name !== null).sort();
  // The plan leaves the address with the form, so a reload does not offer a trade that is already saved.
  const close = () => { setWriting(false); if (plan) { setPlan(null); router.replace("/trade-journal", { scroll: false }); } };
  return (
    <div className="flex flex-col gap-5">
      {writing ? (
        <Panel title="Record a trade">
          {plan ? <p className="ui m-0 mb-4 max-w-[75ch] text-sm text-fg-muted" data-testid="journal-from-plan">Filled in from your plan. Nothing is saved yet: put in the quantity and price you really got, and add the rest. Your targets are not carried over; write them into your reason if you want to keep them.</p> : null}
          <JournalFormView planned={plan} setups={setups} today={today} onCancel={close} onDone={() => { close(); setSaved(true); router.refresh(); }} />
        </Panel>
      ) : empty ? (
        <Panel title="Your first trade">
          <p className="ui m-0 mb-3 max-w-[70ch] text-sm text-fg-muted">Write down a trade when you enter it: what, how much, where your stop is and why. Add the exit when it is over. After some trades you see which of your ideas make money and which only feel good.</p>
          <Button variant="primary" onClick={() => { setSaved(false); setWriting(true); }} data-testid="journal-new"><Plus aria-hidden="true" />Record a trade</Button>
        </Panel>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={() => { setSaved(false); setWriting(true); }} data-testid="journal-new"><Plus aria-hidden="true" />Record a trade</Button>
          {saved ? <p role="status" className="ui m-0 text-sm text-fg">Trade saved.</p> : null}
        </div>
      )}
      {empty ? null : <Trades journal={journal} />}
      {journal.statistics.map((block) => <JournalFigures key={block.currency} block={block} />)}
      {empty || journal.statistics.length ? null : <Panel title="Results"><p className="ui m-0 text-sm text-fg-muted">Results appear here once a trade is closed.</p></Panel>}
      {empty ? null : <p className="ui m-0 text-xs text-fg-muted" data-testid="journal-source">You typed these trades; they are not checked against a broker. They are kept apart from backtests and paper trading.</p>}
    </div>
  );
}
