"use client";

import React, { useState } from "react";
import { formatRatio, formatShare, signOf } from "../../lib/format-decimal";
import type { PortfolioView } from "../../lib/personal-portfolio";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { buildStressRequest, validateStress, type StressResult } from "../../lib/stress";
import { DataTable } from "../data-table";
import { Button } from "../ui/button";
import { Panel, StateNotice } from "../ui/panel";
import { Field, INPUT } from "./portfolio-forms";
import { PercentInput, day } from "./rebalance-workspace";

const signed = (value: string) => `${signOf(value) === "positive" ? "+" : ""}${formatRatio(value)}`;

function Result({ result }: { result: StressResult }) {
  const { oldest_price_day: oldest, newest_price_day: newest } = result;
  const facts = [["Value now", formatRatio(result.value_before)], ["Value afterwards", formatRatio(result.value_after)], [signOf(result.change) === "negative" ? "You would lose" : "You would gain", formatRatio(result.change.replace("-", ""))],
    ["Change", `${signed(result.change_percent)}%`]];
  return (
    <div data-testid="stress-result">
      <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-3 px-4 py-4">
        {facts.map(([label, value]) => <div key={label} className="min-w-0"><dt className="ui text-xs text-fg-muted">{label}</dt><dd className="ui num m-0 mt-0.5 text-base font-semibold text-fg">{value}</dd></div>)}
      </dl>
      {result.recovery_percent ? (
        <StateNotice className="mx-4 mb-4" title={`The way back would be a rise of ${formatRatio(result.recovery_percent)}%`}>It is more than the fall, because it starts from the lower value.</StateNotice>
      ) : null}
      <DataTable caption="Change of each holding" captionHidden className="mb-0 rounded-none border-x-0 border-b-0" testId="stress-table">
        <thead><tr><th scope="col">Instrument</th><th scope="col" className="!text-right">Gain or loss</th><th scope="col" className="!whitespace-normal !text-right">Of the portfolio</th><th scope="col" className="!whitespace-normal !text-right">Share after</th></tr></thead>
        <tbody>
          {result.rows.map((row) => (
            <tr key={row.instrument_id} data-testid={`stress-${row.symbol}`}>
              <th scope="row" className="font-semibold">{row.symbol}</th>
              <td className="num text-right" title={row.change}>{signed(row.change)}</td>
              <td className="num text-right">{signed(row.part_percent)}%</td>
              <td className="num text-right">{formatRatio(row.percent_after)}%</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted">
        <li>Cash keeps its value: {formatRatio(result.cash)} {result.currency}.</li>
        {oldest && newest ? <li>The prices are of {day(oldest)}{oldest === newest ? "" : ` to ${day(newest)}`}. They are recorded closes or the ones you entered, not live prices.</li> : null}
        {result.limitations.map((limit) => <li key={limit}>{limit}</li>)}
      </ul>
    </div>
  );
}

/** Price changes on the left, the result on the right. The server calculates; a result disappears as soon as one input changes. */
export function StressWorkspace({ view }: { view: PortfolioView }) {
  const { holdings, total_value: total, base_currency: currency } = view.snapshot;
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [all, setAll] = useState("");
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<StressResult> } | null>(null);
  const [busy, setBusy] = useState(false);
  const request = JSON.stringify(buildStressRequest(holdings.map((h) => ({ instrument_id: h.instrument_id, percent: typed[h.instrument_id] ?? "" }))));
  const answer = answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];

  const calculate = async () => {
    setBusy(true);
    let next: CalculationAnswer<StressResult>;
    try {
      const response = await fetch("/api/personal-portfolios", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "stress_test", portfolio_id: view.portfolio.portfolio_id, ...JSON.parse(request) }) });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), validateStress);
    } catch { next = { kind: "FAILED", message: "The portfolio service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  if (!holdings.length) return <Panel title="Nothing to test"><p className="ui m-0 text-sm text-fg-muted">This portfolio holds only cash. No price change can move its value.</p></Panel>;
  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="min-w-0" aria-label="Price changes" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <Panel title="Your price changes" description={`${view.portfolio.name}, worth ${formatRatio(total)} ${currency} at its latest prices. Type how much each price changes, in percent: -30 for a fall, 10 for a rise, 0 for no change.`} bodyClassName="p-0">
          {holdings.length > 1 ? (
            <div className="flex flex-wrap items-end gap-3 px-4 py-4">
              <Field label="One change for all, in percent" className="w-44">
                <input className={INPUT} type="text" inputMode="text" autoComplete="off" maxLength={40} value={all} onChange={(event) => setAll(event.target.value)} data-testid="change-all" />
              </Field>
              <Button onClick={() => setTyped(Object.fromEntries(holdings.map((h) => [h.instrument_id, all])))} disabled={!all.trim()} data-testid="fill-all">Fill every line</Button>
            </div>
          ) : null}
          <DataTable caption="Price changes" captionHidden className="mb-0 rounded-none border-x-0 border-b-0" testId="change-table">
            <thead><tr><th scope="col">Instrument</th><th scope="col" className="!text-right">Now</th><th scope="col" className="!text-right">Price change</th></tr></thead>
            <tbody>
              {holdings.map((h) => (
                <tr key={h.instrument_id}>
                  <th scope="row" className="font-semibold">{h.symbol}</th>
                  <td className="text-right"><span className="num block text-fg">{formatShare(h.weight)}</span><span className="num block text-xs text-fg-muted" title={h.market_value ?? undefined}>{formatRatio(h.market_value)}</span></td>
                  <td className="text-right"><PercentInput id={`changes.${h.instrument_id}`} label={`Price change of ${h.symbol} in percent`} value={typed[h.instrument_id] ?? ""} onChange={(value) => setTyped((t) => ({ ...t, [h.instrument_id]: value }))} reasons={reasons} signed /></td>
                </tr>
              ))}
            </tbody>
          </DataTable>
          <div className="border-t border-line-subtle px-4 py-3"><Button type="submit" variant="primary" disabled={busy} data-testid="calculate-stress">{busy ? "Calculating…" : "Calculate"}</Button></div>
        </Panel>
      </form>
      <div className="min-w-0 xl:sticky xl:top-16" aria-live="polite">
        <Panel title={`Result in ${currency}`} bodyClassName={answer?.kind === "RESULT" ? "p-0" : undefined}>
          {answer?.kind === "RESULT" ? <Result result={answer.value} />
            : answer?.kind === "REFUSED" ? (
              <StateNotice tone="negative" title="No result for these numbers"><ul className="m-0 flex list-disc flex-col gap-1 pl-4" data-testid="stress-refused">{answer.reasons.map((r) => <li key={`${r.code}-${r.field}`}>{r.message}</li>)}</ul></StateNotice>
            ) : answer ? <StateNotice tone="warning" title={answer.message} />
              : <p className="ui m-0 text-sm text-fg-muted">{answered ? "You changed a number. Calculate again to see the new result." : "Type a change for every line, then calculate. The result appears here."}</p>}
        </Panel>
      </div>
    </div>
  );
}
