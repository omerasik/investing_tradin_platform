import React from "react";
import Link from "next/link";
import { buttonClass } from "./ui/button";

const STEP = buttonClass({ size: "sm" });

export function Pagination({
  limit,
  offset,
  returned,
  hasMore,
  basePath,
  searchParams = {},
  offsetParam = "offset",
  limitParam = "limit",
}: {
  limit: number;
  offset: number;
  returned: number;
  hasMore: boolean;
  basePath: string;
  searchParams?: Record<string, string | undefined>;
  /** Query-string key to write the page offset under. Defaults to "offset"; pages with
   * more than one independent bounded list (e.g. /investments' thesis + portfolio
   * discovery tables) pass a distinct name per list so paging one never clobbers the
   * other's position. */
  offsetParam?: string;
  /** Query-string key to write the page size under. Defaults to "limit". */
  limitParam?: string;
}) {
  const currentStart = offset + 1;
  const currentEnd = offset + returned;

  const prevOffset = Math.max(0, offset - limit);
  const nextOffset = offset + limit;

  function buildUrl(targetOffset: number): string {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(searchParams)) {
      if (v !== undefined && v !== "") params.set(k, v);
    }
    params.set(offsetParam, String(targetOffset));
    params.set(limitParam, String(limit));
    return `${basePath}?${params.toString()}`;
  }

  return (
    <nav className="ui flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs text-fg-muted" aria-label="Table Pagination">
      <div className="num">
        {returned > 0 ? (
          <span>
            Showing <strong className="font-medium text-fg">{currentStart}</strong> &ndash;{" "}
            <strong className="font-medium text-fg">{currentEnd}</strong>
          </span>
        ) : (
          <span>No records</span>
        )}
      </div>

      <div className="flex gap-1.5">
        {offset > 0 ? (
          <Link href={buildUrl(prevOffset)} className={STEP} aria-label="Previous Page">
            &larr; Previous
          </Link>
        ) : (
          <button type="button" className={STEP} disabled aria-disabled="true">
            &larr; Previous
          </button>
        )}

        {hasMore ? (
          <Link href={buildUrl(nextOffset)} className={STEP} aria-label="Next Page">
            Next &rarr;
          </Link>
        ) : (
          <button type="button" className={STEP} disabled aria-disabled="true">
            Next &rarr;
          </button>
        )}
      </div>
    </nav>
  );
}
