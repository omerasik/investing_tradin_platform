import React from "react";
import { Panel, TechnicalDetails } from "./ui/panel";
import { WATCHLIST_STUB_BANNER, WATCHLIST_UNRESOLVED_CODES, type WatchlistGate } from "../lib/watchlist-gate";

/** Read-only state of owner review point OR-9: which strategy signals are followed. It cannot select, approve or watch anything. */
export function WatchlistGateView({ gate, problem }: { gate: WatchlistGate | null; problem?: string | null }) {
  const open = gate?.status === "OPEN";
  return (
    <Panel title="Strategy signals" description="Following a strategy's signals is a separate decision of the owner, recorded outside this page." className="mt-6"
      aria-label="OR-9 gate status" data-watchlist-gate={gate?.status ?? "UNAVAILABLE"}
      actions={gate ? <span className={open ? "badge badge-warning" : "badge badge-available"}>{open ? "Not decided" : "Decided"}</span> : <span className="badge badge-neutral">Not known</span>}>
      <p className="ui m-0 max-w-[80ch] text-sm text-fg">
        {!gate ? "Whether this was decided could not be read, and it is not assumed satisfied."
          : open ? "No strategy signal is being followed. The owner has not yet chosen and approved which ones to follow."
            : "The owner recorded which strategy signals to follow. That does not approve any of them for trading."}
      </p>
      {problem ? <p className="ui m-0 mt-2 text-sm text-fg-muted" role="status">{problem}</p> : null}
      <p className="ui m-0 mt-2 text-xs text-fg-muted" role="note" data-watchlist-banner>{WATCHLIST_STUB_BANNER}</p>
      <TechnicalDetails summary="Record details" className="mt-4">
        {gate ? <p className="m-0">Review point OR-9: {gate.topic}. Status <code>{gate.status}</code>, {gate.evidence}.</p> : <p className="m-0">Review point OR-9 is unavailable.</p>}
        <p className="mb-1 mt-3">A list stays open for one of these reasons. The record does not say which applies.</p>
        <ul aria-label="Unresolved codes" className="m-0 list-disc pl-4">
          {WATCHLIST_UNRESOLVED_CODES.map((entry) => <li key={entry.code} data-unresolved-code={entry.code}>{entry.meaning} <code className="break-words text-xs">{entry.code}</code></li>)}
        </ul>
        <p className="mb-0 mt-3">Every followed signal stays <code className="break-words">NOT_VALIDATED_RESEARCH_WATCH</code>.</p>
      </TechnicalDetails>
    </Panel>
  );
}
