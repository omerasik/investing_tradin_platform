"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { WATCHLIST_COOKIE, parseWatchlist, serializeWatchlist, toggleWatch } from "../../lib/research-screener";

function readCookie(): string[] {
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${WATCHLIST_COOKIE}=`));
  return parseWatchlist(hit ? hit.slice(WATCHLIST_COOKIE.length + 1) : undefined);
}

/** Adds or removes one instrument in the local watch list (a plain cookie in this browser; nothing is sent or stored server-side). */
export function WatchButton({ instrumentId, symbol, watched }: { instrumentId: string; symbol: string; watched: boolean }) {
  const router = useRouter();
  const [pending, startTransition] = React.useTransition();
  const onClick = () => {
    const next = toggleWatch(readCookie(), instrumentId);
    const secure = window.location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `${WATCHLIST_COOKIE}=${serializeWatchlist(next)}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`;
    startTransition(() => router.refresh());
  };
  return (
    <button type="button" className="sc-watch" onClick={onClick} disabled={pending} aria-pressed={watched}
      aria-label={`${watched ? "Remove" : "Add"} ${symbol} ${watched ? "from" : "to"} local watch list`} data-testid={`watch-${symbol}`}>
      {watched ? "★" : "☆"}
    </button>
  );
}
