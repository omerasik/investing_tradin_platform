"use client";

import React, { useState } from "react";
import { formatPrice, formatRatio } from "../../lib/format-decimal";
import { buildLiquidationRequest, EMPTY_LIQUIDATION, validateLiquidation, type Liquidation, type LiquidationForm } from "../../lib/liquidation-price";
import { readCalculationAnswer, type CalculationAnswer } from "../../lib/rebalance";
import { Button } from "../ui/button";
import { Choice } from "../ui/choice";
import { NumberField } from "../ui/number-field";
import { Metric, Panel, StateNotice } from "../ui/panel";

const price = (value: string) => formatPrice(value) ?? value;

function Result({ result }: { result: Liquidation }) {
  const { stop } = result;
  const towards = result.side === "LONG" ? "fall" : "rise";
  return (
    <div data-testid="liquidation-result">
      <div className="px-4 pt-4">
        <div className="text-sm text-fg-muted">Liquidation price</div>
        <div className="num mt-0.5 text-xl font-semibold text-fg" data-testid="liquidation-value" title={result.liquidation_price ? `Exact: ${result.liquidation_price}` : undefined}>
          {result.liquidation_price === null ? "None" : price(result.liquidation_price)}
        </div>
        <div className="mt-0.5 text-xs text-fg-muted">
          {result.distance_percent === null ? "The margin covers a fall to zero, so the price alone cannot liquidate this position." : `Reached after a ${towards} of ${formatRatio(result.distance_percent)}% from the entry.`}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4 px-4 py-4 sm:grid-cols-3">
        <Metric label="Position value" value={price(result.position_value)} />
        <Metric label="Leverage" value={`${formatRatio(result.leverage)}×`} hint="Position value divided by margin" />
        <Metric label="Margin needed at the entry" value={price(result.needed_at_entry)} hint="Below this the position is closed" />
      </div>
      {stop === null ? null : stop.before_liquidation ? (
        <StateNotice className="mx-4 mb-4" title="Your stop comes before the liquidation">
          {stop.room_percent === null ? "The position cannot be liquidated by price alone." : `After the stop, the price could ${towards} another ${formatRatio(stop.room_percent)}% before the liquidation.`}
        </StateNotice>
      ) : (
        <StateNotice className="mx-4 mb-4" tone="negative" title="The position is liquidated before your stop is reached">
          The stop would not protect this position. To reach the stop, the margin must be above {price(stop.margin_to_reach)}, or the position must be smaller.
        </StateNotice>
      )}
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted">
        {result.limitations.map((limit) => <li key={limit}>{limit}</li>)}
      </ul>
    </div>
  );
}

/** The position and the venue's rates on the left, the price on the right. The server calculates; the result disappears as soon as one input changes. */
export function LiquidationWorkspace() {
  const [form, setForm] = useState<LiquidationForm>(EMPTY_LIQUIDATION);
  const [answered, setAnswered] = useState<{ request: string; answer: CalculationAnswer<Liquidation> } | null>(null);
  const [busy, setBusy] = useState(false);
  const request = JSON.stringify(buildLiquidationRequest(form));
  const answer = answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const problems = (key: keyof LiquidationForm) => reasons.filter((r) => r.field === key).map((r) => r.message);
  const field = (key: keyof LiquidationForm, label: string, more: { unit?: string; hint?: string } = {}) => (
    <NumberField id={key} label={label} value={form[key]} onChange={(value) => setForm((f) => ({ ...f, [key]: value }))} problems={problems(key)} {...more} />
  );

  const calculate = async () => {
    setBusy(true);
    let next: CalculationAnswer<Liquidation>;
    try {
      const response = await fetch("/api/liquidation-price", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
      next = readCalculationAnswer(response.status, await response.json().catch(() => null), validateLiquidation);
    } catch { next = { kind: "FAILED", message: "The calculation service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="grid min-w-0 gap-5" aria-label="Position inputs" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <Panel title="Your position" description="All money is in the currency the instrument is priced in.">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <Choice name="side" legend="Side" options={[["LONG", "Long"], ["SHORT", "Short"]] as const} value={form.side} onChange={(side) => setForm((f) => ({ ...f, side }))} />
              {problems("side").map((message) => <p key={message} className="ui m-0 mt-1 text-xs text-negative-fg">{message}</p>)}
            </div>
            {field("entry_price", "Entry price")}
            {field("quantity", "Quantity")}
            {field("contract_multiplier", "Contract multiplier", { hint: "Money per one point of price for a quantity of 1. Often 1." })}
            {field("margin", "Margin behind the position", { hint: "Isolated: the margin of this position. Cross: the account balance, if this is the only position." })}
            {field("stop_price", "Stop price", { unit: "optional" })}
          </div>
        </Panel>
        <Panel title="Rules of the venue" description="Take these from the venue's own margin table, for the size of this position.">
          <div className="grid gap-4 sm:grid-cols-2">
            {field("maintenance_percent", "Maintenance margin rate", { unit: "%" })}
            {field("maintenance_deduction", "Maintenance deduction", { hint: "A fixed amount some venues take off in higher tiers. Type 0 if there is none." })}
            {field("liquidation_fee_percent", "Liquidation fee", { unit: "%", hint: "Type 0 if the venue does not count it before the liquidation." })}
          </div>
          <Button type="submit" variant="primary" className="mt-4" disabled={busy} data-testid="calculate-liquidation">{busy ? "Calculating…" : "Calculate"}</Button>
        </Panel>
      </form>
      <div className="min-w-0 xl:sticky xl:top-16" aria-live="polite">
        <Panel title="Result" bodyClassName={answer?.kind === "RESULT" ? "p-0" : undefined}>
          {answer?.kind === "RESULT" ? <Result result={answer.value} />
            : answer?.kind === "REFUSED" ? (
              <StateNotice tone="negative" title="No result for these numbers"><ul className="m-0 flex list-disc flex-col gap-1 pl-4" data-testid="liquidation-refused">{answer.reasons.map((r) => <li key={`${r.code}-${r.field}`}>{r.message}</li>)}</ul></StateNotice>
            ) : answer ? <StateNotice tone="warning" title={answer.message} />
              : <p className="ui m-0 text-sm text-fg-muted">{answered ? "You changed a number. Calculate again to see the new result." : "Fill in the position and the rules, then calculate. The result appears here."}</p>}
        </Panel>
      </div>
    </div>
  );
}
