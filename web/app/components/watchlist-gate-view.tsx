import React from "react";
import { WATCHLIST_STUB_BANNER, WATCHLIST_UNRESOLVED_CODES, type WatchlistGate } from "../lib/watchlist-gate";

export function WatchlistStubBanner() {
  return <p className="panel" role="note" data-watchlist-banner><strong>{WATCHLIST_STUB_BANNER}</strong></p>;
}

/** Read-only OR-9 gate status. It cannot select, approve or watch anything. */
export function WatchlistGateView({ gate }: { gate: WatchlistGate | null }) {
  return (
    <>
      <section className="panel" aria-label="OR-9 gate status" data-watchlist-gate={gate?.status ?? "UNAVAILABLE"}>
        <h2>Owner review point OR-9</h2>
        {gate ? (
          <dl className="key-value-grid">
            <div><dt>Topic</dt><dd>{gate.topic}</dd></div>
            <div><dt>Status</dt><dd><span className={gate.status === "OPEN" ? "badge badge-warning" : "badge badge-available"}><strong>{gate.status}</strong></span></dd></div>
            <div><dt>Recorded evidence</dt><dd>{gate.evidence}</dd></div>
          </dl>
        ) : (
          <p className="empty-state">UNAVAILABLE: the OR-9 gate could not be read from the research terminal overview. It is not assumed satisfied.</p>
        )}
      </section>
      <section className="panel" aria-label="What closes OR-9">
        <h2>What keeps a watch list unresolved</h2>
        <p><small>The terminal overview reports only OPEN or SATISFIED, so this page cannot say which of these applies. Neither is ever defaulted.</small></p>
        <ul aria-label="Unresolved codes">
          {WATCHLIST_UNRESOLVED_CODES.map((entry) => (
            <li key={entry.code} data-unresolved-code={entry.code}><code>{entry.code}</code> — {entry.meaning}</li>
          ))}
        </ul>
        <p><small>Selecting and approving candidates is an owner decision recorded outside this view. Watching never lifts authority: every signal stays NOT_VALIDATED_RESEARCH_WATCH.</small></p>
      </section>
    </>
  );
}
