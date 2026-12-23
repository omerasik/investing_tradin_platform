"use client";

import React, { useRef, useState } from "react";
import { formatPrice, formatRatio, readableTimestamp, trimDecimal } from "../../lib/format-decimal";
import type { PortfolioView } from "../../lib/personal-portfolio";
import {
  buildRebalanceRequest, formFrom, MAX_HOLDINGS, missingRebalanceInputs, newHolding, readRebalanceAnswer, targetSum,
  type HoldingForm, type Rebalance, type RebalanceForm, type RebalancePlan,
} from "../../lib/rebalance-planner";
import { useCalculation } from "../../lib/use-calculation";
import { Button, buttonClass } from "../ui/button";
import { NumberField } from "../ui/number-field";
import { Panel, StateNotice } from "../ui/panel";

const tableClass = "wt [&_th]:whitespace-normal [&_th]:break-normal max-sm:[&_td]:px-2 max-sm:[&_th]:px-2";
const money = (v: string) => formatRatio(v) ?? "Unavailable";
const percent = (v: string) => `${formatRatio(v) ?? "Unavailable"}%`;
const day = (v: string) => readableTimestamp(`${v}T00:00:00Z`)?.text ?? v;
const ACTIONS = { BUY: "Buy", SELL: "Sell", NONE: "Nothing" } as const;

