"use client";

import React, { useState } from "react";
import { cn } from "../../lib/cn";
import { formatRatio, formatShare, readableTimestamp, signOf, trimDecimal } from "../../lib/format-decimal";
import type { PortfolioView } from "../../lib/personal-portfolio";
import {
  buildRebalanceRequest, percentSum, readRebalanceAnswer, type RebalanceAnswer, type RebalanceForm, type RebalancePlan, type RebalanceReason, type RebalanceRow,
} from "../../lib/rebalance";
import { DataTable } from "../data-table";
import { Button, buttonClass } from "../ui/button";
import { Choice } from "../ui/choice";
import { Panel, StateNotice } from "../ui/panel";
import { Field, INPUT, type Instrument } from "./portfolio-forms";

export const day = (value: string) => readableTimestamp(`${value}T00:00:00Z`)?.text ?? value;
const money = (value: string) => formatRatio(value.replace("-", "")) ?? value;
const percent = (value: string) => `${formatRatio(value)}%`;

export function PercentInput({ id, label, value, onChange, reasons, signed = false }: { id: string; label: string; value: string; onChange: (value: string) => void; reasons: RebalanceReason[]; /** A decimal keypad on a phone has no minus sign. */ signed?: boolean }) {
  const problem = reasons.filter((reason) => reason.field === id).map((reason) => reason.message).join(" ");
  return (
    <>
      <span className="inline-flex items-center gap-1.5">
        <input type="text" inputMode={signed ? "text" : "decimal"} autoComplete="off" maxLength={40} className={cn(INPUT, "num w-16 text-right sm:w-20", problem && "border-negative")} aria-label={label}
          aria-invalid={Boolean(problem)} aria-describedby={problem ? `${id}-problem` : undefined} value={value} onChange={(event) => onChange(event.target.value)} data-testid={id} />
        <span aria-hidden="true" className="text-fg-muted">%</span>
      </span>
      {problem ? <span id={`${id}-problem`} className="mt-1 block whitespace-normal text-xs text-negative-fg">{problem}</span> : null}
    </>
  );
}

function Now({ value, share }: { value: string; share: string | null }) {
  return <span title={value}><span className="num block text-fg">{formatShare(share) ?? "0.00%"}</span><span className="num block text-xs text-fg-muted">{formatRatio(value)}</span></span>;
}

function Action({ row }: { row: RebalanceRow }) {
  const sign = signOf(row.trade_amount);
  if (sign !== "positive" && sign !== "negative") return <span className="text-fg-muted">Keep</span>;
  const units = row.trade_quantity === null ? "Look up the price for a quantity" : `${trimDecimal(row.trade_quantity.replace("-", ""))} at the price of ${trimDecimal(row.price ?? "")}`;
  return (
    <span title={row.trade_amount}>
      <span className="block font-medium text-fg">{sign === "positive" ? "Buy" : "Sell"} for <span className="num">{money(row.trade_amount)}</span></span>
      <span className="block whitespace-normal text-xs text-fg-muted">{units}</span>
    </span>
  );
}

function Plan({ plan, selling }: { plan: RebalancePlan; selling: boolean }) {
  const { oldest_price_day: oldest, newest_price_day: newest } = plan;
  const idle = signOf(plan.total_bought) !== "positive" && signOf(plan.total_sold) !== "positive";
  const facts = [["Buy for", plan.total_bought], ...(selling ? [["Sell for", plan.total_sold]] : []), ["Trading cost", plan.total_cost], ["Cash left", plan.cash.after], ["Total value", plan.total_after]];
  return (
    <div data-testid="rebalance-plan">
      <dl className="ui m-0 grid grid-cols-2 gap-x-6 gap-y-3 px-4 py-4 sm:grid-cols-3">
        {facts.map(([label, value]) => (
          <div key={label} className="min-w-0"><dt className="ui text-xs text-fg-muted">{label}</dt><dd className="ui num m-0 mt-0.5 text-base font-semibold text-fg" title={value}>{formatRatio(value)}</dd></div>
        ))}
      </dl>
      {idle ? (
        <StateNotice className="mx-4 mb-4" title="Nothing to do">{plan.reaches_targets ? "Every holding is already at its target." : "No purchase or sale fits these targets. Add money, allow selling, or untick whole units."}</StateNotice>
      ) : !plan.reaches_targets ? (
        <StateNotice className="mx-4 mb-4" title="Buying alone does not reach every target">The money is split over the holdings below their target: the further below, the more it gets.</StateNotice>
      ) : null}
      <DataTable caption="Plan" captionHidden className="mb-0 rounded-none border-x-0 border-b-0" testId="rebalance-table">
        <thead><tr><th scope="col">Instrument</th><th scope="col">What to do</th><th scope="col" className="!text-right">Part after</th><th scope="col" className="!text-right">Target</th></tr></thead>
        <tbody>
          {plan.rows.map((row) => (
            <tr key={row.instrument_id} data-testid={`plan-${row.symbol}`}>
              <th scope="row" className="font-semibold">{row.symbol}</th>
              <td><Action row={row} /></td>
              <td className="num text-right" title={row.value_after}>{percent(row.percent_after)}</td>
              <td className="num text-right">{percent(row.target_percent)}</td>
            </tr>
          ))}
          <tr data-testid="plan-cash">
            <th scope="row" className="font-semibold">Cash</th>
            <td className="text-fg-muted">What is left</td>
            <td className="num text-right" title={plan.cash.after}>{percent(plan.cash.percent_after)}</td>
            <td className="num text-right">{percent(plan.cash.target_percent)}</td>
          </tr>
        </tbody>
      </DataTable>
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted">
        {oldest && newest ? <li>The prices are of {day(oldest)}{oldest === newest ? "" : ` to ${day(newest)}`}. They are recorded closes or the ones you entered, not live prices.</li> : null}
        {plan.limitations.map((limit) => <li key={limit}>{limit}</li>)}
      </ul>
    </div>
  );
}

