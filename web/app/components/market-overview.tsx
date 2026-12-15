"use client";

import React, { useSyncExternalStore } from "react";
import Link from "next/link";
import { ChartCandlestick, Star } from "lucide-react";
import { buttonClass } from "./ui/button";
import { cn } from "../lib/cn";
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
    <div className="table-scroll scroll-thin" tabIndex={0} role="region" aria-label="Market overview">
      <table className="wt ui">
        <caption className="ui border-b border-line-subtle px-3 py-2 text-left text-2xs text-fg-subtle">
          Catalogued datasets. Last bar is the stored bar close, not a live quote. Starred rows form a local list of datasets kept only in this browser.
        </caption>
        <thead>
          <tr>
            <th scope="col" className="w-10"><span className="sr-only">Local list</span><Star aria-hidden="true" className="size-3" /></th>
            <th scope="col">Instrument</th><th scope="col">Evidence class</th>
            <th scope="col">Last bar (UTC)</th><th scope="col" className="r">Age at render</th><th scope="col">Timeframes</th>
            <th scope="col">Claim ceiling</th><th scope="col"><span className="sr-only">Chart</span></th>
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
                    className={buttonClass({ variant: "ghost", size: "icon", className: cn("size-7", isWatched && "text-warning-fg") })}
                    aria-label={`${isWatched ? "Remove" : "Add"} ${row.instrument} ${isWatched ? "from" : "to"} local dataset list`}>
                    <Star aria-hidden="true" className={cn("size-3.5", isWatched && "fill-current")} />
                  </button>
                </td>
                <td className="whitespace-nowrap">
                  <span className="font-semibold">{row.instrument}</span>
                  {row.window ? <small className="num ml-2 text-2xs text-fg-subtle">{row.window}</small> : null}
                </td>
                <td><span className={EVIDENCE_CLASS_BADGE[kind]}>{EVIDENCE_CLASS_LABEL[kind]}</span></td>
                <td className="num whitespace-nowrap font-mono text-2xs">{utcText(row.lastBarAt)}</td>
                <td className="num r whitespace-nowrap">{row.ageText}</td>
                <td className="whitespace-nowrap">{row.timeframes.length ? row.timeframes.join(", ") : "none declared"}</td>
                <td><code className="text-2xs text-fg-muted">{row.tierCeiling}</code></td>
                <td className="whitespace-nowrap text-right">
                  <Link href={`/chart?series=${encodeURIComponent(row.key)}`} className="ui inline-flex items-center gap-1 text-xs font-medium text-accent-fg hover:underline">
                    <ChartCandlestick aria-hidden="true" className="size-3.5" />Open chart
                  </Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
