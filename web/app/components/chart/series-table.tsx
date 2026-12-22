import React from "react";
import Link from "next/link";
import { OriginBadge, When } from "../browse";

/** One catalogued series as the chart page lists it. Every field is copied from the catalogue or its sealed dataset. */
export type SeriesRow = {
  key: string; href: string; name: string; source: string; classification: string | null; syntheticFlag: boolean;
  lastBarAt: string | null; age: string | null; timeframes: string[]; ceiling: string;
};

export function SeriesTable({ rows, selectedKey }: { rows: SeriesRow[]; selectedKey?: string }) {
  return (
    <div className="table-scroll scroll-thin" tabIndex={0} role="region" aria-label="All series">
      <table className="wt">
        <thead>
          <tr>
            <th scope="col">Series</th><th scope="col">Data</th><th scope="col">Last bar (UTC)</th>
            <th scope="col">Candles</th><th scope="col">Claim ceiling</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} aria-current={row.key === selectedKey ? "true" : undefined}>
              <td className="min-w-48">
                <Link href={row.href} aria-current={row.key === selectedKey ? "page" : undefined} className="ui font-medium text-fg hover:underline">{row.name}</Link>
                <span className="block text-xs text-fg-subtle">{row.key === selectedKey ? "Shown above. " : ""}{row.source}</span>
              </td>
              <td><OriginBadge classification={row.classification} syntheticFlag={row.syntheticFlag} /></td>
              <td><When value={row.lastBarAt} missing="Not stated" />{row.age ? <span className="block text-xs text-fg-subtle">{row.age} ago</span> : null}</td>
              <td className="whitespace-nowrap">{row.timeframes.length ? row.timeframes.join(", ") : "Bar length not declared"}</td>
              <td><code className="text-xs text-fg-muted">{row.ceiling}</code></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
