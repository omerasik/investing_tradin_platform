"use client";

import React, { useMemo, useState } from "react";
import type { UTCTimestamp } from "lightweight-charts";
import { share, type Check } from "../../lib/campaigns";
import { formatShare, readableTimestamp } from "../../lib/format-decimal";
import { themeColor } from "../../lib/theme-colors";
import { CHART_CANVAS, ChartFrame, LegendItem, useThemedChart, type ChartSetup } from "../trade-explorer/chart-frame";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { Change } from "../ui/change";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { formatCount } from "./numbers";

const when = (value: string) => readableTimestamp(value)?.text ?? value;
const REASONS: Record<string, string> = {
  SIGNAL: "The rule's way out", STOP_LOSS: "Stop loss", TRAILING_STOP: "Trailing stop", TAKE_PROFIT: "Profit target",
  HOLDING_TIME: "Longest holding time", DATA_GAP: "Prices are missing", WINDOW_END: "End of the period", LIQUIDATION: "Closed by force at the exchange",
};

function Line({ curve, value, title, testId }: { curve: Check["curve"]; value: "equity" | "drawdown"; title: string; testId: string }) {
  const [selected, setSelected] = useState(curve.length - 1);
  const setup = useMemo<ChartSetup>(() => (chart, { LineSeries }) => {
    const color = () => (value === "equity" ? themeColor("--accent", "#3b82f6") : themeColor("--down", "#ef4444"));
    const series = chart.addSeries(LineSeries, { color: color(), lineWidth: 2, priceLineVisible: false });
    const seconds = curve.map((point) => Math.floor(Date.parse(point.at) / 1000));
    series.setData(curve.map((point, i) => ({ time: seconds[i] as UTCTimestamp, value: value === "equity" ? point.equity : -100 * point.drawdown })));
    chart.subscribeCrosshairMove((param) => {
      const index = param.time === undefined ? -1 : seconds.indexOf(param.time as number);
      if (index >= 0) setSelected(index);
    });
    return () => series.applyOptions({ color: color() });
  }, [curve, value]);
  const { container, ready } = useThemedChart(setup);
  const index = Math.min(selected, curve.length - 1);
  const shown = curve[index];
  const text = value === "equity" ? shown.equity.toFixed(4) : `-${formatShare(share(shown.drawdown))}`;
  return (
    <ChartFrame testId={testId} legend={<><LegendItem label="" value={when(shown.at)} /><LegendItem label={title} line="accent" value={text} /></>}
      slider={{ id: `${testId}-slider`, label: "Inspect a day", count: curve.length, value: index, onChange: setSelected, valueText: `${when(shown.at)}: ${text}` }}
      notes={<span>{value === "equity" ? "Worth of an account that started with 1, at candle closes, after costs." : "How far the account was below its highest value so far, in percent."}</span>}>
      <div ref={container} className={CHART_CANVAS} role="img" aria-label={title} aria-busy={!ready} />
    </ChartFrame>
  );
}