function Plan({ id, title, about, plan, result, currency }: { id: string; title: string; about: string; plan: RebalancePlan; result: Rebalance; currency: string }) {
  return (
    <Panel title={title} description={about} data-testid={id}>
      <p className="ui m-0 mb-3 text-sm text-fg" data-testid={`${id}-summary`}>
        {plan.trades === 0 ? "No trade needed." : `${plan.trades} ${plan.trades === 1 ? "trade" : "trades"}, ${money(plan.total_cost)} ${currency} in cost.`}{" "}
        The largest distance from a target goes from {percent(result.largest_gap_percent)} to {percent(plan.largest_gap_percent)}.
      </p>
      <div className="table-scroll" role="region" aria-label={title} tabIndex={0}>
        <table className={tableClass}>
          <thead><tr>
            <th scope="col">Holding</th><th scope="col">Trade</th><th scope="col" className="r">Amount</th>
            <th scope="col" className="r">Now</th><th scope="col" className="r">After</th><th scope="col" className="r">Target</th>
          </tr></thead>
          <tbody>
            {plan.rows.map((row, i) => (
              <tr key={row.name} data-testid={`${id}-${row.name}`}>
                <th scope="row" className="break-words">{row.name}</th>
                <td className={row.action === "NONE" ? "text-fg-muted" : "whitespace-nowrap font-semibold"}>{ACTIONS[row.action]}{row.action === "NONE" ? "" : <span className="num"> {trimDecimal(row.units)}</span>}</td>
                <td className="r" title={row.amount}>{row.action === "NONE" ? <span aria-hidden="true">–</span> : money(row.amount)}</td>
                <td className="r">{percent(result.holdings[i].share_percent)}</td>
                <td className="r">{percent(row.share_after_percent)}</td>
                <td className="r">{percent(result.holdings[i].target_percent)}</td>
              </tr>
            ))}
            <tr data-testid={`${id}-cash`}>
              <th scope="row">Cash left</th><td /><td className="r" title={plan.cash_after}>{money(plan.cash_after)}</td>
              <td className="r">{percent(result.free_cash_share_percent)}</td><td className="r">{percent(plan.cash_share_after_percent)}</td><td className="r">{percent(result.cash_target_percent)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

export function RebalanceWorkspace({ view }: { view: PortfolioView }) {
  const [form, setForm] = useState<RebalanceForm>(() => formFrom(view));
  const add = useRef<HTMLButtonElement>(null);
  const currency = view.portfolio.base_currency;
  const missing = missingRebalanceInputs(form);
  const complete = missing.length === 0;
  const { answer, again } = useCalculation("/api/rebalance", JSON.stringify(buildRebalanceRequest(form, view.snapshot.cash)), complete, readRebalanceAnswer);
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const problems = (id: string) => reasons.filter((r) => r.field === id).map((r) => r.message);
  const set = (name: Exclude<keyof RebalanceForm, "holdings">) => (value: string) => setForm((current) => ({ ...current, [name]: value }));
  const setHolding = (index: number, change: Partial<HoldingForm>) => setForm((current) => ({
    ...current, holdings: current.holdings.map((h, i) => (i === index ? { ...h, ...change } : h)) }));
  const sum = targetSum(form);
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <form className="grid min-w-0 gap-4" aria-label="Rebalance inputs" onSubmit={(event) => { event.preventDefault(); again(); }}>
        <Panel title="Money" description={`Amounts in ${currency}. Use a point for decimals.`}>
          <p className="ui m-0 mb-3 text-sm text-fg-muted">Cash in the portfolio: <span className="num text-fg" title={view.snapshot.cash}>{money(view.snapshot.cash)}</span></p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <NumberField id="new_money" label="New money" hint="What you are adding now. Enter 0 if nothing." value={form.new_money} onChange={set("new_money")} problems={problems("new_money")} />
            <NumberField id="cost_percent" label="Trading cost" unit="% of each trade" hint="What your broker charges. Enter 0 if nothing." value={form.cost_percent} onChange={set("cost_percent")} problems={problems("cost_percent")} />
          </div>
        </Panel>
        <Panel title="Targets" description="The part of the portfolio each holding should be, in percent. Together with cash they add up to 100.">
          <div className="grid gap-4">
            {form.holdings.map((h, index) => {
              const at = `holdings.${index}`;
              const who = h.name.trim() || `Holding ${index + 1}`;
              const boxProblems = problems(`${at}.whole_units`);
              return (
                <fieldset key={index} className="ui m-0 min-w-0 rounded-md border border-line-subtle p-3" data-testid={`target-${index}`}>
                  <legend className="px-1 text-xs font-semibold text-fg">{who}</legend>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    {h.held ? (
                      <p className="ui m-0 self-center text-sm text-fg-muted">
                        <span className="num text-fg">{trimDecimal(h.quantity)}</span> held at <span className="num text-fg">{formatPrice(h.price)}</span>
                        {h.priceDay ? <span className="block text-xs">Your price of {day(h.priceDay)}</span> : null}
                      </p>
                    ) : (
                      <>
                        <NumberField id={`${at}.name`} label="Name" numeric={false} value={h.name} onChange={(name) => setHolding(index, { name })} problems={problems(`${at}.name`)} />
                        <NumberField id={`${at}.price`} label="Price" value={h.price} onChange={(price) => setHolding(index, { price })} problems={problems(`${at}.price`)} />
                      </>
                    )}
                    <NumberField id={`${at}.target_percent`} label="Target" unit="%" value={h.target_percent} onChange={(target_percent) => setHolding(index, { target_percent })} problems={problems(`${at}.target_percent`)} />
                  </div>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <label className="flex min-h-6 items-center gap-2 text-xs text-fg-muted">
                      <input type="checkbox" data-testid={`${at}.whole_units`} checked={h.whole_units} aria-describedby={boxProblems.length ? `${at}-whole-problem` : undefined}
                        onChange={(event) => setHolding(index, { whole_units: event.target.checked })} />
                      Trade whole units only
                    </label>
                    {h.held ? null : (
                      <Button variant="ghost" aria-label={`Remove ${who}`} onClick={() => {
                        setForm((current) => ({ ...current, holdings: current.holdings.filter((_, i) => i !== index) })); add.current?.focus();
                      }}>Remove</Button>
                    )}
                  </div>
                  {boxProblems.length ? <p id={`${at}-whole-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{boxProblems.join(" ")}</p> : null}
                </fieldset>
              );
            })}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <NumberField id="cash_target_percent" label="Cash to keep" unit="%" hint="Enter 0 to invest everything." value={form.cash_target_percent} onChange={set("cash_target_percent")} problems={problems("cash_target_percent")} />
              <p className="ui m-0 self-center text-sm text-fg-muted" data-testid="target-sum">{sum === null ? "One target is not a plain number." : <>Targets so far: <span className="num font-semibold text-fg">{sum}%</span> of 100%</>}</p>
            </div>
          </div>
          <button type="button" ref={add} className={`${buttonClass()} mt-3`} data-testid="add-holding" disabled={form.holdings.length >= MAX_HOLDINGS}
            onClick={() => setForm((current) => ({ ...current, holdings: [...current.holdings, newHolding()] }))}>Add something new</button>
        </Panel>
      </form>

      <div className="grid min-w-0 gap-4">
        <div role="status" aria-live="polite" className="sr-only">
          {!complete ? `${missing.length} inputs missing.` : answer === null ? "Calculating." : answer.kind === "VALUE" ? "Both plans are ready."
            : answer.kind === "REFUSED" ? `No plan. ${reasons.map((r) => r.message).join(" ")}` : answer.message}
        </div>
        {answer?.kind === "VALUE" ? (
          <>
            <Plan id="plan-buy" title="With the free cash only" about="Buys what is furthest below its target. Sells nothing." plan={answer.value.new_money_only} result={answer.value} currency={currency} />
            <Plan id="plan-both" title="With sales as well" about="Moves every holding to its target." plan={answer.value.buy_and_sell} result={answer.value} currency={currency} />
            <Panel title="What this does not cover">
              <ul className="ui m-0 grid list-disc gap-1.5 pl-4 text-xs text-fg-muted" data-testid="rebalance-limits">
                <li>Units are rounded so that cash never falls below its target. What is left over stays in cash.</li>
                {answer.value.limitations.map((limit) => <li key={limit}>{limit}</li>)}
              </ul>
            </Panel>
          </>
        ) : (
          <Panel title="Plan">
            {!complete ? <StateNotice title="Still needed"><span data-testid="rebalance-missing">{missing.join(", ")}</span></StateNotice>
              : answer === null ? <StateNotice title="Calculating" />
                : answer.kind === "REFUSED" ? (
                  <StateNotice tone="negative" title="No plan for these numbers">
                    <ul className="ui m-0 grid list-disc gap-1 pl-4" data-testid="rebalance-refused">
                      {answer.reasons.map((r) => <li key={`${r.code}-${r.field}`} data-code={r.code}>{r.message}</li>)}
                    </ul>
                  </StateNotice>
                ) : <StateNotice tone="warning" title={answer.message}><Button className="mt-2" onClick={again}>Calculate again</Button></StateNotice>}
          </Panel>
        )}
      </div>
    </div>
  );
}
