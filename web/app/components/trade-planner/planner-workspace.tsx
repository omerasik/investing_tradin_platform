"use client";

import React, { useEffect, useRef, useState } from "react";
import { cn } from "../../lib/cn";
import { formatExposure, formatPrice, signOf } from "../../lib/format-decimal";
import {
  buildPlanRequest, EMPTY_FORM, FIELD_LABELS, MAX_TARGETS, missingInputs, readPlanAnswer, reasonControl,
  type PlanAnswer, type PlanCosts, type PlanForm, type PlanReason, type PlanTextField, type RiskMode, type TradePlan,
} from "../../lib/trade-planner";
import { Button, buttonClass } from "../ui/button";
import { Metric, Panel, StateNotice } from "../ui/panel";

const DEBOUNCE_MS = 350;
const inputClass = "ui h-9 max-lg:scroll-mb-20 w-full min-w-0 rounded-md border bg-surface-inset px-2 text-sm text-fg num placeholder:text-fg-subtle";
// Headers wrap and cells tighten on a phone, so no column is cut off.
const tableClass = "wt [&_th]:whitespace-normal [&_th]:break-normal max-sm:[&_td]:px-2 max-sm:[&_th]:px-2";
const quantity = (v: string) => v.replace(/\.?0+$/, "");
const money = (v: string) => formatPrice(v) ?? "Unavailable";
const percent = (v: string) => `${formatExposure(v) ?? "Unavailable"}%`;

/** Text in, text out: the control keeps exactly what was typed. */
function NumberField({ id, label, unit, hint, placeholder, value, onChange, reasons }: {
  id: string; label: string; unit?: string; hint?: string; placeholder?: string; value: string;
  onChange: (value: string) => void; reasons: PlanReason[];
}) {
  const problem = reasons.filter((reason) => reasonControl(reason.field) === id);
  const described = [hint ? `${id}-hint` : null, problem.length ? `${id}-problem` : null].filter(Boolean).join(" ");
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-fg-muted">
        {label}{unit ? <span className="text-fg-subtle"> ({unit})</span> : null}
      </label>
      <input
        id={id} data-testid={id} type="text" inputMode="decimal" autoComplete="off" spellCheck={false} maxLength={40}
        className={cn(inputClass, problem.length ? "border-negative" : "border-line")} value={value} placeholder={placeholder}
        aria-invalid={problem.length > 0} aria-describedby={described || undefined} onChange={(event) => onChange(event.target.value)}
      />
      {hint ? <p id={`${id}-hint`} className="ui m-0 mt-1 text-2xs text-fg-subtle">{hint}</p> : null}
      {problem.length ? <p id={`${id}-problem`} className="ui m-0 mt-1 text-xs text-negative-fg">{problem.map((r) => r.message).join(" ")}</p> : null}
    </div>
  );
}