/** One configuration as the exact engine calculated it. */
export function CheckDetail({ check, figures, onClose }: { check: Check; figures: [string, React.ReactNode][]; onClose: () => void }) {
  const { setting, exact, neighbourhood, breakdown } = check;
  const recorded = check.data === "RECORDED" || check.data === "SYNTHETIC_FILES";
  const part = (value: number | null) => formatShare(share(value)) ?? "Not available";
  return (
    <Panel title="Exact backtest" headingLevel={3} actions={<Button size="xs" onClick={onClose}>Close</Button>} data-testid="check-detail">
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
        <p className="ui m-0 text-sm"><span translate="no">{setting.strategy} · {setting.market} {setting.timeframe}</span></p>
        <p className="ui m-0 text-xs text-fg-muted" translate="no">{Object.entries(setting.parameters).map(([name, value]) => `${name} ${value}`).join(", ")}</p>
        <StateNotice tone={exact.agrees ? "neutral" : "warning"} title={exact.agrees ? "The exact engine agrees with the fast screen" : "The exact engine differs from the fast screen"} role="status">
          This checks the calculation, not the strategy. {exact.nearly_lost ? "The account was almost entirely lost, so the steadiness figure is not compared. " : null}{exact.ambiguous_bars ? `In ${exact.ambiguous_bars} candles both a stop and a target were reachable.` : null}
        </StateNotice>
        <dl className="ui m-0 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
          {figures.map(([name, value]) => <div key={name}><dt className="text-xs text-fg-subtle">{name}</dt><dd className="num m-0">{value}</dd></div>)}
        </dl>
        {breakdown ? (
          <dl className="ui m-0 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4" data-testid="check-breakdown">
            <div><dt className="text-xs text-fg-subtle">Trading costs paid</dt><dd className="num m-0">{part(breakdown.trading_cost)}</dd></div>
            <div><dt className="text-xs text-fg-subtle">{recorded ? "Funding paid" : "Holding costs paid"}</dt><dd className="num m-0">{part(breakdown.funding)}</dd></div>
            <div><dt className="text-xs text-fg-subtle">Return with doubled costs</dt><dd className="num m-0">{breakdown.net_return_at_double_costs === null ? "Not available" : <Change fraction={share(breakdown.net_return_at_double_costs)} />}</dd></div>
            <div><dt className="text-xs text-fg-subtle">Buying and holding</dt><dd className="num m-0">{breakdown.holding_net_return === null ? "Not available" : <Change fraction={share(breakdown.holding_net_return)} />}</dd></div>
          </dl>
        ) : null}
        <p className="ui m-0 text-sm text-fg-muted">{`Neighbouring configurations: ${neighbourhood.positive} of ${neighbourhood.evaluated} that were calculated made a gain.`}</p>
        <p className="ui m-0 text-xs text-fg-muted" translate="no">{Object.entries(check.costs).map(([name, value]) => `${name} ${value}`).join(", ")}</p>
        <Line curve={check.curve} value="equity" title="Account" testId="check-equity" />
        <Line curve={check.curve} value="drawdown" title="Fall from the highest value" testId="check-drawdown" />
        {check.trades.length ? (
          <TechnicalDetails summary={`Trades (${formatCount(check.trade_count)})`}>
            {check.trade_count > check.trades.length ? <p className="ui m-0 mb-2 text-xs">{`The first ${check.trades.length} are shown.`}</p> : null}
            <DataTable caption="Trades of the exact backtest" captionHidden testId="check-trades">
              <thead><tr><th scope="col">Side</th><th scope="col">Opened</th><th scope="col">Closed</th><th scope="col" className="text-right">Bought or sold at</th><th scope="col" className="text-right">Left at</th><th scope="col" className="text-right">Result, of starting money</th><th scope="col" className="text-right">Costs</th>{recorded ? <th scope="col" className="text-right">Funding paid</th> : null}<th scope="col">Why it ended</th></tr></thead>
              <tbody>{check.trades.map((trade) => (
                <tr key={`${trade.opened_at}-${trade.closed_at}`}>
                  <td>{trade.direction === "1" ? "Buy" : "Short sale"}</td>
                  <td className="whitespace-nowrap">{when(trade.opened_at.replace(" ", "T"))}</td>
                  <td className="whitespace-nowrap">{when(trade.closed_at.replace(" ", "T"))}</td>
                  <td className="num text-right">{Number(trade.entry_price).toFixed(4)}</td>
                  <td className="num text-right">{Number(trade.exit_price).toFixed(4)}</td>
                  <td className="num text-right"><Change fraction={trade.net} /></td>
                  <td className="num text-right">{formatShare(trade.trading_cost)}</td>
                  {recorded ? <td className="num text-right">{formatShare(trade.carry)}</td> : null}
                  <td>{REASONS[trade.exit_reason] ?? trade.exit_reason}</td>
                </tr>))}</tbody>
            </DataTable>
          </TechnicalDetails>
        ) : <p className="ui m-0 text-sm text-fg-muted">It made no trade.</p>}
      </div>
    </Panel>
  );
}
