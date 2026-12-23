import React from "react";
import type { TimingSource } from "../lib/data-access";
import { lagWords, timingReason, timingWords } from "../lib/data-language";
import { DataTable } from "./data-table";

/** Sources that can prove the same thing in the same way, in the order they were given. */
function grouped(sources: TimingSource[]): TimingSource[][] {
  const groups = new Map<string, TimingSource[]>();
  for (const source of sources) {
    const key = [source.tier_ceiling, source.tier_ceiling_reason, source.publication_lag_state].join("|");
    groups.set(key, [...(groups.get(key) ?? []), source]);
  }
  return [...groups.values()];
}

/** The most the timestamps of each source can prove. A ceiling is not a verdict on a dataset. */
export function TimingSourcesTable({ sources }: { sources: TimingSource[] }) {
  return (
    <DataTable caption="Price sources and what their times can prove" captionHidden ariaLabel="Price sources" className="mb-0">
      <thead><tr><th scope="col">Best proof of time</th><th scope="col">Sources</th><th scope="col">Publication delay</th></tr></thead>
      <tbody>
        {grouped(sources).map((group) => {
          const [first] = group;
          const timing = timingWords(first.tier_ceiling);
          return (
            <tr key={first.source_id} data-tier={first.tier_ceiling} className="align-top">
              <th scope="row" className="min-w-52">
                <span title={`${first.tier_ceiling} (${first.timing_authority})`}>{timing.label}</span>
                <span className="block text-xs font-normal text-fg-muted" title={first.tier_ceiling_reason ?? undefined}>{first.tier_ceiling_reason ? timingReason(first.tier_ceiling_reason) : timing.meaning}</span>
              </th>
              <td className="min-w-64">
                {group.map((source) => (
                  <div key={source.source_id} title={`Source ${source.source_id}${source.timing_contract_hash ? `, timing rule ${source.timing_contract_hash}` : ", no timing rule registered"}`}>{source.label}</div>
                ))}
              </td>
              <td title={first.publication_lag_state}>{lagWords(first.publication_lag_state)}</td>
            </tr>
          );
        })}
      </tbody>
    </DataTable>
  );
}
