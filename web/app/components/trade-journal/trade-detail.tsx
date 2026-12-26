"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { formatPrice, formatRatio, readableTimestamp, trimDecimal } from "../../lib/format-decimal";
import { journalRefusal, type JournalRevision } from "../../lib/trade-journal";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { Panel, StateNotice } from "../ui/panel";
import { Term } from "../ui/tip";
import { day, Result } from "./journal-figures";
import { RemoveItem } from "../revision-log";
import { JournalFormView } from "./journal-form";

const STATUS = { OPEN: "Open", CLOSED: "Closed", VOIDED: "Removed" } as const;
const none = (text: string) => <span className="text-fg-muted">{text}</span>;

/** What one version changed against the one before it, in the words of the form. */
function changes(row: JournalRevision, before: JournalRevision | undefined): string {
  if (!before) return row.exit_date ? "Recorded, already closed" : "Recorded";
  if (row.status === "VOIDED") return `Removed: ${row.void_reason}`;
  const words: [keyof JournalRevision, string][] = [
    ["instrument_name", "name"], ["currency", "currency"], ["direction", "direction"], ["quantity", "quantity"], ["entry_date", "entry date"], ["entry_price", "entry price"],
    ["stop_price", "stop"], ["setup", "setup"], ["reason", "reason"], ["exit_date", "exit date"], ["exit_price", "exit price"], ["fees", "fees"], ["followed_plan", "plan answer"], ["lesson", "lesson"],
  ];
  const ended = row.status === "CLOSED" && before.status === "OPEN"; const reopened = row.status === "OPEN" && before.status === "CLOSED";
  const changed = words.filter(([field]) => row[field] !== before[field] && !((ended || reopened) && ["exit_date", "exit_price", "fees", "followed_plan", "lesson"].includes(field))).map(([, word]) => word);
  return [ended ? "Closed" : reopened ? "Opened again" : null, changed.length ? `Changed ${changed.join(", ")}` : null].filter(Boolean).join(". ") || "Saved without a change";
}

