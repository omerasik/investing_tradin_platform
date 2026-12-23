"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { Star } from "lucide-react";
import { cn } from "../../lib/cn";
import { buttonClass } from "../ui/button";
import { MAX_WATCHLIST, WATCHLIST_COOKIE, parseWatchlist, serializeWatchlist, toggleWatch } from "../../lib/research-screener";

function readCookie(): string[] {
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${WATCHLIST_COOKIE}=`));
  return parseWatchlist(hit ? hit.slice(WATCHLIST_COOKIE.length + 1) : undefined);
}

function writeCookie(ids: string[]) {
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${WATCHLIST_COOKIE}=${serializeWatchlist(ids)}; Path=/; Max-Age=${ids.length ? 31536000 : 0}; SameSite=Lax${secure}`;
}

/** Null on success, otherwise what to tell the reader. Nothing is assumed saved without the server's answer. */
async function save(instrumentIds: string[], watched: boolean): Promise<string | null> {
  try {
    const response = await fetch("/api/personal-watchlist", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ instrument_ids: instrumentIds, watched }),
    });
    if (response.ok) return null;
    const detail = ((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
    return detail === "watchlist_is_full" ? `Not saved: the watch list holds at most ${MAX_WATCHLIST} instruments.` : "Not saved. Try again.";
  } catch {
    return "Not saved. Try again.";
  }
}

/** Stars one instrument: in the saved list when the platform can keep it, otherwise in a cookie of this browser. */
export function WatchButton({ instrumentId, symbol, watched, saved }: { instrumentId: string; symbol: string; watched: boolean; saved: boolean }) {
  const router = useRouter();
  const [pending, startTransition] = React.useTransition();
  const [problem, setProblem] = React.useState<string | null>(null);
  const onClick = () => startTransition(async () => {
    if (saved) {
      const failed = await save([instrumentId], !watched);
      setProblem(failed);
      if (failed) return;
    } else writeCookie(toggleWatch(readCookie(), instrumentId));
    startTransition(() => router.refresh());
  });
  return (
    <>
      <button type="button" className="ui grid size-7 shrink-0 cursor-pointer place-items-center rounded-sm border-0 bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg" onClick={onClick} disabled={pending} aria-pressed={watched}
        aria-label={`${watched ? "Remove" : "Add"} ${symbol} ${watched ? "from" : "to"} watch list`} data-testid={`watch-${symbol}`}>
        <Star aria-hidden="true" className={cn("size-4", watched && "fill-current text-accent-fg")} />
      </button>
      {problem ? <span role="alert" className="block text-2xs text-negative-fg">{problem}</span> : null}
    </>
  );
}

/** Moves stars kept in this browser into the saved list; the cookie is cleared only after the server saved them. */
export function MoveBrowserStars({ instrumentIds }: { instrumentIds: string[] }) {
  const router = useRouter();
  const [pending, startTransition] = React.useTransition();
  const [problem, setProblem] = React.useState<string | null>(null);
  const onClick = () => startTransition(async () => {
    const failed = await save(instrumentIds, true);
    setProblem(failed);
    if (failed) return;
    writeCookie([]);
    startTransition(() => router.refresh());
  });
  return (
    <p className="m-0 border-b border-line-subtle px-4 py-2 text-sm">
      <button type="button" className={buttonClass()} onClick={onClick} disabled={pending} data-testid="move-stars">
        Save {instrumentIds.length} star{instrumentIds.length === 1 ? "" : "s"} kept in this browser
      </button>
      {problem ? <span role="alert" className="ml-2 text-negative-fg">{problem}</span> : null}
    </p>
  );
}
