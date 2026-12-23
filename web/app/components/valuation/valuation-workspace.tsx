"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { cn } from "../../lib/cn";
import { formatCompactAmount, formatPrice, formatRatio, signOf } from "../../lib/format-decimal";
import { fundamentalsHref, reasonText } from "../../lib/fundamentals-workspace";
import {
  buildValuationRequest, EMPTY_VALUATION, emptyScenario, MAX_SCENARIOS, missingValuationInputs, nextScenarioName, readValuationAnswer, SCENARIO_LABELS,
  type FiledInputs, type FiledValue, type ScenarioForm, type ScenarioResult, type Valuation, type ValuationAnswer, type ValuationForm,
} from "../../lib/valuation-calculator";
import { Button, buttonClass } from "../ui/button";
import { NumberField } from "../ui/number-field";
import { Panel, StateNotice, TechnicalDetails } from "../ui/panel";
import { Term } from "../ui/tip";

const DEBOUNCE_MS = 350;
const tableClass = "wt [&_th]:whitespace-normal [&_th]:break-normal max-sm:[&_td]:px-2 max-sm:[&_th]:px-2";
const money = (v: string) => formatPrice(v) ?? "Unavailable";
const compact = (v: string) => formatCompactAmount(v) ?? "Unavailable";
const percent = (v: string) => `${formatRatio(v) ?? "Unavailable"}%`;

const ASSUMED_TEXT: Record<string, string> = {
  PRICE_BELOW_ANY_GROWTH: "The price is below the value at any growth rate, even a near-total fall",
  PRICE_ABOVE_ANY_GROWTH: "No growth up to 1,000% a year explains the price",
};

function FiledFigures({ filed, onUse }: { filed: FiledInputs; onUse: (values: Partial<ValuationForm>) => void }) {
  const row = (label: string, item: FiledValue, unit: string) => (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3">
      <dt className="text-fg-muted">{label}</dt>
      <dd className="m-0 text-right text-fg">
        {item.value === null ? <span className="text-fg-muted">Unavailable: {reasonText(item.reason).toLowerCase()}</span>
          : <><span className="num" title={item.value}>{formatCompactAmount(item.value) ?? item.value}</span> {unit} <span className="text-xs text-fg-subtle">{item.period}</span></>}
      </dd>
    </div>
  );
  const values: Partial<ValuationForm> = {
    ...(filed.cashFlow.value === null ? {} : { free_cash_flow: filed.cashFlow.value }),
    ...(filed.shares.value === null ? {} : { shares_outstanding: filed.shares.value }),
  };
  return (
    <div className="mb-4 rounded-md bg-surface-2 px-3.5 py-3 text-sm" data-testid="filed-figures">
      <h3 className="ui m-0 mb-1.5 text-sm font-semibold text-fg">From the latest annual report of {filed.name}</h3>
      <dl className="m-0 grid gap-1">
        {row("Free cash flow", filed.cashFlow, filed.currency ?? "")}
        {row("Shares, diluted average", filed.shares, "")}
      </dl>
      {filed.shares.value === null ? null : (
        <p className="ui m-0 mt-1.5 text-xs text-fg-muted">The share count is an average of that year. If the shares were split since, enter the newer count.</p>
      )}
      <div className="mt-2.5 flex flex-wrap items-center gap-3">
        {Object.keys(values).length ? <Button data-testid="use-filed" onClick={() => onUse(values)}>Use these figures</Button> : null}
        <Link href={fundamentalsHref(filed.instrumentId, {})} className="text-sm text-accent-fg">See all reported figures</Link>
      </div>
    </div>
  );
}

function Assumed({ row }: { row: ScenarioResult }) {
  if (row.growth_assumed_by_price_percent !== null) return <span className="num" data-testid="assumed-growth" title={`${row.growth_assumed_by_price_percent}%`}>{percent(row.growth_assumed_by_price_percent)}</span>;
  return <span className="whitespace-normal text-xs text-fg-muted" data-testid="assumed-growth">{ASSUMED_TEXT[row.growth_assumed_reason ?? ""] ?? "Unavailable"}</span>;
}

