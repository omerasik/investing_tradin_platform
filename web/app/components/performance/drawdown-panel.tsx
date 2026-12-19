import React from "react";
import { KeyValueGrid } from "../key-value-grid";
import { DataTable } from "../data-table";
import { ExactValue, ExactValuesDetails } from "../trade-explorer/exact-value";
import { plotNumber, type DrawdownEpisode, type DrawdownSection } from "../../lib/performance-analytics";

const SHOWN = 25;

/** Episodes, deepest first. */
export function deepestFirst(episodes: readonly DrawdownEpisode[]): DrawdownEpisode[] {
  return [...episodes].sort((a, b) => (plotNumber(a.depth) ?? 0) - (plotNumber(b.depth) ?? 0) || a.peak_bar_index - b.peak_bar_index);
}

export function DrawdownPanel({ drawdown }: { drawdown: DrawdownSection }) {
  const episodes = drawdown.episodes ?? [];
  const sorted = deepestFirst(episodes);
  const dated = sorted.some((e) => e.trough_date !== undefined);
  return (
    <div data-testid="drawdown-analysis">
      <KeyValueGrid columns={4} items={[
        { key: "max", label: "Max drawdown", value: <ExactValue exact={drawdown.max_drawdown} kind="percent" label="max drawdown" signed /> },
        { key: "cur", label: "Current drawdown", value: <ExactValue exact={drawdown.current_drawdown} kind="percent" label="current drawdown" signed /> },
        { key: "long", label: "Longest underwater (bars)", value: drawdown.longest_underwater_bars ?? "UNAVAILABLE" },
        { key: "now", label: "Underwater now (bars)", value: drawdown.current_underwater_bars ?? "UNAVAILABLE" },
        { key: "tuf", label: "Time underwater", value: <ExactValue exact={drawdown.time_underwater_fraction} kind="percent" label="time underwater fraction" /> },
        { key: "ulcer", label: "Ulcer index", value: <ExactValue exact={drawdown.ulcer_index} kind="percent" label="ulcer index" /> },
        { key: "eps", label: "Episodes", value: drawdown.episode_count ?? "UNAVAILABLE" },
        { key: "eq", label: "Final equity (× initial)", value: <ExactValue exact={drawdown.final_equity} kind="equity" label="final equity" /> },
      ]} />
      {episodes.length === 0 ? <p className="empty-notice" data-testid="no-drawdown-episodes">No drawdown episode: equity never fell below its running peak.</p> : (
        <>
          <DataTable caption={`Drawdown episodes, deepest first (${Math.min(SHOWN, sorted.length)} of ${sorted.length})`} ariaLabel="Drawdown episodes">
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col" className="r">Depth</th>
                <th scope="col" className="r">Peak (bar)</th>
                <th scope="col" className="r">Trough (bar)</th>
                <th scope="col" className="r">Recovered (bar)</th>
                <th scope="col" className="r">Peak → trough</th>
                <th scope="col" className="r">Trough → recovery</th>
                <th scope="col" className="r">Underwater</th>
                {dated ? <th scope="col">Peak → trough → recovery (dates)</th> : null}
              </tr>
            </thead>
            <tbody>
              {sorted.slice(0, SHOWN).map((e, index) => (
                <tr key={`${e.peak_bar_index}-${e.trough_bar_index}`} data-recovered={e.recovered}>
                  <th scope="row" className="num">{index + 1}</th>
                  <td className="r"><ExactValue exact={e.depth} kind="percent" label={`episode ${index + 1} depth`} signed /></td>
                  <td className="r num">{e.peak_bar_index}</td>
                  <td className="r num">{e.trough_bar_index}</td>
                  <td className="r num">{e.recovered ? e.recovery_bar_index : "Open"}</td>
                  <td className="r num">{e.bars_peak_to_trough} bars</td>
                  <td className="r num">{e.bars_trough_to_recovery === null ? "—" : `${e.bars_trough_to_recovery} bars`}</td>
                  <td className="r num">{e.bars_underwater} bars{e.recovered ? "" : " (so far)"}</td>
                  {dated ? <td className="num">{e.peak_date ?? "?"} → {e.trough_date} → {e.recovery_date ?? "open"}</td> : null}
                </tr>
              ))}
            </tbody>
          </DataTable>
          <ExactValuesDetails summary="Exact canonical depths" items={sorted.slice(0, SHOWN).map((e, i) => ({ key: String(i), label: `Episode ${i + 1} (peak bar ${e.peak_bar_index})`, exact: e.depth }))} />
        </>
      )}
    </div>
  );
}