function Choice<T extends string>({ name, legend, options, value, onChange }: {
  name: string; legend: string; options: readonly (readonly [T, string])[]; value: string; onChange: (value: T) => void;
}) {
  return (
    <fieldset className="ui m-0 min-w-0 border-0 p-0">
      <legend className="mb-1 p-0 text-xs font-medium text-fg-muted">{legend}</legend>
      <div className="flex gap-2">
        {options.map(([option, label]) => (
          <label key={option} className={cn(
            "flex h-9 flex-1 cursor-pointer items-center justify-center gap-2 rounded-md border px-3 text-sm font-medium",
            "has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-focus",
            value === option ? "border-accent bg-accent-soft text-fg" : "border-line bg-surface-inset text-fg-muted",
          )}>
            <input type="radio" name={name} value={option} checked={value === option} onChange={() => onChange(option)}
              className="ui m-0 size-3.5 shrink-0 accent-accent" data-testid={`${name}-${option.toLowerCase()}`} />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function CostTable({ plan }: { plan: TradePlan }) {
  const rows: [string, keyof PlanCosts][] = [["Entry fee", "entry_fee"], ["Exit fee", "exit_fee"], ["Slippage", "slippage"], ["Total", "total"]];
  return (
    <div className="table-scroll" role="region" aria-label="Costs" tabIndex={0}>
      <table className={tableClass} data-testid="plan-costs">
        <thead><tr><th scope="col">Cost</th><th scope="col" className="r">Stop is hit</th><th scope="col" className="r">Targets reached</th></tr></thead>
        <tbody>
          {rows.map(([label, key]) => (
            <tr key={key}>
              <th scope="row">{label}</th>
              <td className="r" title={plan.costs_at_stop[key]}>{money(plan.costs_at_stop[key])}</td>
              <td className="r" title={plan.costs_at_targets[key]}>{money(plan.costs_at_targets[key])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PlanResult({ plan }: { plan: TradePlan }) {
  const gainClass = signOf(plan.gain_at_targets) === "positive" ? "text-positive-fg" : "text-negative-fg";
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-x-4 gap-y-4 sm:grid-cols-3">
        <div className="col-span-2 sm:col-span-3">
          <div className="text-sm text-fg-muted">Position size</div>
          <div className="num mt-0.5 break-all text-xl font-semibold text-fg" data-testid="plan-quantity">{quantity(plan.quantity)}</div>
          <div className="mt-0.5 text-xs text-fg-muted">
            {plan.side === "LONG" ? "Long" : "Short"}, worth <span className="num" title={plan.notional}>{money(plan.notional)}</span> at the entry
          </div>
        </div>
        <Metric label="Loss at the stop" value={<span title={plan.loss_at_stop} data-testid="plan-loss">{money(plan.loss_at_stop)}</span>} valueClassName="text-negative-fg"
          hint={`${percent(plan.loss_at_stop_percent_of_equity)} of equity, costs included`} />
        <Metric label="Gain at the targets" value={<span title={plan.gain_at_targets} data-testid="plan-gain">{money(plan.gain_at_targets)}</span>} valueClassName={gainClass}
          hint="After costs, all targets reached" />
        <Metric label="Risk amount" value={<span title={plan.risk_amount}>{money(plan.risk_amount)}</span>}
          hint={`${money(plan.risk_unused)} left by rounding down`} />
        <Metric label="Net reward to risk" value={<span data-testid="plan-net-rr">{money(plan.net_reward_to_risk)}</span>} hint="After costs" />
        <Metric label="Gross reward to risk" value={<span data-testid="plan-gross-rr">{money(plan.gross_reward_to_risk)}</span>} hint="Before costs" />
        <Metric label="Break-even price" value={<span title={plan.break_even_price}>{formatPrice(plan.break_even_price)}</span>} hint="Exit price that covers costs" />
        <Metric label="Break-even win rate" value={<span data-testid="plan-win-rate">{plan.break_even_win_rate_percent === null ? "None" : percent(plan.break_even_win_rate_percent)}</span>}
          hint="Arithmetic, not a prediction" />
        <Metric label={plan.leverage === null ? "Capital used" : "Margin"} value={<span title={plan.margin} data-testid="plan-margin">{money(plan.margin)}</span>}
          hint={plan.leverage === null ? "No leverage stated" : `At ${quantity(plan.leverage)}x leverage`} />
        <Metric label="Capital needed" value={<span title={plan.capital_needed}>{money(plan.capital_needed)}</span>} hint="Including entry costs" />
      </div>
      {plan.warnings.map((warning) => (
        <StateNotice key={`${warning.code}-${warning.field}`} tone="warning" title={warning.message} />
      ))}
      <div className="table-scroll" role="region" aria-label="Targets" tabIndex={0}>
        <table className={tableClass} data-testid="plan-targets">
          <thead><tr><th scope="col">Target</th><th scope="col" className="r">Quantity</th><th scope="col" className="r">Net gain</th><th scope="col" className="r">Net reward to risk</th></tr></thead>
          <tbody>
            {plan.targets.map((target, index) => (
              <tr key={index}>
                <th scope="row" className="num">{formatPrice(target.price)}</th>
                <td className="r">{quantity(target.quantity)}</td>
                <td className="r" title={target.net_gain}>{money(target.net_gain)}</td>
                <td className="r">{money(target.net_reward_to_risk)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <CostTable plan={plan} />
    </div>
  );
}

const LIMITS_BEFORE_A_PLAN = [
  "A price gap can cause a loss larger than the loss at the stop.",
  "A liquidation price is not calculated.",
];

export function TradePlannerWorkspace() {
  const [form, setForm] = useState<PlanForm>(EMPTY_FORM);
  const [answered, setAnswered] = useState<{ request: string; answer: PlanAnswer } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const addTarget = useRef<HTMLButtonElement>(null);
  const missing = missingInputs(form);
  const complete = missing.length === 0;
  const request = JSON.stringify(buildPlanRequest(form));

  useEffect(() => {
    if (!complete) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      let answer: PlanAnswer;
      try {
        const response = await fetch("/api/trade-planner", { method: "POST", headers: { "Content-Type": "application/json" }, body: request, signal: controller.signal });
        answer = readPlanAnswer(response.status, await response.json().catch(() => null));
      } catch {
        if (controller.signal.aborted) return;
        answer = { kind: "FAILED", message: "The calculation service did not answer." };
      }
      if (!controller.signal.aborted) setAnswered({ request, answer });
    }, DEBOUNCE_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [request, complete, attempt]);

  // An answer is shown only for the exact numbers it was calculated from.
  const answer = complete && answered?.request === request ? answered.answer : null;
  const reasons = answer?.kind === "REFUSED" ? answer.reasons : [];
  const set = (name: PlanTextField) => (value: string) => setForm((current) => ({ ...current, [name]: value }));
  const setTarget = (index: number, key: "price" | "close_percent", value: string) => setForm((current) => ({
    ...current, targets: current.targets.map((target, i) => (i === index ? { ...target, [key]: value } : target)) }));
  const text = (name: PlanTextField, more: { unit?: string; hint?: string; placeholder?: string } = {}) => (
    <NumberField id={name} label={FIELD_LABELS[name]} value={form[name]} onChange={set(name)} reasons={reasons} {...more} />
  );
  const targetsReason = reasons.filter((reason) => reason.field === "targets");
  const limits = answer?.kind === "PLAN" ? answer.plan.limitations : LIMITS_BEFORE_A_PLAN;

  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <form className="grid min-w-0 gap-4" aria-label="Trade plan inputs" onSubmit={(event) => { event.preventDefault(); setAttempt((n) => n + 1); }}>
        <Panel title="Trade" description="Use a point for decimals. All money is in the quote currency of the instrument.">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <Choice name="side" legend="Side" options={[["LONG", "Long"], ["SHORT", "Short"]] as const} value={form.side}
                onChange={(side) => setForm((current) => ({ ...current, side }))} />
              <p className="ui m-0 mt-1 text-2xs text-fg-subtle">Long gains when the price rises, short when it falls.</p>
            </div>
            {text("entry_price", { placeholder: "e.g. 100.50" })}
            {text("stop_price", { placeholder: "e.g. 98.25" })}
          </div>
          <fieldset className="ui m-0 mt-4 min-w-0 border-0 p-0" aria-describedby={targetsReason.length ? "targets-problem" : undefined}>
            <legend className="mb-1 p-0 text-xs font-semibold text-fg">Targets</legend>
            <p className="ui m-0 mb-2 text-2xs text-fg-subtle">Shares are parts of the position and must add up to 100.</p>
            <div className="grid gap-3">
              {form.targets.map((target, index) => (
                <div key={index} className="grid grid-cols-1 items-start gap-3 sm:grid-cols-2">
                  <NumberField id={`targets.${index}.price`} label={`Target ${index + 1} price`} placeholder="e.g. 105.00" value={target.price}
                    onChange={(value) => setTarget(index, "price", value)} reasons={reasons} />
                  <div className="flex min-w-0 items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <NumberField id={`targets.${index}.close_percent`} label={`Target ${index + 1} share`} unit="%" value={target.close_percent}
                        onChange={(value) => setTarget(index, "close_percent", value)} reasons={reasons} />
                    </div>
                    {form.targets.length > 1 ? (
                      <Button variant="ghost" className="mt-[22px] h-9" aria-label={`Remove target ${index + 1}`} onClick={() => {
                        setForm((current) => ({ ...current, targets: current.targets.filter((_, i) => i !== index) }));
                        addTarget.current?.focus();
                      }}>Remove</Button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
            {targetsReason.length ? <p id="targets-problem" className="ui m-0 mt-2 text-xs text-negative-fg">{targetsReason.map((r) => r.message).join(" ")}</p> : null}
            <button type="button" ref={addTarget} className={cn(buttonClass(), "mt-3 aria-disabled:opacity-50")} aria-disabled={form.targets.length >= MAX_TARGETS} data-testid="add-target" onClick={() => {
              if (form.targets.length < MAX_TARGETS) setForm((current) => ({ ...current, targets: [...current.targets, { price: "", close_percent: "" }] }));
            }}>Add target</button>
          </fieldset>
        </Panel>

        <Panel title="Account and risk">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {text("equity", { placeholder: "e.g. 25000" })}
            {text("leverage", { unit: "optional", hint: "Leave empty for none. It changes the margin, never the size." })}
            <Choice name="risk-mode" legend="Risk per trade as" options={[["percent", "Percent"], ["amount", "Amount"]] as const} value={form.risk_mode}
              onChange={(risk_mode: RiskMode) => setForm((current) => (current.risk_mode === risk_mode ? current : { ...current, risk_mode, risk: "" }))} />
            <NumberField id="risk" label="Risk per trade" unit={form.risk_mode === "percent" ? "% of equity" : "amount"}
              hint="Your own limit. The planner does not suggest one." value={form.risk} onChange={(risk) => setForm((current) => ({ ...current, risk }))} reasons={reasons} />
          </div>
        </Panel>

        <Panel title="Costs and instrument rules" description="Take these from your venue. Enter 0 where there is none.">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {text("entry_fee_percent", { unit: "% of value" })}
            {text("exit_fee_percent", { unit: "% of value" })}
            {text("slippage_percent", { unit: "% of price", hint: "Applied against you on every fill: entry, stop and target." })}
            {text("quantity_step", { placeholder: "e.g. 0.001", hint: "The size is rounded down to this step." })}
            {text("minimum_notional", { placeholder: "e.g. 5", hint: "Smallest order value the venue accepts." })}
            {text("contract_multiplier", { placeholder: "e.g. 1", hint: "Money per one point of price for a quantity of 1." })}
          </div>
        </Panel>
      </form>

      <div className="grid min-w-0 gap-4 lg:sticky lg:top-16">
        <Panel title="Plan" id="plan" className="scroll-mt-16" data-testid="plan-panel">
          <div role="status" aria-live="polite" className="sr-only" data-testid="plan-status">
            {!complete ? `${missing.length} inputs missing.` : answer === null ? "Calculating."
              : answer.kind === "PLAN" ? `Position size ${quantity(answer.plan.quantity)}. Loss at the stop ${money(answer.plan.loss_at_stop)}.`
                : answer.kind === "REFUSED" ? `No plan. ${answer.reasons.map((r) => r.message).join(" ")}` : answer.message}
          </div>
          {!complete ? (
            <StateNotice title="Still needed">
              <span data-testid="plan-missing">{missing.join(", ")}</span>
            </StateNotice>
          ) : answer === null ? (
            <StateNotice title="Calculating" />
          ) : answer.kind === "PLAN" ? (
            <PlanResult plan={answer.plan} />
          ) : answer.kind === "REFUSED" ? (
            <StateNotice tone="negative" title="No plan for these numbers">
              <ul className="ui m-0 grid list-disc gap-1 pl-4" data-testid="plan-refused">
                {answer.reasons.map((reason) => <li key={`${reason.code}-${reason.field}`} data-code={reason.code}>{reason.message}</li>)}
              </ul>
            </StateNotice>
          ) : (
            <StateNotice tone="warning" title={answer.message}>
              <Button className="mt-2" onClick={() => setAttempt((n) => n + 1)}>Calculate again</Button>
            </StateNotice>
          )}
        </Panel>
        <Panel title="What this does not cover">
          <ul className="ui m-0 grid list-disc gap-1.5 pl-4 text-xs text-fg-muted" data-testid="plan-limits">
            {limits.map((limit) => <li key={limit}>{limit}</li>)}
          </ul>
        </Panel>
      </div>
      <a href="#plan" data-testid="plan-summary" className="ui sticky bottom-2 z-10 flex min-h-11 items-center justify-between gap-3 rounded-md border border-line-strong bg-surface-2 px-3 py-2 text-sm text-fg no-underline lg:hidden">
        <span className="num min-w-0 break-words">
          {!complete ? `${missing.length} inputs still needed` : answer === null ? "Calculating"
            : answer.kind === "PLAN" ? `Size ${quantity(answer.plan.quantity)}, loss at the stop ${money(answer.plan.loss_at_stop)}` : "No plan for these numbers"}
        </span>
        <span className="shrink-0 text-xs text-accent-fg">Go to plan</span>
      </a>
    </div>
  );
}
