"use client";

import React, { useSyncExternalStore } from "react";
import Link from "next/link";
import { EVIDENCE_CLASS_BADGE, EVIDENCE_CLASS_LABEL, evidenceClass } from "../lib/evidence-class";
import {
  WATCHLIST_STORAGE_KEY,
  parseWatchlist,
  toggleWatch,
  type OverviewRow,
} from "../lib/terminal-overview";

const LOCAL_EVENT = "trade-platform-local-watchlist";
function readStored(): string | null {
  try { return window.localStorage.getItem(WATCHLIST_STORAGE_KEY); } catch { return null; }
}
function subscribeStorage(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  window.addEventListener(LOCAL_EVENT, onChange);
  return () => { window.removeEventListener("storage", onChange); window.removeEventListener(LOCAL_EVENT, onChange); };
}

function utcText(value: string | null): string {
  if (!value) return "UNAVAILABLE";
  const instant = new Date(value);
  return Number.isNaN(instant.valueOf()) ? "UNAVAILABLE" : instant.toISOString().replace(".000Z", "Z");
}

/**
 * Compact table of catalogued datasets. The star list is a browser-local list of datasets (localStorage only):
 * no server state, no prices, and it never feeds any decision or order path.
 */
export function MarketOverview({ rows, unavailableText }: { rows: OverviewRow[]; unavailableText?: string }) {
  const raw = useSyncExternalStore(subscribeStorage, readStored, () => null);
  const watched = parseWatchlist(raw);
  function toggle(key: string) {
    const next = toggleWatch(watched, key);
    try {
      window.localStorage.setItem(WATCHLIST_STORAGE_KEY, JSON.stringify(next));
      window.dispatchEvent(new Event(LOCAL_EVENT));
    } catch { /* storage blocked */ }
  }
  if (rows.length === 0) return <p className="empty-state">{unavailableText ?? "No chartable dataset is catalogued."}</p>;
  const ordered = [...rows].sort((a, b) => Number(watched.includes(b.key)) - Number(watched.includes(a.key)));
  return (
    <div className="data-table-container" tabIndex={0} role="region" aria-label="Market overview">
      <table className="data-table">
        <caption className="data-table-caption">
          Catalogued datasets. Last bar is the stored bar close, not a live quote. Starred rows form a local list of datasets kept only in this browser.
        </caption>
        <thead>
          <tr>
            <th scope="col">Local list</th><th scope="col">Instrument</th><th scope="col">Evidence class</th>
            <th scope="col">Last bar (UTC)</th><th scope="col">Age at render</th><th scope="col">Timeframes</th>
            <th scope="col">Claim ceiling</th><th scope="col">Chart</th>
          </tr>
        </thead>
        <tbody>
          {ordered.map((row) => {
            const kind = evidenceClass(row.classification, row.syntheticFlag);
            const isWatched = watched.includes(row.key);
            return (
              <tr key={row.key}>
                <td>
                  <button type="button" aria-pressed={isWatched} onClick={() => toggle(row.key)}
                    aria-label={`${isWatched ? "Remove" : "Add"} ${row.instrument} ${isWatched ? "from" : "to"} local dataset list`}>
                    {isWatched ? "★" : "☆"}
                  </button>
                </td>
                <td>{row.instrument}{row.window ? <small> {row.window}</small> : null}</td>
                <td><span className={EVIDENCE_CLASS_BADGE[kind]}>{EVIDENCE_CLASS_LABEL[kind]}</span></td>
                <td>{utcText(row.lastBarAt)}</td>
                <td>{row.ageText}</td>
                <td>{row.timeframes.length ? row.timeframes.join(", ") : "none declared"}</td>
                <td><code>{row.tierCeiling}</code></td>
                <td><Link href={`/chart?series=${encodeURIComponent(row.key)}`}>Open chart</Link></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