function Result({ value }: { value: Valuation }) {
  const priced = value.price !== null;
  return (
    <div className="grid gap-4">
      <div className="table-scroll" role="region" aria-label="Value per share by scenario" tabIndex={0}>
        <table className={tableClass} data-testid="valuation-result">
          <thead><tr>
            <th scope="col">Scenario</th><th scope="col" className="r">Value per share</th>
            {priced ? <th scope="col" className="r">Against the price of {money(value.price as string)}</th> : null}
            <th scope="col" className="r">Part after year {value.forecast_years}</th>
          </tr></thead>
          <tbody>
            {value.scenarios.map((row) => {
              const sign = signOf(row.value_above_price_percent);
              return (
                <tr key={row.name}>
                  <th scope="row" className="break-words">{row.name}</th>
                  <td className="r font-semibold" title={row.value_per_share} data-testid="value-per-share">{money(row.value_per_share)}</td>
                  {priced ? (
                    <td className="r" data-testid="against-price" title={`${row.value_above_price_percent}%`}>
                      {sign === "zero" ? "Equal" : `${percent((row.value_above_price_percent as string).replace("-", ""))} ${sign === "negative" ? "lower" : "higher"}`}
                    </td>
                  ) : null}
                  <td className="r" title={`${row.value_after_forecast} of ${row.total_value}`}>{percent(row.after_forecast_percent)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="ui m-0 text-xs text-fg-muted">
        The last column is the share of the value that comes from the years after the forecast. The higher it is, the more the result rests on the growth after that and the required return.
      </p>
      {priced ? (
        <div>
          <h3 className="ui m-0 mb-1 text-sm font-semibold text-fg">What the price assumes</h3>
          <p className="ui m-0 mb-2 text-xs text-fg-muted">The growth per year for {value.forecast_years} {value.forecast_years === 1 ? "year" : "years"} at which the value equals the price, with the other assumptions of each scenario.</p>
          <div className="table-scroll" role="region" aria-label="Growth the price assumes" tabIndex={0}>
            <table className={tableClass}>
              <thead><tr><th scope="col">Scenario</th><th scope="col" className="r">Your growth</th><th scope="col" className="r">Growth in the price</th></tr></thead>
              <tbody>
                {value.scenarios.map((row) => (
                  <tr key={row.name}><th scope="row" className="break-words">{row.name}</th><td className="r">{percent(row.growth_percent)}</td><td className="r"><Assumed row={row} /></td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
      {value.scenarios.map((row) => (
        <TechnicalDetails key={row.name} summary={`${row.name}: year by year`}>
          <div className="table-scroll" role="region" aria-label={`${row.name}: year by year`} tabIndex={0}>
            <table className={tableClass}>
              <thead><tr><th scope="col">Year</th><th scope="col" className="r">Cash flow</th><th scope="col" className="r">Worth today</th></tr></thead>
              <tbody>
                {row.years.map((year) => (
                  <tr key={year.year}><th scope="row" className="num">{year.year}</th><td className="r" title={year.cash_flow}>{compact(year.cash_flow)}</td><td className="r" title={year.present_value}>{compact(year.present_value)}</td></tr>
                ))}
                <tr><th scope="row">All later years</th><td className="r" /><td className="r" title={row.value_after_forecast}>{compact(row.value_after_forecast)}</td></tr>
                <tr><th scope="row">Total</th><td className="r" /><td className="r font-semibold" title={row.total_value}>{compact(row.total_value)}</td></tr>
              </tbody>
            </table>
          </div>
        </TechnicalDetails>
      ))}
    </div>
  );
}

const LIMITS_BEFORE_A_VALUE = [
  "The result is only as good as the numbers entered. It is not a forecast, a price target or advice.",
  "Small changes in the required return or in the growth after the forecast move the value a lot.",
];

export function ValuationWorkspace({ filed }: { filed: FiledInputs | null }) {
  const [form, setForm] = useState<ValuationForm>(EMPTY_VALUATION);
  const [answered, setAnswered] = useState<{ request: string; answer: ValuationAnswer } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const addScenario = useRef<HTMLButtonElement>(null);
  const missing = missingValuationInputs(form);
  const complete = missing.length === 0;
  const request = JSON.stringify(buildValuationRequest(form));

  useEffect(() => {
    if (!complete) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      let answer: ValuationAnswer;
      try {
        const response = await fetch("/api/valuation", { method: "POST", headers: { "Content-Type": "application/json" }, body: request, signal: controller.signal });
        answer = readValuationAnswer(response.status, await response.json().catch(() => null));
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
  const problems = (id: string) => reasons.filter((r) => r.field === id).map((r) => r.message);
  const set = (name: Exclude<keyof ValuationForm, "scenarios">) => (value: string) => setForm((current) => ({ ...current, [name]: value }));
  const setScenario = (index: number, key: keyof ScenarioForm, value: string) => setForm((current) => ({
    ...current, scenarios: current.scenarios.map((s, i) => (i === index ? { ...s, [key]: value } : s)) }));
  const limits = answer?.kind === "VALUE" ? answer.value.limitations : LIMITS_BEFORE_A_VALUE;
  const first = answer?.kind === "VALUE" ? answer.value.scenarios[0] : null;
  const scenarioProblems = problems("scenarios");

  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <form className="grid min-w-0 gap-4" aria-label="Valuation inputs" onSubmit={(event) => { event.preventDefault(); setAttempt((n) => n + 1); }}>
        <Panel title="Company" description="Use a point for decimals. Keep every amount in one currency.">
          {filed ? <FiledFigures filed={filed} onUse={(values) => setForm((current) => ({ ...current, ...values }))} /> : (
            <p className="ui m-0 mb-4 text-sm text-fg-muted">
              To start from reported figures, open a company under <Link href="/instruments" className="text-accent-fg">Instruments</Link> and choose Value this company.
            </p>
          )}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <NumberField id="free_cash_flow" label="Free cash flow" unit="last full year" hint="Operating cash flow minus capital expenditure, in full: 1500000, not 1.5 million."
              value={form.free_cash_flow} onChange={set("free_cash_flow")} problems={problems("free_cash_flow")} />
            <NumberField id="shares_outstanding" label="Shares outstanding" hint="The number of shares, in full."
              value={form.shares_outstanding} onChange={set("shares_outstanding")} problems={problems("shares_outstanding")} />
            <NumberField id="forecast_years" label="Forecast years" hint="How long the growth per year lasts, up to 50."
              value={form.forecast_years} onChange={set("forecast_years")} problems={problems("forecast_years")} />
            <NumberField id="price" label="Share price" unit="optional" hint="Shows how much growth the price assumes."
              value={form.price} onChange={set("price")} problems={problems("price")} />
          </div>
        </Panel>

        <Panel title="Scenarios" description="Your own assumptions, in percent a year. The calculator does not suggest any.">
          <p className="ui m-0 mb-3 text-xs text-fg-muted">
            The <Term id="required-return" align="start">required return</Term> must be above the growth after the forecast.
          </p>
          <div className="grid gap-4">
            {form.scenarios.map((scenario, index) => (
              <fieldset key={index} className="ui m-0 min-w-0 rounded-md border border-line-subtle p-3" data-testid={`scenario-${index}`}>
                <legend className="px-1 text-xs font-semibold text-fg">{scenario.name.trim() || `Scenario ${index + 1}`}</legend>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <NumberField id={`scenarios.${index}.name`} label="Name" numeric={false} value={scenario.name}
                    onChange={(value) => setScenario(index, "name", value)} problems={problems(`scenarios.${index}.name`)} />
                  {(Object.keys(SCENARIO_LABELS) as (keyof typeof SCENARIO_LABELS)[]).map((key) => (
                    <NumberField key={key} id={`scenarios.${index}.${key}`} label={SCENARIO_LABELS[key]} unit="%" value={scenario[key]}
                      onChange={(value) => setScenario(index, key, value)} problems={problems(`scenarios.${index}.${key}`)} />
                  ))}
                </div>
                {form.scenarios.length > 1 ? (
                  <Button variant="ghost" className="mt-2" aria-label={`Remove ${scenario.name.trim() || `scenario ${index + 1}`}`} onClick={() => {
                    setForm((current) => ({ ...current, scenarios: current.scenarios.filter((_, i) => i !== index) }));
                    addScenario.current?.focus();
                  }}>Remove</Button>
                ) : null}
              </fieldset>
            ))}
          </div>
          {scenarioProblems.length ? <p id="scenarios-problem" className="ui m-0 mt-2 text-xs text-negative-fg">{scenarioProblems.join(" ")}</p> : null}
          <button type="button" ref={addScenario} data-testid="add-scenario" className={cn(buttonClass(), "mt-3 aria-disabled:opacity-50")}
            aria-disabled={form.scenarios.length >= MAX_SCENARIOS} onClick={() => {
              if (form.scenarios.length < MAX_SCENARIOS) setForm((current) => ({ ...current, scenarios: [...current.scenarios, emptyScenario(nextScenarioName(current.scenarios))] }));
            }}>Add scenario</button>
        </Panel>
      </form>

      <div className="grid min-w-0 gap-4 lg:sticky lg:top-16">
        <Panel title="Value" id="value" className="scroll-mt-16" data-testid="value-panel">
          <div role="status" aria-live="polite" className="sr-only" data-testid="value-status">
            {!complete ? `${missing.length} inputs missing.` : answer === null ? "Calculating."
              : answer.kind === "VALUE" ? answer.value.scenarios.map((s) => `${s.name}: ${money(s.value_per_share)} per share.`).join(" ")
                : answer.kind === "REFUSED" ? `No value. ${answer.reasons.map((r) => r.message).join(" ")}` : answer.message}
          </div>
          {!complete ? (
            <StateNotice title="Still needed"><span data-testid="value-missing">{missing.join(", ")}</span></StateNotice>
          ) : answer === null ? (
            <StateNotice title="Calculating" />
          ) : answer.kind === "VALUE" ? (
            <Result value={answer.value} />
          ) : answer.kind === "REFUSED" ? (
            <StateNotice tone="negative" title="No value for these numbers">
              <ul className="ui m-0 grid list-disc gap-1 pl-4" data-testid="value-refused">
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
          <ul className="ui m-0 grid list-disc gap-1.5 pl-4 text-xs text-fg-muted" data-testid="value-limits">
            {limits.map((limit) => <li key={limit}>{limit}</li>)}
          </ul>
        </Panel>
      </div>
      <a href="#value" data-testid="value-summary" className="ui sticky bottom-2 z-10 flex min-h-11 items-center justify-between gap-3 rounded-md border border-line-strong bg-surface-2 px-3 py-2 text-sm text-fg no-underline lg:hidden">
        <span className="num min-w-0 break-words">
          {!complete ? `${missing.length} inputs still needed` : answer === null ? "Calculating" : first ? `${first.name}: ${money(first.value_per_share)} per share` : "No value for these numbers"}
        </span>
        <span className="shrink-0 text-xs text-accent-fg">Go to value</span>
      </a>
    </div>
  );
}