/** Targets on the left, the plan on the right. The server calculates; a plan disappears as soon as one input changes. */
export function RebalanceWorkspace({ view, instruments }: { view: PortfolioView; instruments: Instrument[] }) {
  const { holdings, cash, total_value: total, base_currency: currency } = view.snapshot;
  const [form, setForm] = useState<RebalanceForm>({
    targets: holdings.map((h) => ({ instrument_id: h.instrument_id, percent: "", whole_units: false })), cash_percent: "", contribution: "", cost_percent: "", allow_selling: true,
  });
  const [answered, setAnswered] = useState<{ request: string; answer: RebalanceAnswer } | null>(null);
  const [busy, setBusy] = useState(false);
  const held = new Map(holdings.map((h) => [h.instrument_id, h]));
  const symbol = (id: string) => held.get(id)?.symbol ?? instruments.find((i) => i.instrument_id === id)?.symbol ?? id;
  const addable = instruments.filter((i) => i.currency === currency && !form.targets.some((t) => t.instrument_id === i.instrument_id));
  const request = JSON.stringify(buildRebalanceRequest(form));
  const answer = answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const sum = percentSum([...form.targets.map((t) => t.percent), form.cash_percent]);
  const rest = percentSum(form.targets.map((t) => t.percent));
  const setPercent = (id: string, value: string) => setForm((f) => ({ ...f, targets: f.targets.map((t) => (t.instrument_id === id ? { ...t, percent: value } : t)) }));
  const setWhole = (whole_units: boolean, id?: string) => setForm((f) => ({ ...f, targets: f.targets.map((t) => (held.has(t.instrument_id) && (!id || t.instrument_id === id) ? { ...t, whole_units } : t)) }));
  const allWhole = form.targets.every((t) => t.whole_units || !held.has(t.instrument_id));
  const costProblem = reasons.filter((r) => r.field === "cost_percent").map((r) => r.message).join(" ");
  const cashShare = view.snapshot.allocation?.find((row) => row.label === "Cash")?.weight ?? null;

  const calculate = async () => {
    setBusy(true);
    let next: RebalanceAnswer;
    try {
      const response = await fetch("/api/personal-portfolios", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "plan_rebalance", portfolio_id: view.portfolio.portfolio_id, ...JSON.parse(request) }) });
      next = readRebalanceAnswer(response.status, await response.json().catch(() => null), form.allow_selling);
    } catch { next = { kind: "FAILED", message: "The portfolio service did not answer." }; }
    setBusy(false);
    setAnswered({ request, answer: next });
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <form className="grid min-w-0 gap-5" aria-label="Rebalancing inputs" onSubmit={(event) => { event.preventDefault(); void calculate(); }}>
        <Panel title="Your targets" description={total === null ? undefined : `${view.portfolio.name}, worth ${formatRatio(total)} ${currency} at its latest prices. Type how much of it each line should make up, in percent.`} bodyClassName="p-0">
          <DataTable caption="Targets" captionHidden className="mb-0 rounded-none border-0" testId="target-table">
            <thead><tr><th scope="col">Instrument</th><th scope="col" className="!text-right">Now</th><th scope="col" className="!text-right">Target</th><th scope="col" className="w-16 !whitespace-normal !px-2 !text-center">Whole units</th></tr></thead>
            <tbody>
              {form.targets.map((target) => {
                const holding = held.get(target.instrument_id);
                const name = symbol(target.instrument_id);
                return (
                  <tr key={target.instrument_id}>
                    <th scope="row" className="font-semibold">{name}
                      {holding ? null : <button type="button" className={cn(buttonClass({ size: "xs", variant: "ghost" }), "ml-2")} aria-label={`Remove ${name}`} onClick={() => setForm((f) => ({ ...f, targets: f.targets.filter((t) => t.instrument_id !== target.instrument_id) }))}>Remove</button>}
                    </th>
                    <td className="text-right">{holding?.market_value ? <Now value={holding.market_value} share={holding.weight} /> : <span className="text-fg-muted">Not held</span>}</td>
                    <td className="text-right"><PercentInput id={`targets.${target.instrument_id}`} label={`Target for ${name} in percent`} value={target.percent} onChange={(value) => setPercent(target.instrument_id, value)} reasons={reasons} /></td>
                    <td className="!px-2 text-center">{holding ? <input type="checkbox" className="ui m-0 size-4 align-middle accent-accent" aria-label={`Whole units of ${name} only`} checked={target.whole_units} onChange={(event) => setWhole(event.target.checked, target.instrument_id)} /> : null}</td>
                  </tr>
                );
              })}
              <tr>
                <th scope="row" className="font-semibold">Cash</th>
                <td className="text-right"><Now value={cash} share={cashShare} /></td>
                <td className="text-right"><PercentInput id="cash_percent" label="Target for cash in percent" value={form.cash_percent} onChange={(cash_percent) => setForm((f) => ({ ...f, cash_percent }))} reasons={reasons} /></td>
                <td />
              </tr>
            </tbody>
          </DataTable>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-subtle px-4 py-3">
            <p className={cn("ui num m-0 text-sm", sum?.over ? "text-negative-fg" : "text-fg-muted")} data-testid="target-sum" aria-live="polite">
              {sum === null ? "Use digits and a point, for example 12.5." : sum.over ? `Adds up to ${sum.sum}%, ${sum.over}% too much.` : sum.left ? `Adds up to ${sum.sum}%, ${sum.left}% left.` : "Adds up to 100%."}
            </p>
            {holdings.length > 1 ? <Button size="sm" onClick={() => setWhole(!allWhole)} data-testid="whole-units">{allWhole ? "Allow parts of a unit for all" : "Whole units for all"}</Button> : null}
            {rest?.left && rest.left !== form.cash_percent.trim() ? <Button size="sm" onClick={() => setForm((f) => ({ ...f, cash_percent: rest.left ?? "" }))} data-testid="rest-in-cash">Put the rest in cash</Button> : null}
          </div>
          {addable.length ? (
            <div className="border-t border-line-subtle px-4 py-3">
              <Field label="Add an instrument you do not hold yet" className="max-w-xs">
                <select className={INPUT} value="" data-testid="add-instrument" onChange={(event) => { const id = event.target.value; if (id) setForm((f) => ({ ...f, targets: [...f.targets, { instrument_id: id, percent: "", whole_units: false }] })); }}>
                  <option value="">Choose…</option>
                  {addable.map((i) => <option key={i.instrument_id} value={i.instrument_id}>{i.symbol}</option>)}
                </select>
              </Field>
            </div>
          ) : null}
        </Panel>
        <Panel title="How to get there">
          <div className="grid gap-4 sm:grid-cols-2">
            <Choice name="selling" legend="Allowed" options={[["YES", "Buy and sell"], ["NO", "Buy only"]] as const} value={form.allow_selling ? "YES" : "NO"} onChange={(value) => setForm((f) => ({ ...f, allow_selling: value === "YES" }))} />
            <Field label={`Money you add, in ${currency} (optional)`} hint="Leave empty if you add none.">
              <input className={INPUT} type="text" inputMode="decimal" autoComplete="off" maxLength={40} value={form.contribution} onChange={(event) => setForm((f) => ({ ...f, contribution: event.target.value }))} data-testid="contribution"
                aria-invalid={reasons.some((r) => r.field === "contribution")} />
            </Field>
            <Field label="Trading cost in percent" hint="Of the amount of every purchase and sale. Type 0 if you pay none.">
              <input className={cn(INPUT, costProblem && "border-negative")} type="text" inputMode="decimal" autoComplete="off" maxLength={40} value={form.cost_percent} onChange={(event) => setForm((f) => ({ ...f, cost_percent: event.target.value }))} data-testid="cost-percent"
                aria-invalid={Boolean(costProblem)} />
              {costProblem ? <span className="font-normal text-negative-fg">{costProblem}</span> : null}
            </Field>
          </div>
          <Button type="submit" variant="primary" className="mt-4" disabled={busy} data-testid="calculate-rebalance">{busy ? "Calculating…" : "Calculate"}</Button>
        </Panel>
      </form>
      <div className="min-w-0 xl:sticky xl:top-16" aria-live="polite">
        <Panel title={`Plan in ${currency}`} bodyClassName={answer?.kind === "PLAN" ? "p-0" : undefined}>
          {answer?.kind === "PLAN" ? <Plan plan={answer.plan} selling={form.allow_selling} />
            : answer?.kind === "REFUSED" ? (
              <StateNotice tone="negative" title="No plan for these numbers"><ul className="m-0 flex list-disc flex-col gap-1 pl-4" data-testid="rebalance-refused">{answer.reasons.map((r) => <li key={`${r.code}-${r.field}`}>{r.message}</li>)}</ul></StateNotice>
            ) : answer ? <StateNotice tone="warning" title={answer.message} />
              : <p className="ui m-0 text-sm text-fg-muted">{answered ? "You changed a number. Calculate again to see the new plan." : "Type a target for every line, then calculate. The plan appears here."}</p>}
        </Panel>
      </div>
    </div>
  );
}