export function TradeDetail({ revisions, today }: { revisions: JournalRevision[]; today: string }) {
  const router = useRouter();
  const trade = revisions[revisions.length - 1];
  const [mode, setMode] = useState<"CLOSE" | "CHANGE" | "REMOVE" | null>(null);
  const facts: [React.ReactNode, React.ReactNode][] = [
    ["Direction", trade.direction === "LONG" ? "Bought first" : "Sold first"],
    ["Quantity", <span key="q" className="num">{trimDecimal(trade.quantity)}</span>],
    ["Entry", <span key="e"><span className="num" title={trade.entry_price}>{formatPrice(trade.entry_price)}</span>, {day(trade.entry_date)}</span>],
    ["Stop", trade.stop_price ? <span key="s" className="num" title={trade.stop_price}>{formatPrice(trade.stop_price)}</span> : none("None")],
    ["Risk at the stop, before fees", trade.planned_risk ? <span key="k" className="num" title={trade.planned_risk}>{formatRatio(trade.planned_risk)} {trade.currency}</span> : none("Needs a stop")],
    ["Setup", trade.setup ?? none("Not named")],
    ["Exit", trade.exit_price ? <span key="x"><span className="num" title={trade.exit_price}>{formatPrice(trade.exit_price)}</span>, {day(trade.exit_date)}</span> : none("Still open")],
    ["Fees", trade.fees ? <span key="f" className="num">{formatRatio(trade.fees)}</span> : none("Known when it is closed")],
  ];
  const saved = () => { setMode(null); router.refresh(); };
  return (
    <div className="flex flex-col gap-5">
      {trade.status === "VOIDED" ? <StateNotice tone="warning" title="This trade was removed">{trade.void_reason} It does not count in your figures.</StateNotice> : null}
      {mode === "CLOSE" || mode === "CHANGE" ? (
        <Panel title={mode === "CLOSE" ? "Close this trade" : "Change this trade"} description="The earlier version stays in the history below.">
          <JournalFormView key={`${mode}-${trade.revision}`} trade={trade} startClosed={mode === "CLOSE"} setups={[]} today={today} onDone={saved} onCancel={() => setMode(null)} />
        </Panel>
      ) : mode === "REMOVE" ? <Panel title="Remove this trade"><RemoveItem api="/api/personal-trade-journal" item={{ trade_id: trade.trade_id, expected_revision: trade.revision }} noun="trade" back="/trade-journal" refusal={journalRefusal} onCancel={() => setMode(null)}>
          The trade disappears from your list and your figures. Its history stays stored. Removing it cannot be undone. Remove a trade only if it never happened or was entered twice, not because it lost money.
        </RemoveItem></Panel>
        : trade.status !== "VOIDED" ? (
          <div className="flex flex-wrap gap-2">
            {trade.status === "OPEN" ? <Button variant="primary" onClick={() => setMode("CLOSE")} data-testid="trade-close">Close trade</Button> : null}
            <Button onClick={() => setMode("CHANGE")} data-testid="trade-change">Change</Button>
            <Button variant="ghost" onClick={() => setMode("REMOVE")} data-testid="trade-remove">Remove</Button>
          </div>
        ) : null}
      <Panel title={STATUS[trade.status]} bodyClassName="p-0" data-testid="trade-facts">
        {trade.net_result !== null ? (
          <div className="flex flex-wrap gap-x-12 gap-y-3 px-5 pb-4 pt-5">
            <div><p className="ui m-0 text-sm text-fg-muted">Result after fees</p><p className="ui m-0 mt-1 text-2xl font-semibold" data-testid="trade-result"><Result value={trade.net_result} unit={` ${trade.currency}`} /></p></div>
            <div><p className="ui m-0 text-sm text-fg-muted"><Term id="r-multiple">Result in R</Term></p><p className="ui m-0 mt-1 text-lg font-semibold"><Result value={trade.r_multiple} missing="Needs a stop" /></p></div>
          </div>
        ) : null}
        <dl className={`ui m-0 grid grid-cols-2 gap-x-6 gap-y-4 px-5 py-4 md:grid-cols-4 ${trade.net_result !== null ? "border-t border-line-subtle" : ""}`}>
          {facts.map(([label, value], index) => <div key={index} className="min-w-0"><dt className="ui text-xs text-fg-muted">{label}</dt><dd className="ui m-0 mt-0.5 break-words text-sm font-medium text-fg">{value}</dd></div>)}
        </dl>
        <div className="flex flex-col gap-4 border-t border-line-subtle px-5 py-4 text-sm">
          <div><h3 className="ui m-0 text-xs font-medium text-fg-muted">Why you entered</h3><p translate="no" className="ui m-0 mt-1 max-w-[80ch] whitespace-pre-wrap break-words text-fg">{trade.reason}</p></div>
          {trade.exit_date ? <div><h3 className="ui m-0 text-xs font-medium text-fg-muted">Did you follow your plan?</h3><p className="ui m-0 mt-1 text-fg">{trade.followed_plan === null ? none("Not answered") : trade.followed_plan ? "Yes" : "No"}</p></div> : null}
          {trade.lesson ? <div><h3 className="ui m-0 text-xs font-medium text-fg-muted">What you learned</h3><p translate="no" className="ui m-0 mt-1 max-w-[80ch] whitespace-pre-wrap break-words text-fg">{trade.lesson}</p></div> : null}
        </div>
      </Panel>
      <Panel title="History" description="Every version is kept. None can be edited or deleted." bodyClassName="p-0">
        <DataTable caption="Versions of this trade" captionHidden testId="trade-history" className="mb-0 rounded-none border-0">
          <thead><tr><th scope="col">Saved</th><th scope="col">What happened</th><th scope="col" className="!text-right">Stop</th><th scope="col" className="!text-right">Result</th></tr></thead>
          <tbody>{revisions.map((row, index) => (
            <tr key={row.revision}>
              <th scope="row" className="whitespace-nowrap font-medium">{readableTimestamp(row.recorded_at)?.text ?? row.recorded_at}</th>
              <td className="whitespace-normal">{changes(row, revisions[index - 1])}{index > 0 && row.reason !== revisions[index - 1].reason ? <span className="block text-xs text-fg-muted">Before: {revisions[index - 1].reason}</span> : null}</td>
              <td className="num text-right">{row.stop_price ? formatPrice(row.stop_price) : none("None")}</td>
              <td className="text-right"><Result value={row.net_result} /></td>
            </tr>
          ))}</tbody>
        </DataTable>
      </Panel>
    </div>
  );
}
