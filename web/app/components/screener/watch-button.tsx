"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { Star } from "lucide-react";
import { cn } from "../../lib/cn";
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
    <button type="button" className="ui grid size-7 shrink-0 cursor-pointer place-items-center rounded-sm border-0 bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg" onClick={onClick} disabled={pending} aria-pressed={watched}
      aria-label={`${watched ? "Remove" : "Add"} ${symbol} ${watched ? "from" : "to"} local watch list`} data-testid={`watch-${symbol}`}>
      <Star aria-hidden="true" className={cn("size-4", watched && "fill-current text-accent-fg")} />
    </button>
  );
}
